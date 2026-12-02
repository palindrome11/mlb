
import argparse 
import datetime as dt
import os
import sys
import bus_teams.teams_u as teams_u
from basecamp.db import connect
from basecamp.transactions import stage, load


def main() -> None:
    
    print(f"Python: {sys.executable}")
    print(f"Database: {os.environ.get('DB_NAME')}")
    
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
   
 
    s = sub.add_parser("stage")
    # s.add_argument("--team-id", type=int, default=111)
    # s.add_argument("--start", type=dt.date.fromisoformat)
    # s.add_argument("--end", type=dt.date.fromisoformat)
    # s.add_argument("--days-back", type=int, default=7,
    #help="window size when --start is omitted (default 7)")
    sub.add_parser("load")
    args = parser.parse_args()
     
    
    if args.cmd == "stage":
        conn = connect()
        teams = teams_u.get_all_teams(conn)
        print(f"{len(teams)} Teams")
        end = dt.date.today()
        start = end - dt.timedelta(days=10)
        for team in teams:
            stage(team['team_id'], start, end )
    elif args.cmd == "load":
        load()
    
    






if __name__ == "__main__":
    main()
