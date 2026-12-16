"""Print occupancy and the currently parked vehicles."""
from config import DB_PATH, SLOTS_CSV
from db import connect, init_db

if __name__ == "__main__":
    init_db(DB_PATH, SLOTS_CSV)
    conn = connect(DB_PATH)
    total, free = conn.execute(
        "SELECT COUNT(*), SUM(is_available) FROM parking_slots").fetchone()
    print(f"Slots: {total} total, {free} available, {total - free} occupied\n")

    rows = conn.execute("""
        SELECT s.slot_id, s.slot_size, s.zone, p.plate, p.vehicle_type,
               p.visit_purpose, p.predicted_duration, p.entered_at
        FROM parking_slots s
        LEFT JOIN parking_sessions p ON p.slot_id = s.slot_id AND p.exited_at IS NULL
        WHERE s.is_available = 0 ORDER BY s.slot_id
    """).fetchall()
    if not rows:
        print("No occupied slots.")
    for r in rows:
        pred = f"{r['predicted_duration']:.2f}h" if r["predicted_duration"] is not None else "-"
        print(f"{r['slot_id']:6} {r['slot_size']:6} {r['zone']:6} {r['plate'] or '-':12} "
              f"{r['vehicle_type'] or '-':9} {r['visit_purpose'] or '-':12} pred {pred:7} since {r['entered_at'] or '-'}")
    conn.close()
