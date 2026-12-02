"""
Stage and load daily 40-man roster snapshots into roster_snapshots (roster_type = '40Man').

Usage (from the project root):
    python -m basecamp.forty_man stage                          # Red Sox, today
    python -m basecamp.forty_man stage --start 2026-09-28 --end 2026-11-05   # backfill, one file per day
    python -m basecamp.forty_man load                           # load staged files, then archive

Note: during the season the 40-man excludes players on the 60-day IL. After the
World Series they are reinstated, which is why daily snapshots across the offseason
catch players a two-date comparison misses.
"""
import argparse
from contextlib import closing
import datetime as dt
import json
import os
import shutil
from pathlib import Path

import psycopg2
import statsapi
from dotenv import load_dotenv
from psycopg2.extras import execute_values

from basecamp.db import connect
from bus_teams.teams_u import get_all_teams

PROJECT_ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = PROJECT_ROOT / "raw_data" / "daily_rosters_40man"
ARCHIVE_DIR = RAW_DIR / "archive"
ROSTER_TYPE = "40Man"

load_dotenv(PROJECT_ROOT / ".env")


def get_conn():
    # Match these env var names to the ones roster_loads.py already uses.
    return psycopg2.connect(
        dbname=os.environ["DB_NAME"],
        user=os.environ["DB_USER"],
        password=os.environ.get("DB_PASSWORD"),
        host=os.environ.get("DB_HOST", "localhost"),
        port=os.environ.get("DB_PORT", "5432"),
    )


# ---------------------------------------------------------------- stage

def get_team_ids(all_teams: bool, team_ids: list[int] | None) -> list[int]:
    """Every team from the database (--all), or the IDs given on the command line."""
    if all_teams:
        with closing(connect()) as conn:
            return [team["team_id"] for team in get_all_teams(conn)]
    return team_ids

# ---------------------------------------------------------------- team_ids

def stage(team_id: int, snapshot_date: dt.date) -> Path:
    data = statsapi.get(
        "team_roster",
        {"teamId": team_id, "rosterType": ROSTER_TYPE, "date": snapshot_date.isoformat()},
    )
    wrapped = {
        "snapshot_date": snapshot_date.isoformat(),
        "team_id": team_id,
        "roster_type": ROSTER_TYPE,
        "data": data,
    }
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    stamp = dt.datetime.now().strftime("%Y%m%dT%H%M%S")
    out = RAW_DIR / f"roster40_{team_id}_{snapshot_date}_{stamp}.json"
    out.write_text(json.dumps(wrapped, indent=2))
    print(f"Staged {len(data.get('roster', []))} players for {snapshot_date} -> {out.name}")
    return out


# ---------------------------------------------------------------- load

UPSERT_SQL = """
INSERT INTO roster_snapshots (
    snapshot_date, team_id, roster_type, player_id, player_name, position, status, loaded_at
) VALUES %s
ON CONFLICT (snapshot_date, team_id, roster_type, player_id) DO UPDATE SET
    player_name = EXCLUDED.player_name,
    position    = EXCLUDED.position,
    status      = EXCLUDED.status,
    loaded_at   = EXCLUDED.loaded_at
"""


def to_rows(wrapped: dict) -> list[tuple]:
    """One row per player. On a call-up/option day the API can list the same
    player twice (e.g. 'Active' and 'Reassigned to Minors'), in no reliable
    order; ON CONFLICT can't touch the same key twice in one statement, so
    collapse those into one row and keep both statuses, sorted, joined by ' / '."""
    now = dt.datetime.now(dt.timezone.utc)
    players: dict = {}
    for p in wrapped["data"].get("roster", []):
        person = p.get("person") or {}
        pid = person.get("id")
        status = (p.get("status") or {}).get("description")
        if pid in players:
            players[pid]["statuses"].add(status)
            continue
        players[pid] = {
            "name": person.get("fullName"),
            "position": (p.get("position") or {}).get("abbreviation"),
            "statuses": {status},
        }
    rows = []
    for pid, info in players.items():
        statuses = sorted(s for s in info["statuses"] if s)
        if len(statuses) > 1:
            print(f"  merged duplicate player {pid} {info['name']}: {' / '.join(statuses)}")
        rows.append((
            wrapped["snapshot_date"],
            wrapped["team_id"],
            wrapped["roster_type"],
            pid,
            info["name"],
            info["position"],
            " / ".join(statuses) or None,
            now,
        ))
    return rows


def load() -> None:
    files = sorted(RAW_DIR.glob("roster40_*.json"))
    if not files:
        print("No staged 40-man files.")
        return

    ARCHIVE_DIR.mkdir(parents=True, exist_ok=True)
    conn = get_conn()
    try:
        for f in files:
            rows = to_rows(json.loads(f.read_text()))
            with conn.cursor() as cur:
                if rows:
                    execute_values(cur, UPSERT_SQL, rows)
            conn.commit()
            shutil.move(str(f), ARCHIVE_DIR / f.name)
            print(f"Loaded {len(rows)} rows from {f.name}")
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


# ---------------------------------------------------------------- cli

def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("stage")
    s.add_argument("--team-id", type=int, default=111)
    s.add_argument("--all", action="store_true",
                   help="snapshot every team from the database")
    s.add_argument("--start", type=dt.date.fromisoformat,
                   help="first date to snapshot (default today)")
    s.add_argument("--end", type=dt.date.fromisoformat,
                   help="last date to snapshot (default same as --start)")

    sub.add_parser("load")

    args = parser.parse_args()
    
    
    
    if args.cmd == "stage":
        team_ids = []
        if args.all:
            team_ids.append(args.team_id)
            teams = get_team_ids(args.all, team_ids)
            print(teams)
            start = args.start or dt.date.today()
            end = args.end or start
            day = start
            while day <= end:
                for team_id in teams:
                    stage(team_id, day)
                day += dt.timedelta(days=1)
        else:
            start = args.start or dt.date.today()
            end = args.end or start
            day = start
            print("not all")
            while day <= end:
                stage(args.team_id, day)
                day += dt.timedelta(days=1)
    
    if args.cmd == "load" :
        load()


if __name__ == "__main__":
    main()
