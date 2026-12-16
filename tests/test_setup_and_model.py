import joblib
import pandas as pd

import config
import ml
from allocation import candidate_order, zone_for_duration
from db import connect, init_db
from generate_slots import build_layout


def test_init_db_is_idempotent_and_keeps_occupancy(tmp_path):
    db = str(tmp_path / "x.db")
    assert init_db(db, config.SLOTS_CSV) == 100
    con = connect(db)
    con.execute("UPDATE parking_slots SET is_available = 0 WHERE slot_id = 'A-01'")
    con.close()
    assert init_db(db, config.SLOTS_CSV) == 100          # second run must not crash
    con = connect(db)
    assert con.execute("SELECT is_available FROM parking_slots WHERE slot_id='A-01'").fetchone()[0] == 0
    con.close()
    init_db(db, config.SLOTS_CSV, reset=True)
    con = connect(db)
    assert con.execute("SELECT MIN(is_available) FROM parking_slots").fetchone()[0] == 1
    con.close()


def test_committed_layout_matches_generator_and_is_balanced():
    committed = pd.read_csv(config.SLOTS_CSV)
    pd.testing.assert_frame_equal(committed, build_layout())
    counts = committed.groupby(["slot_size", "zone"]).size()
    assert len(counts) == 9 and counts.min() >= 5          # every size exists in every zone


def test_dataset_generation_is_reproducible():
    pd.testing.assert_frame_equal(ml.generate_dataset(200, seed=1), ml.generate_dataset(200, seed=1))


def test_model_uses_more_than_purpose(trained_model):
    bundle = joblib.load(trained_model[0])
    base = {"vehicle_type": "Sedan", "day_type": "Weekday", "visit_purpose": "Office_Work", "entry_hour": 8}
    early = ml.predict_duration(bundle, base)
    late = ml.predict_duration(bundle, {**base, "entry_hour": 16})
    assert early - late > 2                      # arriving later at the office means a shorter stay
    weekday_shop = ml.predict_duration(bundle, {**base, "visit_purpose": "Shopping", "entry_hour": 12})
    weekend_shop = ml.predict_duration(bundle, {**base, "visit_purpose": "Shopping", "entry_hour": 12, "day_type": "Weekend"})
    assert weekend_shop > weekday_shop


def test_stale_model_is_retrained(tmp_path, trained_model):
    model_path = tmp_path / "m.joblib"
    bundle = joblib.load(trained_model[0])
    bundle["sklearn_version"] = "0.0.1"
    joblib.dump(bundle, model_path)
    fresh = ml.load_or_train(str(model_path), trained_model[1])
    assert fresh["sklearn_version"] != "0.0.1"
    assert joblib.load(model_path)["sklearn_version"] == fresh["sklearn_version"]


def test_corrupt_model_is_retrained(tmp_path, trained_model):
    model_path = tmp_path / "m.joblib"
    model_path.write_bytes(b"not a pickle")
    assert "pipeline" in ml.load_or_train(str(model_path), trained_model[1])


def test_zone_thresholds():
    assert zone_for_duration(1.99) == "Near"
    assert zone_for_duration(2.0) == "Middle"
    assert zone_for_duration(4.0) == "Middle"
    assert zone_for_duration(4.01) == "Far"


def test_candidate_order():
    order = candidate_order("Sedan", "Middle")
    assert order[0] == ("Medium", "Middle")
    assert ("Small", "Middle") not in order                 # never downsize
    assert order[:3] == [("Medium", "Middle"), ("Medium", "Far"), ("Medium", "Near")]
    assert order[3][0] == "Large"
