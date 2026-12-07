"""Convert the Walch et al. (2019) Apple Watch + polysomnography dataset into Sheepcounter CSVs.

Dataset: "Motion and heart rate from a wrist-worn wearable and labeled sleep from
polysomnography", PhysioNet, https://doi.org/10.13026/hmhs-py35 (ODC-By 1.0). 31 adults wore
an Apple Watch during one night in a sleep lab; technicians scored the polysomnography.

Files per subject (all times in seconds since the start of the polysomnography):
    heart_rate/<id>_heartrate.txt      "t,bpm"          about one value every 5 s
    motion/<id>_acceleration.txt       "t x y z" in g   10-60 values per second
    labels/<id>_labeled_sleep.txt      "t stage"        one label per 30-s epoch

The output has the columns the import endpoint reads (timestamp, heart_rate, movement) plus
`stage_true`, so a converted night goes through the app's own parser (`parse_csv`) exactly
like a user's file. Only the training script reads `stage_true`.

The dataset is not stored in git (2.2 GB); see docs/data/walch.md for how to get it.
"""
from datetime import datetime, timedelta

import numpy as np
import pandas as pd

# Polysomnography stage codes -> the app's four classes. 4 is the old "N4" (now part of N3).
# -1 means "not scored" (for example while the equipment was set up) and is dropped.
STAGE_MAP = {0: "wake", 1: "light", 2: "light", 3: "deep", 4: "deep", 5: "rem"}

# Movement index (0-100, the CSV's `movement` column) from the accelerometer:
# per minute, the standard deviation of the acceleration magnitude, minus the sensor noise
# seen when the wrist lies still, times a scale. The standard deviation (not the mean) is used
# because the mean is shifted by each watch's calibration offset; the deviation is not.
# Chosen by looking at the data (docs/data/walch.md): still sleep ~0.0015-0.002 g -> 0,
# typical awake minutes 0.01-0.05 g -> 4-24, vigorous movement 0.2 g -> 99.
NOISE_FLOOR_G = 0.002
MOVEMENT_PER_G = 500

# The date is irrelevant for training; the time of day keeps the night plausible (starts 23:00).
NIGHT_START = datetime(2019, 1, 1, 23, 0)


def minute_labels(labels: pd.DataFrame) -> pd.Series:
    """Two 30-s labels per minute -> one: wake if either half is wake, else the first scored half.

    Waking up wins because a minute containing 30 s of wakefulness is not "asleep" for the
    metrics the app computes (latency, time awake). Index: minute number since PSG start.
    """
    scored = labels[labels["stage"].isin(STAGE_MAP)].copy()
    scored["class"] = scored["stage"].map(STAGE_MAP)
    scored["minute"] = (scored["t"] // 60).astype(int)

    def pick(classes: pd.Series) -> str:
        return "wake" if (classes == "wake").any() else classes.iloc[0]

    return scored.groupby("minute")["class"].agg(pick)


def minute_heart_rate(heart_rate: pd.DataFrame, minutes: pd.Index) -> pd.Series:
    """Mean bpm per minute; NaN where the watch recorded nothing (the parser decides what to do with gaps)."""
    hr = heart_rate.assign(minute=(heart_rate["t"] // 60).astype(int)).groupby("minute")["bpm"].mean()
    return hr.reindex(minutes)


def minute_movement(motion: pd.DataFrame, minutes: pd.Index) -> pd.Series:
    """Movement index per minute from raw acceleration (see NOISE_FLOOR_G / MOVEMENT_PER_G)."""
    magnitude = np.sqrt(motion["x"] ** 2 + motion["y"] ** 2 + motion["z"] ** 2)
    spread = magnitude.groupby((motion["t"] // 60).astype(int)).std()
    index = ((spread - NOISE_FLOOR_G) * MOVEMENT_PER_G).clip(0, 100)
    return index.reindex(minutes)


def convert_subject(heart_rate: pd.DataFrame, motion: pd.DataFrame, labels: pd.DataFrame) -> pd.DataFrame:
    """One subject's three files -> one night in the app's CSV format, cropped to the scored period."""
    stages = minute_labels(labels)
    if stages.empty:
        return pd.DataFrame(columns=["timestamp", "heart_rate", "movement", "stage_true"])
    minutes = pd.RangeIndex(stages.index.min(), stages.index.max() + 1)
    first = minutes[0]
    return pd.DataFrame(
        {
            "timestamp": [(NIGHT_START + timedelta(minutes=int(m - first))).strftime("%Y-%m-%dT%H:%M:%S") for m in minutes],
            "heart_rate": minute_heart_rate(heart_rate, minutes).round(1).to_numpy(),
            "movement": minute_movement(motion, minutes).round(2).to_numpy(),
            "stage_true": stages.reindex(minutes).to_numpy(),
        }
    )


def read_subject(dataset_dir, subject: str) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Read one subject's files from the unpacked PhysioNet folder."""
    heart_rate = pd.read_csv(f"{dataset_dir}/heart_rate/{subject}_heartrate.txt", header=None, names=["t", "bpm"])
    motion = pd.read_csv(f"{dataset_dir}/motion/{subject}_acceleration.txt", sep=" ", header=None,
                         names=["t", "x", "y", "z"], dtype="float64")
    labels = pd.read_csv(f"{dataset_dir}/labels/{subject}_labeled_sleep.txt", sep=" ", header=None, names=["t", "stage"])
    return heart_rate, motion, labels
