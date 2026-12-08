"""Train the sleep-stage model on real labelled nights and save it into the repository.

    python scripts/prepare_walch.py <unpacked PhysioNet folder> data/walch_csv
    python scripts/train_real_model.py data/walch_csv

Writes backend/app/model_files/stage_model_real.joblib (the model the app loads first) and
stage_model_real.json (its metrics, readable in a pull request). See docs/data/walch.md.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app import config  # noqa: E402
from app.services.real_training import train_real_model  # noqa: E402


def main(csv_dir: str) -> None:
    bundle = train_real_model(csv_dir, config.REAL_MODEL_PATH)
    m = bundle["metrics"]
    print(json.dumps({k: m[k] for k in ("subjects", "scored_minutes", "accuracy", "cohen_kappa", "recall_by_stage")}, indent=2))
    for name, b in m["baselines"].items():
        print(f"baseline {name}: accuracy {b['accuracy']}, kappa {b['cohen_kappa']}")
    for reason in m["rejected_by_parser"]:
        print("left out:", reason)
    print(f"Saved {config.REAL_MODEL_PATH.relative_to(ROOT)}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
