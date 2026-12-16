"""Generate the synthetic training data (synthetic_parking_dataset.csv).

Seeded, so the output is reproducible. See ml._duration for how stay duration
depends on purpose, entry hour, day type and vehicle type.
"""
import argparse

from config import DATASET_CSV, RANDOM_SEED
from ml import generate_dataset

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rows", type=int, default=2000)
    parser.add_argument("--seed", type=int, default=RANDOM_SEED)
    args = parser.parse_args()

    df = generate_dataset(args.rows, args.seed)
    df.to_csv(DATASET_CSV, index=False)
    print(f"Wrote {len(df)} rows to {DATASET_CSV}")
    print(df.groupby("visit_purpose")["stay_duration"].describe()[["mean", "min", "max"]].round(2))
