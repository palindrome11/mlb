"""Streamlit one-stop console for staging and loading roster snapshots.

Run from the project root:  streamlit run basecamp/sl_rosters.py

Stage: pulls rosters from MLB-StatsAPI for one, several, or all teams across a
date range and writes JSON files in the same formats the CLI stagers use:
    active -> raw_data/daily_rosters/RosterSnapshot_<team>_active_<date>_<ts>.json
    40Man  -> raw_data/daily_rosters_40man/roster40_<team>_<date>_<ts>.json
Load:  runs the existing loaders (basecamp.rosters_load / basecamp.roster_40Man load)
in a subprocess with DB_NAME pointed at the database picked in the sidebar, so the
load code itself is untouched and cron keeps working without Streamlit.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from contextlib import closing
from datetime import date, datetime, timedelta
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:  # paths.py, api_rosters/ etc. aren't installed packages
    sys.path.insert(0, str(PROJECT_ROOT))

import pandas as pd
import psycopg2
import streamlit as st
from dotenv import load_dotenv
from psycopg2.extras import RealDictCursor

load_dotenv(PROJECT_ROOT / ".env")

from api_rosters.rosters_api import capture_roster_by_date_by_type  # noqa: E402
from basecamp import roster_40Man  # noqa: E402
from paths import RAW_DATA  # noqa: E402

ACTIVE_DIR = RAW_DATA                      # raw_data/daily_rosters
FORTY_DIR = roster_40Man.RAW_DIR           # raw_data/daily_rosters_40man
ROSTER_TYPES = {
    "active": {"dir": ACTIVE_DIR, "glob": "RosterSnapshot_*.json",
               "load_cmd": ["-m", "basecamp.rosters_load"]},
    "40Man": {"dir": FORTY_DIR, "glob": "roster40_*.json",
              "load_cmd": ["-m", "basecamp.roster_40Man", "load"]},
}
CALL_WARN = 300  # API calls before we ask for a second click

st.set_page_config(page_title="Roster console", layout="wide")


# --------------------------------------------------------------------------
# Database target (same dev/prod convention as sl_games_build.py)
# --------------------------------------------------------------------------
def conn_kwargs(dbname: str) -> dict:
    prefix = "PROD_" if dbname == "mlb" else ""

    def var(name: str, default: str = "") -> str:
        return os.getenv(f"{prefix}{name}") or os.getenv(name, default)

    return {
        "host": var("DB_HOST", "localhost"),
        "port": var("DB_PORT", "5432"),
        "dbname": dbname,
        "user": var("DB_USER"),
        "password": var("DB_PASSWORD"),
    }


def query(conn_info: dict, sql: str, params: tuple = ()) -> list[dict]:
    with closing(psycopg2.connect(**conn_info)) as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(sql, params)
            return [dict(r) for r in cur.fetchall()]


@st.cache_data(ttl=600)
def load_teams(conn_info: dict) -> dict[str, int]:
    cols = {r["column_name"] for r in query(
        conn_info,
        "SELECT column_name FROM information_schema.columns "
        "WHERE table_schema = current_schema() AND table_name = 'dim_teams'",
    )}
    name_col = next((c for c in ["team_name", "name", "club_name", "full_name"] if c in cols), None)
    if "team_id" not in cols or not name_col:
        raise RuntimeError(f"dim_teams columns not recognized: {', '.join(sorted(cols))}")
    rows = query(conn_info, f"SELECT team_id, {name_col} AS team_name FROM dim_teams ORDER BY {name_col}")
    return {f"{r['team_name']} ({r['team_id']})": r["team_id"] for r in rows}


st.title("Roster console")

target = st.sidebar.radio("Database", ["mlb_dev", "mlb (production)"], index=0)
dbname = "mlb_dev" if target.startswith("mlb_dev") else "mlb"
conn_info = conn_kwargs(dbname)
if dbname == "mlb":
    st.sidebar.warning("Loads go to production.")
    confirmed = st.sidebar.text_input("Type mlb to unlock") == "mlb"
else:
    confirmed = True
with st.sidebar.expander("Connection"):
    st.write({k: v for k, v in conn_info.items() if k != "password"})

try:
    teams = load_teams(conn_info)
except Exception as exc:
    st.error(f"Couldn't read dim_teams from {dbname}: {exc}")
    st.stop()


# --------------------------------------------------------------------------
# Inputs
# --------------------------------------------------------------------------
left, right = st.columns([2, 3])

with left:
    roster_type = st.radio("Roster type", list(ROSTER_TYPES), horizontal=True)
    all_teams = st.checkbox("All teams", value=False)
    if all_teams:
        team_ids = list(teams.values())
        st.caption(f"{len(team_ids)} teams from dim_teams")
    else:
        default = [k for k, v in teams.items() if v == 111]  # Red Sox
        picked = st.multiselect("Teams", list(teams), default=default)
        team_ids = [teams[p] for p in picked]

    c1, c2 = st.columns(2)
    start_date = c1.date_input("Start date", value=date.today())
    end_date = c2.date_input("End date", value=date.today())

days = (end_date - start_date).days + 1
calls = max(days, 0) * len(team_ids)
problems = []
if days < 1:
    problems.append("End date is before start date.")
if not team_ids:
    problems.append("Pick at least one team (or All teams).")

with right:
    st.subheader("Plan")
    for p in problems:
        st.warning(p)
    if not problems:
        st.write(f"**{roster_type}** rosters for **{len(team_ids)}** team(s) "
                 f"over **{days}** day(s) = **{calls}** API call(s).")
        st.code(
            "\n".join([
                f"teams:  {'ALL' if all_teams else team_ids}",
                f"dates:  {start_date} .. {end_date}",
                f"files:  {ROSTER_TYPES[roster_type]['dir'].relative_to(PROJECT_ROOT)}/",
                f"target: {dbname} (load step)",
            ]),
            language=None,
        )

    pending = sorted(ROSTER_TYPES[roster_type]["dir"].glob(ROSTER_TYPES[roster_type]["glob"]))
    st.subheader(f"Staged and waiting to load ({len(pending)})")
    if pending:
        st.dataframe(pd.DataFrame({"file": [f.name for f in pending],
                                   "bytes": [f.stat().st_size for f in pending]}),
                     hide_index=True, use_container_width=True, height=220)
    else:
        st.caption("Nothing staged for this roster type.")


# --------------------------------------------------------------------------
# Stage
# --------------------------------------------------------------------------
def stage_active(team_id: int, day: date) -> tuple[Path, int]:
    """Same filename pattern rosters_load.py parses. Uses the by-date capture so
    snapshot_date in each row is the roster date, not today."""
    rows = capture_roster_by_date_by_type(team_id, day, "active")
    stamp = datetime.now().strftime("%Y%m%d%H%M%S")
    out = ACTIVE_DIR / f"RosterSnapshot_{team_id}_active_{day.isoformat()}_{stamp}.json"
    out.write_text(json.dumps(rows, indent=2))
    return out, len(rows)


def stage_forty(team_id: int, day: date) -> tuple[Path, int]:
    out = roster_40Man.stage(team_id, day)
    n = len(json.loads(out.read_text())["data"].get("roster", []))
    return out, n


st.divider()
col_stage, col_load = st.columns(2)

with col_stage:
    big = calls > CALL_WARN
    ok_big = st.checkbox(f"Yes, make {calls} API calls", value=False) if big and not problems else True
    if st.button("Fetch and stage", type="primary", disabled=bool(problems) or not ok_big):
        stager = stage_active if roster_type == "active" else stage_forty
        bar = st.progress(0.0, text="Starting")
        results, errors, done = [], [], 0
        day = start_date
        while day <= end_date:
            for tid in team_ids:
                try:
                    path, n = stager(tid, day)
                    results.append({"date": day, "team_id": tid, "players": n, "file": path.name})
                except Exception as exc:  # keep going; report at the end
                    errors.append(f"{tid} {day}: {exc}")
                done += 1
                bar.progress(done / calls, text=f"{day}  team {tid}  ({done}/{calls})")
            day += timedelta(days=1)
        bar.empty()
        # The pending list and Load button were drawn before staging ran, so
        # keep the results and redraw the page with the new files counted.
        st.session_state["last_stage"] = {"results": results, "errors": errors}
        st.rerun()

    last = st.session_state.get("last_stage")
    if last:
        results, errors = last["results"], last["errors"]
        empties = sum(1 for r in results if r["players"] == 0)
        st.success(f"Staged {len(results)} file(s), {sum(r['players'] for r in results)} player rows.")
        if empties:
            st.info(f"{empties} file(s) came back empty (off-season or no roster that day); "
                    "the loader skips or loads them as nothing.")
        for e in errors:
            st.error(e)
        st.dataframe(pd.DataFrame(results), hide_index=True, use_container_width=True)


# --------------------------------------------------------------------------
# Load (existing CLI loaders, run with DB_NAME = sidebar target)
# --------------------------------------------------------------------------
def load_env() -> dict:
    env = dict(os.environ)
    env["DB_NAME"] = dbname
    env["DB_USER"] = conn_info["user"]
    env["DB_PASSWORD"] = conn_info["password"]
    return env


with col_load:
    st.caption(f"Loads **every** pending {roster_type} file above into **{dbname}**, then archives them.")
    if st.button(f"Load into {dbname}", disabled=not (pending and confirmed)):
        st.session_state.pop("last_stage", None)
        cmd = [sys.executable, *ROSTER_TYPES[roster_type]["load_cmd"]]
        out_box = st.empty()
        lines: list[str] = []
        with subprocess.Popen(cmd, cwd=PROJECT_ROOT, env=load_env(), text=True,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as proc:
            for line in proc.stdout:
                lines.append(line.rstrip())
                out_box.code("\n".join(lines[-40:]), language=None)
        if proc.returncode == 0:
            st.success(f"Load finished ({roster_type} -> {dbname}).")
        else:
            st.error(f"Loader exited with code {proc.returncode}; see output.")
        with st.expander("Full loader output"):
            st.code("\n".join(lines), language=None)

    with st.expander(f"What's in roster_snapshots on {dbname}"):
        try:
            st.dataframe(pd.DataFrame(query(conn_info, """
                SELECT roster_type, count(DISTINCT team_id) AS teams,
                       min(snapshot_date) AS first_date, max(snapshot_date) AS last_date,
                       count(*) AS rows
                FROM roster_snapshots GROUP BY roster_type ORDER BY roster_type
            """)), hide_index=True, use_container_width=True)
        except Exception as exc:
            st.write(f"Couldn't read roster_snapshots: {exc}")
