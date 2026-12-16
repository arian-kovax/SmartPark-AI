"""Synthetic data generation, training, and loading of the duration model."""
import logging
import os
import warnings
from datetime import datetime, timezone

import joblib
import numpy as np
import pandas as pd
import sklearn
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import RandomForestRegressor
from sklearn.metrics import mean_absolute_error
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder

from allocation import zone_for_duration
from config import (
    DAY_TYPES,
    ENTRY_HOUR_MAX,
    ENTRY_HOUR_MIN,
    RANDOM_SEED,
    VEHICLE_TYPES,
    VISIT_PURPOSES,
)

log = logging.getLogger(__name__)

BUNDLE_FORMAT = 2
CATEGORICAL = ["vehicle_type", "day_type", "visit_purpose"]
NUMERIC = ["entry_hour"]
FEATURES = CATEGORICAL + NUMERIC
TARGET = "stay_duration"

# Typical stay (hours) per purpose before adjustments
BASE_RANGE = {
    "Quick_Pickup": (0.1, 0.5),
    "Grocery": (0.5, 1.5),
    "Dining": (1.0, 2.0),
    "Shopping": (1.0, 3.0),
    "Movies": (2.5, 3.5),
    "Office_Work": (7.0, 9.0),
}
CLOSING_HOUR = 24  # the complex closes at midnight


def _duration(rng, vehicle, hour, day, purpose):
    lo, hi = BASE_RANGE[purpose]
    d = rng.uniform(lo, hi)

    if purpose == "Office_Work":
        # Workday ends around 18:00-19:00: arriving later means a shorter stay
        d = min(d, max(19 - hour, 1.0))
        if day == "Weekend":
            d *= 0.6                      # weekend office visits are shorter
    if day == "Weekend" and purpose in ("Shopping", "Dining", "Grocery"):
        d *= 1.3                          # leisurely weekend trips
    if purpose == "Dining" and hour >= 18:
        d += 0.5                          # dinner lasts longer than lunch
    if purpose in ("Shopping", "Grocery") and vehicle == "SUV":
        d *= 1.15                         # family trips / bigger shops
    if purpose == "Quick_Pickup" and 17 <= hour <= 19:
        d += 0.15                         # rush-hour queues

    d *= rng.uniform(0.9, 1.1)            # individual variation
    d = min(d, CLOSING_HOUR - hour)       # cannot stay past closing
    return round(max(d, 0.05), 2)


def generate_dataset(n=2000, seed=RANDOM_SEED):
    rng = np.random.default_rng(seed)
    rows = []
    for _ in range(n):
        vehicle = str(rng.choice(VEHICLE_TYPES))
        hour = int(rng.integers(ENTRY_HOUR_MIN, ENTRY_HOUR_MAX + 1))
        day = str(rng.choice(DAY_TYPES))
        purpose = str(rng.choice(VISIT_PURPOSES))
        rows.append([vehicle, hour, day, purpose, _duration(rng, vehicle, hour, day, purpose)])
    return pd.DataFrame(
        rows, columns=["vehicle_type", "entry_hour", "day_type", "visit_purpose", TARGET]
    )


def build_pipeline(seed=RANDOM_SEED):
    pre = ColumnTransformer([
        ("cat", OneHotEncoder(handle_unknown="ignore"), CATEGORICAL),
        ("num", "passthrough", NUMERIC),
    ])
    model = RandomForestRegressor(n_estimators=200, min_samples_leaf=3, random_state=seed)
    return Pipeline([("pre", pre), ("model", model)])


def train(df, seed=RANDOM_SEED):
    """Train on `df` and return a bundle with the fitted pipeline and metrics."""
    X, y = df[FEATURES], df[TARGET]
    X_train, X_test, y_train, y_test = train_test_split(X, y, test_size=0.2, random_state=seed)

    pipe = build_pipeline(seed).fit(X_train, y_train)
    pred = pipe.predict(X_test)

    # Baseline: average duration of the visit purpose (what the old data reduced to)
    purpose_mean = y_train.groupby(X_train["visit_purpose"]).mean()
    baseline = X_test["visit_purpose"].map(purpose_mean).fillna(y_train.mean())

    true_zone = y_test.map(zone_for_duration)
    metrics = {
        "mae_hours": round(float(mean_absolute_error(y_test, pred)), 3),
        "baseline_mae_hours": round(float(mean_absolute_error(y_test, baseline)), 3),
        "zone_accuracy": round(float((pd.Series(pred, index=y_test.index).map(zone_for_duration) == true_zone).mean()), 3),
        "baseline_zone_accuracy": round(float((baseline.map(zone_for_duration) == true_zone).mean()), 3),
        "train_rows": int(len(X_train)),
        "test_rows": int(len(X_test)),
    }

    # Refit on all data for serving
    pipe = build_pipeline(seed).fit(X, y)
    return {
        "format": BUNDLE_FORMAT,
        "pipeline": pipe,
        "sklearn_version": sklearn.__version__,
        "trained_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "metrics": metrics,
    }


def train_and_save(model_path, dataset_path):
    if not os.path.exists(dataset_path):
        log.info("Dataset %s missing, generating it", dataset_path)
        generate_dataset().to_csv(dataset_path, index=False)
    bundle = train(pd.read_csv(dataset_path))
    joblib.dump(bundle, model_path)
    return bundle


def load_or_train(model_path, dataset_path):
    """Load the saved model; retrain if it is missing, unreadable, or was built
    with a different scikit-learn version (pickles are not portable across versions)."""
    if os.path.exists(model_path):
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                bundle = joblib.load(model_path)
            if (
                isinstance(bundle, dict)
                and bundle.get("format") == BUNDLE_FORMAT
                and bundle.get("sklearn_version") == sklearn.__version__
            ):
                return bundle
            log.warning("Model at %s is stale (format/version mismatch), retraining", model_path)
        except Exception as exc:  # corrupt or incompatible pickle
            log.warning("Could not load model at %s (%s), retraining", model_path, exc)
    else:
        log.info("No model at %s, training one", model_path)
    return train_and_save(model_path, dataset_path)


def predict_duration(bundle, req):
    row = pd.DataFrame([{k: req[k] for k in FEATURES}])
    return max(float(bundle["pipeline"].predict(row)[0]), 0.05)
