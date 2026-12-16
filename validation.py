"""Request validation for POST /api/park."""
import re

from config import DAY_TYPES, ENTRY_HOUR_MAX, ENTRY_HOUR_MIN, VEHICLE_TYPES, VISIT_PURPOSES

PLATE_RE = re.compile(r"^[A-Z0-9][A-Z0-9 -]{0,14}$")


def _choice(data, key, allowed, errors):
    value = data.get(key)
    if not isinstance(value, str) or value.strip() not in allowed:
        errors.append(f"{key} must be one of {allowed}")
        return None
    return value.strip()


def validate_park_request(data):
    """Return (clean_request, errors). `errors` is empty when the request is valid."""
    if not isinstance(data, dict):
        return None, ["Request body must be a JSON object"]

    errors = []
    clean = {
        "vehicle_type": _choice(data, "vehicle_type", VEHICLE_TYPES, errors),
        "day_type": _choice(data, "day_type", DAY_TYPES, errors),
        "visit_purpose": _choice(data, "visit_purpose", VISIT_PURPOSES, errors),
    }

    hour = data.get("entry_hour", 12)
    if isinstance(hour, str) and hour.strip().lstrip("-").isdigit():
        hour = int(hour.strip())
    if isinstance(hour, bool) or not isinstance(hour, int) or not (
        ENTRY_HOUR_MIN <= hour <= ENTRY_HOUR_MAX
    ):
        errors.append(f"entry_hour must be a whole number between {ENTRY_HOUR_MIN} and {ENTRY_HOUR_MAX}")
    clean["entry_hour"] = hour

    plate = data.get("plate")
    if plate is None or (isinstance(plate, str) and not plate.strip()):
        clean["plate"] = None
    elif not isinstance(plate, str) or not PLATE_RE.match(" ".join(plate.upper().split())):
        errors.append("plate must be 1-15 letters, digits, spaces or dashes")
    else:
        clean["plate"] = " ".join(plate.upper().split())

    return (None, errors) if errors else (clean, [])
