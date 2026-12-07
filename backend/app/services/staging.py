"""Sleep-stage detection: rule-based heuristic and a scikit-learn model.

Stages: wake, light, deep, rem.

Two methods exist on purpose:
* `heuristic_stages` - transparent rules; works with only heart rate (and
  movement if available). Used when the file lacks HRV or movement.
* `ml_stages` - a RandomForest. Two trained models exist:
  - "real" (method "ml-real"): trained on real Apple Watch nights scored in a sleep lab
    (real_training.py); needs heart rate and movement. Used for the user's own files.
  - "synthetic" (method "ml"): trained on the project's simulator (training.py); needs heart
    rate, HRV and movement. Used for demo nights, because the simulator's movement signal does
    not look like a real watch's and the real model misreads it (docs/data/walch.md), and for
    imports when the real model file is missing.

NEITHER METHOD IS CLINICALLY VALIDATED. Real sleep staging uses EEG
(polysomnography); wearable-based staging from heart rate and movement is an
estimate even in commercial products.
"""
import threading

import numpy as np
import pandas as pd

from .features import FEATURE_COLUMNS, ML_REQUIRED_COLUMNS, build_features

ACTIVE_MOVEMENT = 15.0   # 5-minute mean movement above this = awake (0-100 scale)
ONSET_MINUTES = 10       # this many quiet minutes in a row = fell asleep

_model_lock = threading.Lock()
_models: dict[str, dict | None] = {}  # "synthetic" / "real" -> loaded bundle (None = not available)


# --- helpers ------------------------------------------------------------------

def smooth(labels: np.ndarray, window: int = 5) -> np.ndarray:
    """Replace each label by the most common label among its neighbours.

    Removes one-minute flickers (e.g. deep-light-deep) that are not physiological.
    """
    n = len(labels)
    half = window // 2
    out = labels.copy()
    for i in range(n):
        chunk = labels[max(0, i - half) : min(n, i + half + 1)]
        values, counts = np.unique(chunk, return_counts=True)
        best = values[counts == counts.max()]
        out[i] = labels[i] if labels[i] in best else best[0]
    return out


def _quiet_run_bounds(active: np.ndarray, length: int) -> tuple[int, int] | None:
    """Index of the first and last minute that belong to a run of `length` quiet minutes."""
    quiet = ~active
    n = len(quiet)
    if n < length:
        return None
    run = np.convolve(quiet.astype(int), np.ones(length, dtype=int), mode="valid") == length
    starts = np.flatnonzero(run)
    if len(starts) == 0:
        return None
    return int(starts[0]), int(starts[-1] + length - 1)


# --- method 1: rules ------------------------------------------------------------

def heuristic_stages(df: pd.DataFrame) -> np.ndarray:
    feats = build_features(df)
    n = len(df)
    mov = feats["mov_5"].to_numpy()
    active = mov > ACTIVE_MOVEMENT if "movement" in df else np.zeros(n, dtype=bool)

    stages = np.array(["wake"] * n, dtype=object)
    bounds = _quiet_run_bounds(active, ONSET_MINUTES)
    if bounds is None:
        return stages  # never fell asleep according to the rules
    onset, offset = bounds

    asleep = np.zeros(n, dtype=bool)
    asleep[onset : offset + 1] = ~active[onset : offset + 1]
    if asleep.sum() < 5:
        return stages

    hr_rel = feats["hr_rel"].to_numpy()
    std5 = feats["hr_std_5"].to_numpy()
    std15 = feats["hr_std_15"].to_numpy()
    frac = feats["night_frac"].to_numpy()

    # Thresholds are percentiles of THIS night, so they adapt to the person.
    hr_low = np.percentile(hr_rel[asleep], 25)
    std15_mid = np.percentile(std15[asleep], 50)
    std5_high = np.percentile(std5[asleep], 65)

    stages[asleep] = "light"
    deep = asleep & (hr_rel <= hr_low) & (std15 <= std15_mid) & (mov < 5)
    rem = asleep & ~deep & (std5 >= std5_high) & (frac >= 0.2) & (mov < 10)
    stages[deep] = "deep"
    stages[rem] = "rem"
    return smooth(stages)


# --- method 2: machine learning ----------------------------------------------------

def get_model_bundle(kind: str = "synthetic") -> dict | None:
    """The "synthetic" model (trained on first use if needed) or the committed "real" one (None if missing)."""
    with _model_lock:
        if kind not in _models:
            from . import training  # imported here to avoid a circular import

            _models[kind] = training.load_or_train() if kind == "synthetic" else training.load_real_model()
        return _models[kind]


def reset_model_cache() -> None:
    """Forget the in-memory models (used by tests)."""
    with _model_lock:
        _models.clear()


def _required(bundle: dict) -> list[str]:
    return bundle["metrics"].get("required_columns", ML_REQUIRED_COLUMNS)


def ml_stages(df: pd.DataFrame, bundle: dict) -> np.ndarray:
    feats = build_features(df)[bundle["metrics"].get("features", FEATURE_COLUMNS)]
    predicted = bundle["model"].predict(feats)
    return smooth(np.array(predicted, dtype=object))


def stage_night(df: pd.DataFrame, use_model: bool = True, simulated: bool = False) -> tuple[list[str], str]:
    """Return (stage labels, method: 'ml-real', 'ml' or 'heuristic').

    `simulated` is True for demo nights: they go to the model trained on the simulator.
    """
    if use_model:
        candidates = [("ml", "synthetic")] if simulated else [("ml-real", "real"), ("ml", "synthetic")]
        for method, kind in candidates:
            bundle = get_model_bundle(kind)
            if bundle is not None and all(col in df for col in _required(bundle)):
                return list(ml_stages(df, bundle)), method
    return list(heuristic_stages(df)), "heuristic"
