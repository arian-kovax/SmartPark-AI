"""Shared configuration and domain constants for SmartPark AI."""
import os

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# Paths (override with environment variables, e.g. in tests or deployments)
DB_PATH = os.environ.get("SMARTPARK_DB_PATH", os.path.join(BASE_DIR, "parking_system.db"))
MODEL_PATH = os.environ.get("SMARTPARK_MODEL_PATH", os.path.join(BASE_DIR, "parking_model.joblib"))
SLOTS_CSV = os.path.join(BASE_DIR, "parking_slots_dataset.csv")
DATASET_CSV = os.path.join(BASE_DIR, "synthetic_parking_dataset.csv")
STATIC_DIR = os.path.join(BASE_DIR, "static")

# Optional shared secret required by POST /api/reset when set
ADMIN_TOKEN = os.environ.get("SMARTPARK_ADMIN_TOKEN") or None

RANDOM_SEED = 42

# ── Domain ────────────────────────────────────────────────────────────────────
VEHICLE_TYPES = ["Hatchback", "Sedan", "SUV"]
DAY_TYPES = ["Weekday", "Weekend"]
VISIT_PURPOSES = ["Quick_Pickup", "Grocery", "Dining", "Shopping", "Movies", "Office_Work"]
ENTRY_HOUR_MIN, ENTRY_HOUR_MAX = 8, 22

SIZE_FOR_VEHICLE = {"Hatchback": "Small", "Sedan": "Medium", "SUV": "Large"}
SIZE_ORDER = ["Small", "Medium", "Large"]          # a vehicle may use its own size or larger
ZONES = ["Near", "Middle", "Far"]

# Predicted stay (hours) → preferred zone
NEAR_MAX_HOURS = 2.0      # < 2h        → Near
MIDDLE_MAX_HOURS = 4.0    # 2h – 4h     → Middle, otherwise Far

# When the preferred zone is full, try these next. Short stays stay close to the
# entrance; long stays are pushed outwards so Near slots remain free for quick visits.
ZONE_FALLBACK = {
    "Near": ["Near", "Middle", "Far"],
    "Middle": ["Middle", "Far", "Near"],
    "Far": ["Far", "Middle", "Near"],
}
