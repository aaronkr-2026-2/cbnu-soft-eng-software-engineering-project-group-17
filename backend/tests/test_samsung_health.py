"""Samsung Health export -> Sheepcounter CSV (issue F14), on hand-made folders with the export's layout."""
import json
from datetime import date, datetime, timedelta

import pytest

from app.services.parser import parse_csv
from app.services.samsung_health import SamsungExportError, convert_night, parse_offset, read_export_csv

HR = "com.samsung.health.heart_rate."


def write_csv(path, data_type, prefix, columns, rows):
    """An export CSV: metadata line, prefixed header, rows ending with a trailing comma."""
    lines = [f"{data_type},6313006,3", ",".join(prefix + c for c in columns) + ","]
    lines += [",".join(str(v) for v in row) + "," for row in rows]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def utc_ms(local: datetime, offset_hours=9) -> int:
    return int((local - timedelta(hours=offset_hours) - datetime(1970, 1, 1)).total_seconds() * 1000)


@pytest.fixture
def export(tmp_path):
    """Korea time (UTC+0900). Night of 2026-03-01: per-minute heart rate 22:30-01:29, sleep 23:10-01:00, some SpO2."""
    folder = tmp_path / "samsunghealth_charlie_20260302"
    (folder / "jsons" / "com.samsung.shealth.tracker.heart_rate" / "a").mkdir(parents=True)
    summaries = []
    for hour in range(3):
        start = datetime(2026, 3, 1, 22, 30) + timedelta(hours=hour)
        name = f"a{hour}-binning.com.samsung.health.heart_rate.binning_data.json"
        minutes = [{"heart_rate": 60 + (i % 5), "heart_rate_max": 70, "heart_rate_min": 55,
                    "start_time": utc_ms(start + timedelta(minutes=i)), "end_time": utc_ms(start + timedelta(minutes=i)) + 59000}
                   for i in range(60)]
        (folder / "jsons" / "com.samsung.shealth.tracker.heart_rate" / "a" / name).write_text(json.dumps(minutes))
        utc = (start - timedelta(hours=9)).strftime("%Y-%m-%d %H:%M:%S.000")
        summaries.append([utc, "UTC+0900", 62, 70, 55, name])
    summaries.append(["2026-03-01 03:00:00.000", "UTC+0900", 88, "", "", ""])  # a single daytime reading, outside the night
    write_csv(folder / "com.samsung.shealth.tracker.heart_rate.20260302103000.csv", "com.samsung.shealth.tracker.heart_rate", HR,
              ["start_time", "time_offset", "heart_rate", "max", "min", "binning_data"], summaries)
    write_csv(folder / "com.samsung.shealth.sleep.20260302103000.csv", "com.samsung.shealth.sleep", "com.samsung.health.sleep.",
              ["start_time", "end_time", "time_offset"], [["2026-03-01 14:10:00.000", "2026-03-01 16:00:00.000", "UTC+0900"]])
    write_csv(folder / "com.samsung.shealth.tracker.oxygen_saturation.20260302103000.csv", "com.samsung.shealth.tracker.oxygen_saturation",
              "com.samsung.health.oxygen_saturation.", ["start_time", "time_offset", "spo2"],
              [["2026-03-01 14:20:00.000", "UTC+0900", 96], ["2026-03-01 14:21:00.000", "UTC+0900", 95]])
    return folder


def test_offsets():
    assert parse_offset("UTC+0900") == timedelta(hours=9)
    assert parse_offset("UTC-0330") == -timedelta(hours=3, minutes=30)
    assert parse_offset(float("nan")) == timedelta(0)


def test_export_csv_metadata_line_prefixes_and_trailing_comma(export):
    df = read_export_csv(next(export.glob("com.samsung.shealth.tracker.heart_rate.*.csv")))
    assert list(df.columns) == ["start_time", "time_offset", "heart_rate", "max", "min", "binning_data"]
    assert len(df) == 4


def test_night_is_cut_to_the_sleep_session_in_local_time(export):
    night, notes = convert_night(export, date(2026, 3, 1))
    assert night["timestamp"].iloc[0] == "2026-03-01T23:10:00"   # 14:10 UTC + 9 h
    assert night["timestamp"].iloc[-1] == "2026-03-02T01:00:00"
    assert len(night) == 111 and night["heart_rate"].between(60, 64).all()
    assert night["spo2"].notna().sum() == 2
    assert "sleep session recorded by Samsung Health" in notes[0]


def test_converted_night_passes_the_app_parser(export):
    night, _ = convert_night(export, date(2026, 3, 1))
    df, warnings = parse_csv(night.to_csv(index=False).encode())
    assert len(df) == 111 and "spo2" in df.columns


def test_sparse_heart_rate_explains_how_to_fix_it(tmp_path):
    folder = tmp_path / "export"
    folder.mkdir()
    rows = [[(datetime(2026, 3, 1, 14, 0) + timedelta(minutes=10 * i)).strftime("%Y-%m-%d %H:%M:%S.000"), "UTC+0900", 60, "", "", ""]
            for i in range(30)]
    write_csv(folder / "com.samsung.shealth.tracker.heart_rate.1.csv", "com.samsung.shealth.tracker.heart_rate", HR,
              ["start_time", "time_offset", "heart_rate", "max", "min", "binning_data"], rows)
    with pytest.raises(SamsungExportError, match="Measure continuously"):
        convert_night(folder, date(2026, 3, 1))


def test_wrong_folder_and_missing_night(export, tmp_path):
    with pytest.raises(SamsungExportError, match="No heart-rate file"):
        convert_night(tmp_path, date(2026, 3, 1))
    with pytest.raises(SamsungExportError, match="No heart-rate readings"):
        convert_night(export, date(2026, 2, 10))
