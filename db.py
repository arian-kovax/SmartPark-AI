"""SQLite schema, connection and setup helpers."""
import sqlite3

import pandas as pd

SCHEMA = """
CREATE TABLE IF NOT EXISTS parking_slots (
    slot_id      TEXT PRIMARY KEY,
    floor        TEXT NOT NULL,
    slot_size    TEXT NOT NULL,
    zone         TEXT NOT NULL,
    is_available INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS parking_sessions (
    id                 INTEGER PRIMARY KEY AUTOINCREMENT,
    slot_id            TEXT NOT NULL REFERENCES parking_slots(slot_id),
    plate              TEXT,
    vehicle_type       TEXT NOT NULL,
    day_type           TEXT NOT NULL,
    visit_purpose      TEXT NOT NULL,
    entry_hour         INTEGER NOT NULL,
    predicted_duration REAL NOT NULL,
    preferred_zone     TEXT NOT NULL,
    assigned_zone      TEXT NOT NULL,
    fallback           INTEGER NOT NULL DEFAULT 0,
    entered_at         TEXT NOT NULL,
    exited_at          TEXT,
    actual_duration    REAL
);

-- At most one open session per slot, and per number plate.
CREATE UNIQUE INDEX IF NOT EXISTS uq_open_session_slot
    ON parking_sessions(slot_id) WHERE exited_at IS NULL;
CREATE UNIQUE INDEX IF NOT EXISTS uq_open_session_plate
    ON parking_sessions(plate) WHERE exited_at IS NULL AND plate IS NOT NULL;
"""


def connect(db_path):
    """Open a connection in autocommit mode; callers manage transactions explicitly
    with BEGIN IMMEDIATE so that allocation is atomic across threads/processes."""
    conn = sqlite3.connect(db_path, timeout=15, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db(db_path, slots_csv, reset=False):
    """Create tables and load the slot layout. Safe to run repeatedly.

    Existing slots keep their availability; their floor/size/zone are synced
    with the CSV. With reset=True all sessions are deleted and every slot is
    freed.
    """
    slots = pd.read_csv(slots_csv)
    conn = connect(db_path)
    try:
        conn.executescript(SCHEMA)
        conn.execute("BEGIN IMMEDIATE")
        if reset:
            conn.execute("DELETE FROM parking_sessions")
            conn.execute("UPDATE parking_slots SET is_available = 1")
        conn.executemany(
            """
            INSERT INTO parking_slots (slot_id, floor, slot_size, zone, is_available)
            VALUES (?, ?, ?, ?, 1)
            ON CONFLICT(slot_id) DO UPDATE SET
                floor = excluded.floor,
                slot_size = excluded.slot_size,
                zone = excluded.zone
            """,
            slots[["slot_id", "floor", "slot_size", "zone"]].itertuples(index=False, name=None),
        )
        conn.execute("COMMIT")
        return conn.execute("SELECT COUNT(*) FROM parking_slots").fetchone()[0]
    finally:
        conn.close()
