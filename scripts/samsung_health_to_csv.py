"""Turn one night from a Samsung Health export into a CSV that Sheepcounter can import.

    python scripts/samsung_health_to_csv.py <export folder> <evening date YYYY-MM-DD> [output.csv]

<export folder> is the unpacked folder from Samsung Health -> Settings -> Download personal data.
<evening date> is the date the night started (the night from 1 to 2 March is 2026-03-01).
Runs on your computer: only the chosen night is written out. See docs/data/samsung-health.md.
"""
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.services.samsung_health import SamsungExportError, convert_night  # noqa: E402


def main(export_dir: str, evening: str, out: str | None) -> None:
    night_date = date.fromisoformat(evening)
    try:
        night, notes = convert_night(export_dir, night_date)
    except SamsungExportError as exc:
        sys.exit(f"Could not convert this night: {exc}")
    out_path = Path(out or f"samsung_night_{night_date.isoformat()}.csv")
    night.to_csv(out_path, index=False)
    for note in notes:
        print(note)
    print(f"Wrote {out_path}. Import it with 'Import CSV' in Sheepcounter.")


if __name__ == "__main__":
    if len(sys.argv) not in (3, 4):
        sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2], sys.argv[3] if len(sys.argv) == 4 else None)
