"""Train and evaluate the sleep-stage model on real labelled nights (issue F10).

Input: one CSV per person in the app's import format plus a `stage_true` column, as written by
scripts/prepare_walch.py from the Walch et al. (2019) Apple Watch + polysomnography dataset.
Each file goes through the app's own parser, so the model sees data exactly as it would
arrive from a user, and a file the app would reject is left out (and reported).

Evaluation is per person: GroupKFold keeps all minutes of one person in the same fold, so the
model is always tested on people it has never seen. Splitting by minutes instead would put
neighbouring minutes of the same night into training and test and inflate the score.

The same people are also scored with three baselines, so the model's number means something:
"always light sleep", the app's rule-based method, and the model trained on simulated nights.

Run:  python scripts/train_real_model.py data/walch_csv
"""
import json
from datetime import date
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import sklearn
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import accuracy_score, cohen_kappa_score, confusion_matrix, recall_score
from sklearn.model_selection import GroupKFold

from .features import FEATURE_COLUMNS, FEATURE_COLUMNS_HR_MOV, build_features
from .parser import ParseError, parse_csv
from .staging import heuristic_stages, smooth
from .synthetic import generate_nights

STAGES = ["wake", "light", "deep", "rem"]
N_SPLITS = 5
SYNTHETIC_NIGHTS = 60
REQUIRED_COLUMNS = ["heart_rate", "movement"]  # the real model needs no HRV: the Walch watch did not record it
DATASET = {
    "name": "Walch et al. (2019), Apple Watch + polysomnography",
    "url": "https://doi.org/10.13026/hmhs-py35",
    "licence": "Open Data Commons Attribution License v1.0",
}


def _model() -> RandomForestClassifier:
    # Same settings as the synthetic model (training.py), so the comparison is about the data.
    # n_jobs=1: predicting one night is faster in one thread, especially on Render's 0.1 CPU.
    return RandomForestClassifier(n_estimators=100, max_depth=12, class_weight="balanced", random_state=42, n_jobs=1)


def load_labelled_nights(csv_dir) -> tuple[list[dict], list[str]]:
    """Parse each CSV with the app's parser and attach the true stage per minute."""
    nights, rejected = [], []
    for path in sorted(Path(csv_dir).glob("*.csv")):
        try:
            data, _ = parse_csv(path.read_bytes())
        except ParseError as exc:
            rejected.append(f"{path.stem}: {exc}")
            continue
        truth = pd.read_csv(path, usecols=["timestamp", "stage_true"])
        truth["timestamp"] = pd.to_datetime(truth["timestamp"])
        nights.append({"subject": path.stem, "data": data.merge(truth, on="timestamp", how="left")})
    return nights, rejected


def _labelled_rows(night: dict, features: list[str]) -> tuple[pd.DataFrame, pd.Series]:
    """Features of every minute (context needs the whole night), then only the scored minutes."""
    x = build_features(night["data"])[features]
    y = night["data"]["stage_true"]
    keep = y.notna().to_numpy()
    return x[keep], y[keep]


def _predict_night(model, night: dict, features: list[str]) -> np.ndarray:
    """Predict like the app does (staging.ml_stages): every minute, then smoothing."""
    predicted = smooth(np.array(model.predict(build_features(night["data"])[features]), dtype=object))
    return predicted[night["data"]["stage_true"].notna().to_numpy()]


def scores(y_true, y_pred) -> dict:
    y_true, y_pred = list(y_true), list(y_pred)
    recalls = recall_score(y_true, y_pred, labels=STAGES, average=None, zero_division=0)
    return {
        "accuracy": round(float(accuracy_score(y_true, y_pred)), 3),
        "cohen_kappa": round(float(cohen_kappa_score(y_true, y_pred)), 3),
        "recall_by_stage": {s: round(float(r), 3) for s, r in zip(STAGES, recalls)},
        "confusion_matrix": {"labels": STAGES, "rows_true_cols_predicted": confusion_matrix(y_true, y_pred, labels=STAGES).tolist()},
    }


