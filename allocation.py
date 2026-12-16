"""Slot allocation, release and reset. Every write runs in one BEGIN IMMEDIATE
transaction, so two concurrent requests can never be given the same slot."""
from contextlib import contextmanager
from datetime import datetime, timezone

from config import (
    MIDDLE_MAX_HOURS,
    NEAR_MAX_HOURS,
    SIZE_FOR_VEHICLE,
    SIZE_ORDER,
    ZONE_FALLBACK,
)


class AllocationError(Exception):
    """Base class for expected allocation failures (mapped to HTTP 4xx)."""
    status = 400


class NoSlotAvailable(AllocationError):
    status = 409


class PlateAlreadyParked(AllocationError):
    status = 409


class SlotNotFound(AllocationError):
    status = 404


class SlotNotOccupied(AllocationError):
    status = 400


def zone_for_duration(hours):
    if hours < NEAR_MAX_HOURS:
        return "Near"
    if hours <= MIDDLE_MAX_HOURS:
        return "Middle"
    return "Far"


def candidate_order(vehicle_type, preferred_zone):
    """(size, zone) pairs to try, best first: the exact size in every zone
    (preferred zone first), then each larger size the same way."""
    size = SIZE_FOR_VEHICLE[vehicle_type]
    sizes = SIZE_ORDER[SIZE_ORDER.index(size):]
    return [(s, z) for s in sizes for z in ZONE_FALLBACK[preferred_zone]]


def _now():
    return datetime.now(timezone.utc)


def _iso(dt):
    return dt.isoformat(timespec="seconds")


@contextmanager
def _write_txn(conn):
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    conn.execute("COMMIT")


def allocate(conn, req, predicted_duration):
    """Reserve the best free slot for a validated request and open a session.

    `req` has vehicle_type, day_type, visit_purpose, entry_hour and plate (or None).
    """
    preferred_zone = zone_for_duration(predicted_duration)
    preferred_size = SIZE_FOR_VEHICLE[req["vehicle_type"]]

    with _write_txn(conn):
        if req.get("plate"):
            open_session = conn.execute(
                "SELECT slot_id FROM parking_sessions WHERE plate = ? AND exited_at IS NULL",
                (req["plate"],),
            ).fetchone()
            if open_session:
                raise PlateAlreadyParked(
                    f"Vehicle {req['plate']} is already parked in slot {open_session['slot_id']}."
                )

        row = size = zone = None
        for size, zone in candidate_order(req["vehicle_type"], preferred_zone):
            row = conn.execute(
                """
                SELECT slot_id, floor FROM parking_slots
                WHERE slot_size = ? AND zone = ? AND is_available = 1
                ORDER BY floor, slot_id
                LIMIT 1
                """,
                (size, zone),
            ).fetchone()
            if row:
                break
        if not row:
            raise NoSlotAvailable(
                f"No slot that fits a {req['vehicle_type']} is available right now."
            )

        conn.execute(
            "UPDATE parking_slots SET is_available = 0 WHERE slot_id = ?", (row["slot_id"],)
        )
        fallback = (size, zone) != (preferred_size, preferred_zone)
        cur = conn.execute(
            """
            INSERT INTO parking_sessions (
                slot_id, plate, vehicle_type, day_type, visit_purpose, entry_hour,
                predicted_duration, preferred_zone, assigned_zone, fallback, entered_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                row["slot_id"], req.get("plate"), req["vehicle_type"], req["day_type"],
                req["visit_purpose"], req["entry_hour"], predicted_duration,
                preferred_zone, zone, int(fallback), _iso(_now()),
            ),
        )

    reasons = []
    if zone != preferred_zone:
        reasons.append(f"{preferred_zone} zone was full")
    if size != preferred_size:
        reasons.append(f"no {preferred_size} slot free, upgraded to {size}")

    return {
        "session_id": cur.lastrowid,
        "assigned_slot": row["slot_id"],
        "floor": row["floor"],
        "zone": zone,
        "slot_size": size,
        "preferred_zone": preferred_zone,
        "preferred_size": preferred_size,
        "fallback": fallback,
        "fallback_reason": "; ".join(reasons) or None,
        "plate": req.get("plate"),
    }


def _close_open_sessions(conn, where_sql="", params=()):
    now = _now()
    rows = conn.execute(
        f"SELECT id, entered_at FROM parking_sessions WHERE exited_at IS NULL {where_sql}",
        params,
    ).fetchall()
    closed = []
    for r in rows:
        hours = (now - datetime.fromisoformat(r["entered_at"])).total_seconds() / 3600
        conn.execute(
            "UPDATE parking_sessions SET exited_at = ?, actual_duration = ? WHERE id = ?",
            (_iso(now), round(hours, 4), r["id"]),
        )
        closed.append({"session_id": r["id"], "actual_duration": round(hours, 4)})
    return closed


def release(conn, slot_id):
    """Free an occupied slot and close its session (if it has one)."""
    with _write_txn(conn):
        row = conn.execute(
            "SELECT is_available FROM parking_slots WHERE slot_id = ?", (slot_id,)
        ).fetchone()
        if not row:
            raise SlotNotFound(f"Slot {slot_id} not found")
        if row["is_available"] == 1:
            raise SlotNotOccupied(f"Slot {slot_id} is already available")
        conn.execute("UPDATE parking_slots SET is_available = 1 WHERE slot_id = ?", (slot_id,))
        closed = _close_open_sessions(conn, "AND slot_id = ?", (slot_id,))
    result = {"slot_id": slot_id, "session_id": None, "actual_duration": None}
    if closed:
        result.update(closed[0])
    return result


def reset_all(conn):
    """Free every slot and close all open sessions."""
    with _write_txn(conn):
        closed = _close_open_sessions(conn)
        conn.execute("UPDATE parking_slots SET is_available = 1")
    return len(closed)
