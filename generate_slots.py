"""Generate the parking slot layout (parking_slots_dataset.csv).

Sizes are interleaved along each floor so every floor and every zone has
Small, Medium and Large slots (roughly 30/40/30 overall).
"""
import pandas as pd

from config import SLOTS_CSV

FLOORS = {"A": 40, "B": 35, "C": 25}
SIZE_PATTERN = ["Small", "Medium", "Large", "Medium", "Small",
                "Large", "Medium", "Small", "Medium", "Large"]


def zone_for_position(i, total):
    if i <= int(total * 0.3):
        return "Near"
    if i <= int(total * 0.7):
        return "Middle"
    return "Far"


def build_layout():
    slots = []
    for floor, total in FLOORS.items():
        for i in range(1, total + 1):
            slots.append({
                "slot_id": f"{floor}-{i:02d}",
                "floor": floor,
                "slot_size": SIZE_PATTERN[(i - 1) % len(SIZE_PATTERN)],
                "zone": zone_for_position(i, total),
            })
    return pd.DataFrame(slots)


if __name__ == "__main__":
    df = build_layout()
    df.to_csv(SLOTS_CSV, index=False)
    print(f"Wrote {len(df)} slots to {SLOTS_CSV}")
    print(df.pivot_table(index="slot_size", columns="zone", values="slot_id", aggfunc="count"))
