"""Converting the Walch et al. dataset, and training on labelled real nights (issue F10).

The dataset itself is not in the repository, so these tests use tiny hand-made inputs with the
same layout. They must not need the network or the 2.2 GB download.
"""
import numpy as np
import pandas as pd
import pytest

from app.services import walch
from app.services.real_training import evaluate_per_person, load_labelled_nights, scores, train_real_model


def labels(*codes, start=0):
    """30-s epochs starting at `start` seconds."""
    return pd.DataFrame({"t": [start + 30 * i for i in range(len(codes))], "stage": list(codes)})


def test_two_half_minute_labels_become_one_minute_label():
    # minute 0: N2 + N3 -> first half (light); minute 1: N2 + wake -> wake wins; minute 2: REM + REM
    result = walch.minute_labels(labels(2, 3, 2, 0, 5, 5))
    assert list(result) == ["light", "wake", "rem"]


def test_unscored_and_old_n4_codes():
    result = walch.minute_labels(labels(-1, -1, -1, 4, 4, 3))
    assert list(result.index) == [1, 2]          # minute 0 was not scored at all
    assert list(result) == ["deep", "deep"]      # minute 1: unscored + N4 -> N4 -> deep


def test_heart_rate_is_averaged_per_minute_and_missing_minutes_stay_empty():
    hr = pd.DataFrame({"t": [0, 5, 10, 125], "bpm": [60, 62, 64, 70]})
    result = walch.minute_heart_rate(hr, pd.RangeIndex(0, 3))
    assert result.iloc[0] == 62 and np.isnan(result.iloc[1]) and result.iloc[2] == 70


def test_movement_index_from_acceleration():
    t = np.arange(0, 120, 0.1)
    still = np.ones(600)                               # minute 0: exactly 1 g, no spread
    moving = 1 + 0.1 * np.sign(np.sin(np.arange(600)))  # minute 1: magnitude jumps by +-0.1 g
    motion = pd.DataFrame({"t": t, "x": np.zeros(1200), "y": np.zeros(1200), "z": np.concatenate([still, moving])})
    result = walch.minute_movement(motion, pd.RangeIndex(0, 2))
    assert result.iloc[0] == 0
    assert result.iloc[1] == pytest.approx((0.1 - walch.NOISE_FLOOR_G) * walch.MOVEMENT_PER_G, rel=0.05)


def test_convert_subject_crops_to_the_scored_period_and_uses_the_app_format():
    lab = labels(-1, -1, 2, 2, 5, 5, 0, 0)            # minutes 1-3 scored
    hr = pd.DataFrame({"t": np.arange(-600, 300, 5.0), "bpm": 60.0})
    motion = pd.DataFrame({"t": np.arange(-600, 300, 0.5), "x": 0.0, "y": 0.0, "z": 1.0})
    night = walch.convert_subject(hr, motion, lab)
    assert list(night.columns) == ["timestamp", "heart_rate", "movement", "stage_true"]
    assert list(night["stage_true"]) == ["light", "rem", "wake"]
    assert night["timestamp"].iloc[0] == "2019-01-01T23:00:00"


# ----- training on labelled real-format nights --------------------------------------------------

@pytest.fixture(scope="module")
def labelled_dir(tmp_path_factory, sample_nights):
    """Six nights written like prepare_walch.py writes them (simulated here, the format is what matters)."""
    folder = tmp_path_factory.mktemp("walch_csv")
    for i, night in enumerate(sample_nights[:6]):
        df = night["data"][["timestamp", "heart_rate", "movement", "stage_true"]].copy()
        df["timestamp"] = df["timestamp"].dt.strftime("%Y-%m-%dT%H:%M:%S")
        df.to_csv(folder / f"subject{i}.csv", index=False)
    broken = df.drop(index=range(100, 110))  # a 10-minute heart-rate gap: the app's parser rejects it
    broken.to_csv(folder / "subject_gap.csv", index=False)
    return folder


def test_labelled_nights_go_through_the_app_parser(labelled_dir):
    nights, rejected = load_labelled_nights(labelled_dir)
    assert len(nights) == 6
    assert len(rejected) == 1 and rejected[0].startswith("subject_gap:") and "gap" in rejected[0]
    assert nights[0]["data"]["stage_true"].notna().all()


def test_scores_are_hand_checkable():
    result = scores(["wake", "light", "light", "deep"], ["wake", "light", "deep", "deep"])
    assert result["accuracy"] == 0.75
    assert result["recall_by_stage"] == {"wake": 1.0, "light": 0.5, "deep": 1.0, "rem": 0.0}


def test_evaluation_is_per_person(labelled_dir):
    nights, _ = load_labelled_nights(labelled_dir)
    result = evaluate_per_person(nights, ["hr_rel", "hr_std_5", "hr_std_15", "mov_5", "mov_15", "night_frac"])
    assert 0 <= result["accuracy"] <= 1
    assert sum(map(sum, result["confusion_matrix"]["rows_true_cols_predicted"])) == sum(len(n["data"]) for n in nights)


def test_train_real_model_writes_model_and_metrics(labelled_dir, tmp_path):
    bundle = train_real_model(labelled_dir, tmp_path / "model.joblib")
    metrics = bundle["metrics"]
    assert (tmp_path / "model.joblib").exists() and (tmp_path / "model.json").exists()
    assert metrics["subjects"] == 6 and metrics["required_columns"] == ["heart_rate", "movement"]
    assert "hrv_rel" not in metrics["features"]
    assert set(metrics["baselines"]) == {"always_light", "rules", "model_trained_on_simulated_nights"}