def evaluate_per_person(nights: list[dict], features: list[str]) -> dict:
    """GroupKFold over people: each prediction comes from a model that never saw that person."""
    truth, predicted = [], []
    folds = GroupKFold(n_splits=min(N_SPLITS, len(nights)))
    for train_idx, test_idx in folds.split(nights, groups=[n["subject"] for n in nights]):
        rows = [_labelled_rows(nights[i], features) for i in train_idx]
        model = _model().fit(pd.concat([x for x, _ in rows]), pd.concat([y for _, y in rows]))
        for i in test_idx:
            truth.extend(nights[i]["data"]["stage_true"].dropna())
            predicted.extend(_predict_night(model, nights[i], features))
    return scores(truth, predicted)


def baselines(nights: list[dict]) -> dict:
    """Scores of simpler methods on exactly the same minutes."""
    truth = [s for n in nights for s in n["data"]["stage_true"].dropna()]
    heuristic = []
    for n in nights:
        signals = n["data"].drop(columns=["stage_true"])
        heuristic.extend(heuristic_stages(signals)[n["data"]["stage_true"].notna().to_numpy()])

    synthetic = generate_nights(SYNTHETIC_NIGHTS, seed=7, last_night=date(2026, 1, 1))
    x = pd.concat([build_features(s["data"])[FEATURE_COLUMNS_HR_MOV] for s in synthetic], ignore_index=True)
    y = pd.concat([s["data"]["stage_true"] for s in synthetic], ignore_index=True)
    sim_model = _model().fit(x, y)
    simulated = [p for n in nights for p in _predict_night(sim_model, n, FEATURE_COLUMNS_HR_MOV)]

    return {
        "always_light": scores(truth, ["light"] * len(truth)),
        "rules": scores(truth, heuristic),
        "model_trained_on_simulated_nights": scores(truth, simulated),
    }


def train_real_model(csv_dir, out_path: Path) -> dict:
    """Evaluate per person, compare with baselines, then train on everyone and save the bundle."""
    nights, rejected = load_labelled_nights(csv_dir)
    if len(nights) < 2:
        raise ValueError(f"Need at least 2 usable nights, found {len(nights)}.")
    features = FEATURE_COLUMNS_HR_MOV
    evaluation = evaluate_per_person(nights, features)
    rows = [_labelled_rows(n, features) for n in nights]
    model = _model().fit(pd.concat([x for x, _ in rows]), pd.concat([y for _, y in rows]))

    metrics = {
        "trained_on": "walch-2019",
        "dataset": DATASET,
        "subjects": len(nights),
        "scored_minutes": int(sum(len(y) for _, y in rows)),
        "rejected_by_parser": rejected,
        "evaluation": f"{min(N_SPLITS, len(nights))}-fold cross-validation grouped by person",
        **{k: evaluation[k] for k in ("accuracy", "cohen_kappa", "recall_by_stage")},
        "confusion_matrix": evaluation["confusion_matrix"],
        "baselines": baselines(nights),
        "features": features,
        "required_columns": REQUIRED_COLUMNS,
        "sklearn_version": sklearn.__version__,
        "warning": f"Tested on {len(nights)} healthy adults with one watch model (people with sleep apnoea were excluded "
                   "from the dataset). A watch cannot measure brain activity; expect errors, especially between REM and light sleep.",
    }
    bundle = {"model": model, "metrics": metrics}
    out_path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(bundle, out_path, compress=3)
    out_path.with_suffix(".json").write_text(json.dumps({k: v for k, v in metrics.items()}, indent=2))
    return bundle


def feature_set_for(bundle: dict) -> list[str]:
    """Features a saved model expects (older bundles did not store them)."""
    return bundle["metrics"].get("features", FEATURE_COLUMNS)
