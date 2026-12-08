"""Turn one night from a Samsung Health data export into a Sheepcounter CSV (issue F14).

How the user gets the export: Samsung Health app -> Settings -> Download personal data. The
result is a folder of CSV files plus a `jsons/` folder. Samsung does not publish the format;
this module follows the layout described by users and tools that read these exports
(see docs/data/samsung-health.md), and it is tested on small hand-made folders with that layout.
It has not yet been checked against a real export: do that before relying on it.

What is read:
* `com.samsung.shealth.tracker.heart_rate.<timestamp>.csv` - heart rate. Rows are single
  readings or hourly summaries; a summary names a `binning_data` JSON file in `jsons/` with
  one entry per minute. Minute entries are used when the file is there.
* `com.samsung.shealth.tracker.oxygen_saturation.<timestamp>.csv` - SpO2, if present.
* `com.samsung.shealth.sleep.<timestamp>.csv` - sleep start and end, if present, to cut the
  night to the time the watch thought you were asleep.

Format details handled here:
* the first line is a metadata line (data type, version), the column header is the second;
* column names carry a prefix such as `com.samsung.health.heart_rate.` (removed);
* times are UTC; `time_offset` (e.g. "UTC+0900") gives the local time, which the app uses;
* rows often end with a trailing comma.

Samsung exports neither per-minute movement nor RMSSD, so imported Samsung nights are staged by
the app's rules, not by a model; the app says so on the night's page.

The conversion runs on the user's own computer (scripts/samsung_health_to_csv.py): only the
one night leaves it, not the whole health history.
"""
import json
import re
from datetime import date, datetime, timedelta
from pathlib import Path

import pandas as pd

from .parser import MAX_GAP_FILL

HEART_RATE_FILES = "com.samsung.shealth.tracker.heart_rate.*.csv"
SPO2_FILES = "com.samsung.shealth.tracker.oxygen_saturation.*.csv"
SLEEP_FILES = "com.samsung.shealth.sleep.*.csv"

# Without a recorded sleep session, a night is everything from 18:00 to 12:00 the next day.
EVENING_HOUR, MORNING_HOUR = 18, 12
_OFFSET = re.compile(r"UTC([+-])(\d{2}):?(\d{2})")


class SamsungExportError(ValueError):
    """The export cannot produce a usable night; the message says what to do."""


def read_export_csv(path: Path) -> pd.DataFrame:
    """Read one export CSV: skip the metadata line, drop column prefixes and the trailing empty column."""
    first_line = path.read_text(encoding="utf-8-sig").split("\n", 1)[0]
    skip = 0 if "start_time" in first_line else 1
    df = pd.read_csv(path, skiprows=skip, index_col=False, encoding="utf-8-sig")
    df.columns = [str(c).rsplit(".", 1)[-1] if str(c).startswith("com.samsung") else str(c) for c in df.columns]
    return df.loc[:, [c for c in df.columns if not c.startswith("Unnamed")]]


def parse_offset(text) -> timedelta:
    """'UTC+0900' -> 9 hours. A missing or unreadable offset counts as UTC."""
    match = _OFFSET.search(str(text)) if isinstance(text, str) else None
    if not match:
        return timedelta(0)
    sign = 1 if match.group(1) == "+" else -1
    return sign * timedelta(hours=int(match.group(2)), minutes=int(match.group(3)))


def _local(start_utc, offset) -> datetime:
    """UTC text ('2026-03-01 14:00:00.000') or epoch milliseconds -> local wall-clock time without a zone."""
    moment = pd.to_datetime(start_utc, unit="ms") if isinstance(start_utc, (int, float)) else pd.to_datetime(start_utc)
    return (moment + offset).to_pydatetime().replace(tzinfo=None)


def _files(export_dir: Path, pattern: str) -> list[Path]:
    return sorted(export_dir.glob(pattern))


def heart_rate_samples(export_dir: Path) -> pd.DataFrame:
    """All heart-rate readings as local time + bpm, using the per-minute JSON files when they exist."""
    json_files = {p.name: p for p in (export_dir / "jsons").rglob("*.json")} if (export_dir / "jsons").exists() else {}
    rows = []
    for path in _files(export_dir, HEART_RATE_FILES):
        for _, row in read_export_csv(path).iterrows():
            offset = parse_offset(row.get("time_offset"))
            binning = row.get("binning_data")
            minutes = json_files.get(str(binning)) if isinstance(binning, str) else None
            if minutes is not None:
                for entry in json.loads(minutes.read_text(encoding="utf-8")):
                    rows.append((_local(entry["start_time"], offset), entry.get("heart_rate")))
            elif pd.notna(row.get("heart_rate")):
                rows.append((_local(row["start_time"], offset), row["heart_rate"]))
    samples = pd.DataFrame(rows, columns=["time", "heart_rate"])
    samples = samples[pd.to_numeric(samples["heart_rate"], errors="coerce").fillna(0) > 0]
    return samples.astype({"heart_rate": float}).sort_values("time").drop_duplicates("time").reset_index(drop=True)


