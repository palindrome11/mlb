"""
Stage and load MLB transactions for a team.

Usage (from the project root):
    python -m basecamp.transactions stage                      # Red Sox, last 7 days
    python -m basecamp.transactions stage --start 2026-09-28 --end 2026-11-05
    python -m basecamp.transactions load                       # load staged files, then archive

Staging writes raw API JSON to raw_data/transactions/. Loading upserts into the
transactions table, so re-pulling an overlapping window is safe: transactions the
API later revises get updated, unchanged ones are left alone.
"""
import argparse
import datetime as dt
import json
import os
import shutil
from pathlib import Path

import psycopg2
import statsapi
from dotenv import load_dotenv
from psycopg2.extras import Json, execute_values

PROJECT_ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = PROJECT_ROOT / "raw_data" / "transactions"
ARCHIVE_DIR = RAW_DIR / "archive"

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

def stage(team_id: int, start: dt.date, end: dt.date) -> Path:
    data = statsapi.get(
        "transactions",
        {"teamId": team_id, "startDate": start.isoformat(), "endDate": end.isoformat()},
    )
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    stamp = dt.datetime.now().strftime("%Y%m%dT%H%M%S")
    out = RAW_DIR / f"transactions_{team_id}_{start}_{end}_{stamp}.json"
    out.write_text(json.dumps(data, indent=2))
    print(f"Staged {len(data.get('transactions', []))} transactions -> {out.name}")
    return out


# ---------------------------------------------------------------- load

UPSERT_SQL = """
INSERT INTO transactions (
    transaction_id, person_id, person_name, from_team_id, to_team_id,
    type_code, type_desc, description,
    transaction_date, effective_date, resolution_date, payload
) VALUES %s
ON CONFLICT (transaction_id) DO UPDATE SET
    person_id        = EXCLUDED.person_id,
    person_name      = EXCLUDED.person_name,
    from_team_id     = EXCLUDED.from_team_id,
    to_team_id       = EXCLUDED.to_team_id,
    type_code        = EXCLUDED.type_code,
    type_desc        = EXCLUDED.type_desc,
    description      = EXCLUDED.description,
    transaction_date = EXCLUDED.transaction_date,
    effective_date   = EXCLUDED.effective_date,
    resolution_date  = EXCLUDED.resolution_date,
    payload          = EXCLUDED.payload,
    updated_at       = now()
WHERE transactions.payload IS DISTINCT FROM EXCLUDED.payload
"""


def to_row(t: dict) -> tuple:
    person = t.get("person") or {}
    return (
        t["id"],
        person.get("id"),
        person.get("fullName"),
        (t.get("fromTeam") or {}).get("id"),
        (t.get("toTeam") or {}).get("id"),
        t.get("typeCode"),
        t.get("typeDesc"),
        t.get("description"),
        t.get("date"),
        t.get("effectiveDate"),
        t.get("resolutionDate"),
        Json(t),
    )


def load() -> None:
    files = sorted(RAW_DIR.glob("transactions_*.json"))
    if not files:
        print("No staged transaction files.")
        return

    ARCHIVE_DIR.mkdir(parents=True, exist_ok=True)
    conn = get_conn()
    try:
        for f in files:
            data = json.loads(f.read_text())
            rows = [to_row(t) for t in data.get("transactions", []) if "id" in t]
            # One upsert can't touch the same key twice, so dedupe within the file.
            rows = list({r[0]: r for r in rows}.values())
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
    s.add_argument("--start", type=dt.date.fromisoformat)
    s.add_argument("--end", type=dt.date.fromisoformat)
    s.add_argument("--days-back", type=int, default=7,
                   help="window size when --start is omitted (default 7)")

    sub.add_parser("load")

    args = parser.parse_args()
    if args.cmd == "stage":
        end = args.end or dt.date.today()
        start = args.start or end - dt.timedelta(days=args.days_back)
        stage(args.team_id, start, end)
    else:
        load()


if __name__ == "__main__":
    main()
