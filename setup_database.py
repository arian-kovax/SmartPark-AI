"""Create the database and load the slot layout. Safe to run more than once.

    python setup_database.py           # create/sync, keep current occupancy
    python setup_database.py --reset   # also free every slot and delete all sessions
"""
import argparse

from config import DB_PATH, SLOTS_CSV
from db import init_db

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Set up the SmartPark database.")
    parser.add_argument("--reset", action="store_true",
                        help="free all slots and delete parking history")
    args = parser.parse_args()
    count = init_db(DB_PATH, SLOTS_CSV, reset=args.reset)
    print(f"Database ready at {DB_PATH}: {count} slots" + (" (reset)" if args.reset else ""))
