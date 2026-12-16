import os
import shutil

import pytest

import config
from app import create_app


@pytest.fixture(scope="session")
def trained_model(tmp_path_factory):
    """Train the model once per test run into a temp dir (from the committed dataset)."""
    d = tmp_path_factory.mktemp("model")
    model_path = d / "model.joblib"
    dataset_path = d / "dataset.csv"
    shutil.copy(config.DATASET_CSV, dataset_path)
    create_app(db_path=str(d / "warmup.db"), model_path=str(model_path), dataset_path=str(dataset_path))
    return str(model_path), str(dataset_path)


@pytest.fixture
def paths(tmp_path, trained_model):
    model_path, dataset_path = trained_model
    return {
        "db_path": str(tmp_path / "test.db"),
        "model_path": model_path,
        "dataset_path": dataset_path,
    }


@pytest.fixture
def app(paths):
    return create_app(**paths, admin_token="")


@pytest.fixture
def client(app):
    return app.test_client()


def park(client, vehicle="Sedan", purpose="Grocery", hour=12, day="Weekday", plate=None):
    body = {"vehicle_type": vehicle, "visit_purpose": purpose, "entry_hour": hour, "day_type": day}
    if plate is not None:
        body["plate"] = plate
    return client.post("/api/park", json=body)
