"""Free every slot and close all open parking sessions (history is kept)."""
from allocation import reset_all
from config import DB_PATH, SLOTS_CSV
from db import connect, init_db

if __name__ == "__main__":
    init_db(DB_PATH, SLOTS_CSV)
    conn = connect(DB_PATH)
    closed = reset_all(conn)
    conn.close()
    print(f"All slots reset to available ({closed} open sessions closed).")
