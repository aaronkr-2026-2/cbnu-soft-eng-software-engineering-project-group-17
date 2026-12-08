"""The committed model trained on real recordings (backend/app/model_files), and how the app chooses a model."""
from datetime import date
from pathlib import Path

import pytest

from app import config
from app.services import staging, training
from app.services.pipeline import build_night_document
from app.services.synthetic import generate_nights

COMMITTED = Path(__file__).resolve().parents[1] / "app" / "model_files" / "stage_model_real.joblib"
needs_model = pytest.mark.skipif(not COMMITTED.exists(), reason="the committed real model is not in this checkout")


@pytest.fixture
def real_model(monkeypatch):
    monkeypatch.setattr(config, "REAL_MODEL_PATH", COMMITTED)
    staging.reset_model_cache()
    yield training.load_real_model()
    staging.reset_model_cache()


@needs_model
def test_committed_model_loads_and_says_how_it_was_made(real_model):
    assert real_model is not None, "the model must load with the pinned scikit-learn version"
    metrics = real_model["metrics"]
    assert metrics["trained_on"] == "walch-2019" and metrics["subjects"] >= 20
    assert metrics["required_columns"] == ["heart_rate", "movement"]
    # The honest comparison the README quotes: the real model beats every baseline on agreement.
    assert all(metrics["cohen_kappa"] > b["cohen_kappa"] for b in metrics["baselines"].values())


@needs_model
def test_imports_use_the_real_model_and_demo_nights_the_simulated_one(real_model):
    night = generate_nights(1, seed=5, last_night=date(2026, 3, 1))[0]["data"]
    assert build_night_document(night, source="import")["stage_method"] == "ml-real"
    assert build_night_document(night, source="synthetic")["stage_method"] == "ml"


@needs_model
def test_heart_rate_and_movement_are_enough_for_the_real_model(real_model):
    night = generate_nights(1, seed=5, last_night=date(2026, 3, 1))[0]["data"].drop(columns=["hrv_rmssd", "spo2", "resp_rate"])
    assert build_night_document(night, source="import")["stage_method"] == "ml-real"


def test_without_the_file_imports_fall_back_to_the_synthetic_model(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "REAL_MODEL_PATH", tmp_path / "missing.joblib")
    staging.reset_model_cache()
    night = generate_nights(1, seed=5, last_night=date(2026, 3, 1))[0]["data"]
    assert build_night_document(night, source="import")["stage_method"] == "ml"
    staging.reset_model_cache()


@needs_model
def test_model_info_describes_both_models(real_model, client):
    body = client.get("/api/model-info").json()
    assert body["trained_on"] == "walch-2019" and "sklearn_version" not in body
    assert "real recordings" in body["summary_text"] and "Demo nights are simulated" in body["summary_text"]
    assert body["demo_model"]["trained_on"] == "synthetic"