def spo2_samples(export_dir: Path) -> pd.DataFrame:
    rows = []
    for path in _files(export_dir, SPO2_FILES):
        df = read_export_csv(path)
        if "spo2" not in df:
            continue
        for _, row in df.iterrows():
            if pd.notna(row["spo2"]):
                rows.append((_local(row["start_time"], parse_offset(row.get("time_offset"))), float(row["spo2"])))
    return pd.DataFrame(rows, columns=["time", "spo2"])


def sleep_sessions(export_dir: Path) -> list[tuple[datetime, datetime]]:
    sessions = []
    for path in _files(export_dir, SLEEP_FILES):
        df = read_export_csv(path)
        if not {"start_time", "end_time"} <= set(df.columns):
            continue
        for _, row in df.iterrows():
            offset = parse_offset(row.get("time_offset"))
            sessions.append((_local(row["start_time"], offset), _local(row["end_time"], offset)))
    return sessions


def night_window(export_dir: Path, evening: date) -> tuple[datetime, datetime, str]:
    """The longest sleep session that starts on `evening` (18:00-12:00), else that whole window."""
    start = datetime.combine(evening, datetime.min.time()) + timedelta(hours=EVENING_HOUR)
    end = start + timedelta(hours=24 - EVENING_HOUR + MORNING_HOUR)
    sessions = [(a, b) for a, b in sleep_sessions(export_dir) if start <= a < end]
    if sessions:
        a, b = max(sessions, key=lambda s: s[1] - s[0])
        return a, b, "the sleep session recorded by Samsung Health"
    return start, end, f"{EVENING_HOUR}:00 to {MORNING_HOUR}:00 (no sleep session found in the export)"


def convert_night(export_dir, evening: date) -> tuple[pd.DataFrame, list[str]]:
    """One night as a DataFrame in the app's CSV format, plus notes for the user. Raises SamsungExportError."""
    export_dir = Path(export_dir)
    if not _files(export_dir, HEART_RATE_FILES):
        raise SamsungExportError(f"No heart-rate file ({HEART_RATE_FILES}) in {export_dir}. Is this the unpacked export folder?")
    start, end, source = night_window(export_dir, evening)
    hr = heart_rate_samples(export_dir)
    hr = hr[(hr["time"] >= start) & (hr["time"] <= end)]
    if len(hr) < 2:
        raise SamsungExportError(f"No heart-rate readings between {start:%Y-%m-%d %H:%M} and {end:%Y-%m-%d %H:%M}. "
                                 "Was the watch worn that night, and does the export cover that date?")
    typical_gap = hr["time"].diff().dt.total_seconds().median() / 60
    if typical_gap > MAX_GAP_FILL:
        raise SamsungExportError(
            f"The watch recorded heart rate about every {typical_gap:.0f} minutes that night. Sheepcounter needs a reading at least "
            f"every {MAX_GAP_FILL} minutes. On the watch, set Heart rate to 'Measure continuously', wear it to bed, and export again.")

    minute = hr.set_index("time")["heart_rate"].resample("1min").mean().round(1)
    night = pd.DataFrame({"heart_rate": minute})
    spo2 = spo2_samples(export_dir)
    spo2 = spo2[(spo2["time"] >= start) & (spo2["time"] <= end)]
    if not spo2.empty:
        night["spo2"] = spo2.set_index("time")["spo2"].resample("1min").mean().reindex(night.index).round(1)
    night = night.dropna(subset=["heart_rate"]).reset_index().rename(columns={"time": "timestamp"})
    night["timestamp"] = night["timestamp"].dt.strftime("%Y-%m-%dT%H:%M:%S")
    notes = [
        f"Night cut to {source}: {start:%Y-%m-%d %H:%M} to {end:%Y-%m-%d %H:%M}.",
        f"{len(night)} minutes with heart rate" + (", with SpO2." if "spo2" in night else "; no SpO2 in the export."),
        "Samsung exports no per-minute movement, so the app will estimate sleep stages with its rules, not the model.",
    ]
    return night, notes
