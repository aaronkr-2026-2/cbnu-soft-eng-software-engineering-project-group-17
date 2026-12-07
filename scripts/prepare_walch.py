"""Convert the Walch et al. Apple Watch + polysomnography dataset into Sheepcounter CSV files.

    python scripts/prepare_walch.py <unpacked PhysioNet folder> data/walch_csv

The folder is the one that contains heart_rate/, motion/ and labels/. One CSV per subject is
written, with the app's columns plus `stage_true`. The conversion rules are in
backend/app/services/walch.py; docs/data/walch.md explains where to download the data.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.services.walch import convert_subject, read_subject  # noqa: E402


def main(dataset_dir: str, out_dir: str) -> None:
    dataset, out = Path(dataset_dir), Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    subjects = sorted(p.name.split("_")[0] for p in (dataset / "labels").glob("*_labeled_sleep.txt"))
    for subject in subjects:
        night = convert_subject(*read_subject(dataset, subject))
        night.to_csv(out / f"{subject}.csv", index=False)
        scored = night["stage_true"].notna().sum()
        missing_hr = night["heart_rate"].isna().sum()
        print(f"{subject}: {len(night)} minutes, {scored} scored, {missing_hr} without heart rate")
    print(f"Wrote {len(subjects)} files to {out}")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2])
