import sqlite3
import threading

import pytest

from app import create_app
from tests.conftest import park


def test_index_and_static(client):
    assert client.get("/").status_code == 200
    assert client.get("/static/app.js").status_code == 200


def test_options(client):
    d = client.get("/api/options").get_json()
    assert d["vehicle_types"] == ["Hatchback", "Sedan", "SUV"]
    assert d["entry_hour_range"] == [8, 22]


def test_model_info(client):
    m = client.get("/api/model").get_json()["metrics"]
    assert m["mae_hours"] < m["baseline_mae_hours"]


def test_park_success_creates_session(client):
    r = park(client, "SUV", "Movies", plate="ka 01  ab 1234")
    assert r.status_code == 200
    d = r.get_json()
    assert d["success"] and d["slot_size"] == "Large" and d["plate"] == "KA 01 AB 1234"
    assert d["fallback"] is False and d["zone"] == d["preferred_zone"]

    sessions = client.get("/api/sessions?status=active").get_json()
    assert [s["slot_id"] for s in sessions] == [d["assigned_slot"]]
    stats = client.get("/api/slots/stats").get_json()
    assert stats["occupied"] == 1 and stats["sessions"]["active"] == 1


@pytest.mark.parametrize("body", [
    [1, 2],
    "just a string",
    {"vehicle_type": None, "day_type": "Weekday", "visit_purpose": "Dining"},
    {"vehicle_type": "Truck", "day_type": "Weekday", "visit_purpose": "Dining"},
    {"vehicle_type": "SUV", "day_type": "Weekday", "visit_purpose": "Dining", "entry_hour": 7},
    {"vehicle_type": "SUV", "day_type": "Weekday", "visit_purpose": "Dining", "entry_hour": "12.5"},
    {"vehicle_type": "SUV", "day_type": "Weekday", "visit_purpose": "Dining", "entry_hour": True},
    {"vehicle_type": "SUV", "day_type": "Weekday", "visit_purpose": "Dining", "plate": "<script>"},
    {"vehicle_type": "SUV", "day_type": "Weekday", "visit_purpose": "Dining", "plate": 123},
])
def test_park_rejects_bad_input(client, body):
    r = client.post("/api/park", json=body)
    assert r.status_code == 400
    assert r.get_json()["success"] is False


def test_park_rejects_non_json(client):
    r = client.post("/api/park", data="not json", content_type="application/json")
    assert r.status_code == 400 and r.is_json


def test_numeric_string_hour_accepted(client):
    assert park(client, hour="9").status_code == 200


def test_same_plate_cannot_park_twice(client):
    assert park(client, plate="AB-123").status_code == 200
    r = park(client, plate="ab-123")
    assert r.status_code == 409 and "already parked" in r.get_json()["error"]


def _occupy(db_path, where, params=()):
    con = sqlite3.connect(db_path)
    con.execute(f"UPDATE parking_slots SET is_available = 0 WHERE {where}", params)
    con.commit()
    con.close()


def test_zone_fallback(client, paths):
    pref = park(client, "Hatchback", "Quick_Pickup").get_json()
    assert pref["zone"] == "Near"
    _occupy(paths["db_path"], "slot_size = 'Small' AND zone = 'Near'")
    d = park(client, "Hatchback", "Quick_Pickup").get_json()
    assert d["success"] and d["fallback"]
    assert d["slot_size"] == "Small" and d["zone"] == "Middle"
    assert "Near zone was full" in d["fallback_reason"]


def test_size_upgrade_fallback(client, paths):
    _occupy(paths["db_path"], "slot_size = 'Small'")
    d = park(client, "Hatchback", "Quick_Pickup").get_json()
    assert d["success"] and d["slot_size"] == "Medium" and d["zone"] == "Near"


def test_suv_never_gets_smaller_slot(client, paths):
    _occupy(paths["db_path"], "slot_size = 'Large'")
    r = park(client, "SUV", "Movies")
    assert r.status_code == 409
    d = r.get_json()
    assert d["success"] is False and d["slot_size"] == "Large" and "predicted_duration" in d


def test_concurrent_parking_never_double_books(paths):
    app = create_app(**paths)
    results = []

    def worker():
        results.append(park(app.test_client(), "SUV", "Office_Work", hour=9).get_json())

    threads = [threading.Thread(target=worker) for _ in range(40)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    slots = [r["assigned_slot"] for r in results if r["success"]]
    assert len(slots) == len(set(slots))          # no slot handed out twice
    large_total = sum(r["total"] for r in app.test_client().get("/api/slots/stats").get_json()["by_size"]
                      if r["slot_size"] == "Large")
    assert len(slots) == min(40, large_total)


def test_release_closes_session(client):
    slot = park(client, plate="REL1").get_json()["assigned_slot"]
    r = client.post(f"/api/release/{slot}")
    assert r.status_code == 200
    d = r.get_json()
    assert d["session_id"] is not None and d["actual_duration"] >= 0

    done = client.get("/api/sessions?status=completed").get_json()
    assert done[0]["slot_id"] == slot and done[0]["exited_at"]
    assert client.get("/api/slots/stats").get_json()["sessions"]["observed_mae_hours"] is not None
    # plate may park again after leaving
    assert park(client, plate="REL1").status_code == 200


def test_release_errors(client):
    assert client.post("/api/release/A-01").status_code == 400   # already free
    assert client.post("/api/release/ZZ-99").status_code == 404


def test_reset_closes_all_sessions(client):
    for _ in range(3):
        park(client)
    d = client.post("/api/reset").get_json()
    assert d["success"] and d["sessions_closed"] == 3
    stats = client.get("/api/slots/stats").get_json()
    assert stats["available"] == stats["total"] and stats["sessions"]["active"] == 0


def test_reset_requires_token_when_configured(paths):
    c = create_app(**paths, admin_token="s3cret").test_client()
    assert c.post("/api/reset").status_code == 401
    assert c.post("/api/reset", headers={"X-Admin-Token": "wrong"}).status_code == 401
    assert c.post("/api/reset", headers={"X-Admin-Token": "s3cret"}).status_code == 200


def test_sessions_query_validation(client):
    assert client.get("/api/sessions?status=bogus").status_code == 400
    assert client.get("/api/sessions?limit=abc").status_code == 400


def test_unknown_api_route_is_json_404(client):
    r = client.get("/api/nope")
    assert r.status_code == 404 and r.is_json
