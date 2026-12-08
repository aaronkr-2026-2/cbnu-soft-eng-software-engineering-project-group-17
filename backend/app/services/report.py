"""Weekly report in plain words (issue F13): this week compared with the week before.

"This week" is the 7 days ending with the most recent night, not the calendar week, so the
report is never empty on a Monday. Each line says the average, the change and what it means,
using the same thresholds as the rest of the app (metrics.SCORE_BANDS, insights thresholds).
"""
from datetime import date, timedelta

import numpy as np

from .explain import duration_text
from .insights import bedtime_hour

DAYS = 7
MIN_NIGHTS_TO_COMPARE = 3  # fewer nights in the previous week: show this week only

# label, how to read a night, how to print a value, how to print a change, which direction is better (+1 higher, -1 lower)
METRICS = [
    ("Sleep score", lambda n: n["summary"]["score"], lambda v: f"{v:.0f}", lambda d: f"{d:.0f} points", +1),
    ("Time asleep", lambda n: n["summary"]["total_sleep_min"], duration_text, duration_text, +1),
    ("Time in bed asleep", lambda n: n["summary"]["efficiency"] * 100, lambda v: f"{v:.0f}%", lambda d: f"{d:.0f} percentage points", +1),
    ("Deep sleep", lambda n: n["summary"]["deep_pct"], lambda v: f"{v:.0f}% of sleep", lambda d: f"{d:.0f} percentage points", +1),
    ("Time to fall asleep", lambda n: n["summary"]["sleep_latency_min"], lambda v: f"{v:.0f} min", lambda d: f"{d:.0f} min", -1),
    ("Awake during the night", lambda n: n["summary"]["waso_min"], lambda v: f"{v:.0f} min", lambda d: f"{d:.0f} min", -1),
]
DIARY = [
    ("Steps", "steps", lambda v: f"{v:,.0f}"),
    ("Caffeine after 14:00", "caffeine_cups", lambda v: f"{v:.1f} drinks"),
    ("Alcohol", "alcohol_units", lambda v: f"{v:.1f} units"),
    ("Stress (1-5)", "stress", lambda v: f"{v:.1f}"),
]
# Changes smaller than this are reported as "about the same" (noise between weeks).
SAME = {"Sleep score": 3, "Time asleep": 15, "Time in bed asleep": 2, "Deep sleep": 2, "Time to fall asleep": 5,
        "Awake during the night": 5}


def _window(nights: list[dict], end: date, days: int) -> list[dict]:
    start = end - timedelta(days=days - 1)
    return [n for n in nights if start <= date.fromisoformat(n["night_date"]) <= end]


def _change_text(label: str, now: float, before: float, fmt_diff, better: int) -> str:
    diff = now - before
    if abs(diff) < SAME[label]:
        return "about the same"
    direction = "better" if diff * better > 0 else "worse"
    return f"{'up' if diff > 0 else 'down'} {fmt_diff(abs(diff))} ({direction})"


def weekly_report(nights: list[dict], context: dict[str, dict]) -> dict | None:
    """`nights` oldest -> newest (summaries are enough). None when there are no nights."""
    if not nights:
        return None
    end = date.fromisoformat(nights[-1]["night_date"])
    this_week = _window(nights, end, DAYS)
    previous = _window(nights, end - timedelta(days=DAYS), DAYS)
    compare = len(previous) >= MIN_NIGHTS_TO_COMPARE

    items = []
    for label, read, fmt, fmt_diff, better in METRICS:
        now = float(np.mean([read(n) for n in this_week]))
        item = {"label": label, "value": fmt(now)}
        if compare:
            before = float(np.mean([read(n) for n in previous]))
            item["previous"] = fmt(before)
            item["change"] = _change_text(label, now, before, fmt_diff, better)
        items.append(item)

    bed_std = float(np.std([bedtime_hour(n["start"]) for n in this_week])) * 60 if len(this_week) >= 3 else None
    diary = []
    for label, key, fmt in DIARY:
        values = [context[n["night_date"]][key] for n in this_week if context.get(n["night_date"], {}).get(key) is not None]
        if values:
            diary.append({"label": label, "value": fmt(float(np.mean(values))), "days": len(values)})

    best = max(this_week, key=lambda n: n["summary"]["score"])
    worst = min(this_week, key=lambda n: n["summary"]["score"])
    asleep = float(np.mean([n["summary"]["total_sleep_min"] for n in this_week]))
    summary = f"In the 7 days up to {end.isoformat()} you recorded {len(this_week)} night(s) and slept {duration_text(asleep)} on average."
    if compare:
        summary += f" Compared with the week before, the average sleep score is {items[0]['change']}."
    else:
        summary += " There are not enough nights in the week before for a comparison."
    return {
        "from": (end - timedelta(days=DAYS - 1)).isoformat(),
        "to": end.isoformat(),
        "nights": len(this_week),
        "previous_nights": len(previous),
        "summary": summary,
        "items": items,
        "bedtime_variation_min": round(bed_std) if bed_std is not None else None,
        "diary": diary,
        "best_night": {"date": best["night_date"], "score": best["summary"]["score"]},
        "worst_night": {"date": worst["night_date"], "score": worst["summary"]["score"]},
        "note": "General wellness information, not medical advice.",
    }
