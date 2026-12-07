"""Plain-language explanations of a night, the forecast and the sleep-stage model.

Feedback round 1 asked how someone who is not technical ("grandma") could read the results.
Everything here turns numbers the app already computes into short sentences. The texts are
built on the server, not in the browser, so they are covered by the same pytest tests as the
numbers they describe.

The traffic light of each metric comes straight from the score breakdown in metrics.py:
the same bands that give the points decide the colour, so the text and the score agree.
"""
from .metrics import SCORE_BANDS

# Breakdown points (0-100) at or above which a metric is green / yellow; below yellow is red.
GREEN_FROM = 80
YELLOW_FROM = 40
LIGHT_WORDS = {"green": "Good", "yellow": "Could be better", "red": "Needs attention"}

# Duration thresholds for the first sentence of the headline (minutes asleep).
MUCH_LESS_MIN = 6 * 60
RECOMMENDED_MIN, RECOMMENDED_MAX = SCORE_BANDS["duration"][1], SCORE_BANDS["duration"][2]

# What the headline says about the best and the worst metric (duration has its own sentence).
POSITIVE = {
    "efficiency": "you spent most of your time in bed asleep",
    "deep": "you got a healthy amount of deep sleep",
    "rem": "you got a healthy amount of dream (REM) sleep",
    "latency": "you fell asleep quickly",
    "waso": "you slept through the night with little time awake",
}
NEGATIVE_LOW = {
    "efficiency": "you spent quite a lot of time in bed awake",
    "deep": "deep sleep was on the low side",
    "rem": "dream (REM) sleep was on the low side",
    "latency": "it took you a while to fall asleep",
    "waso": "you were awake for a while during the night",
}
NEGATIVE_HIGH = {  # deep and REM sleep can also be outside the usual range on the high side
    "deep": "deep sleep was higher than usual",
    "rem": "dream (REM) sleep was higher than usual",
}

# Forecast components (names come from forecast.py) -> how the reason is said.
FORECAST_REASONS = {
    "Last night's sleep score": "last night's sleep",
    "Sleep debt (7 nights)": "the sleep you missed over the past week",
    "Bedtime regularity": "how much your bedtime changed",
}
GOOD_COMPONENT = 70


def _first_upper(text: str) -> str:
    """Capitalise the first letter only (str.capitalize would also lower-case 'REM')."""
    return text[:1].upper() + text[1:]


def duration_text(minutes: float) -> str:
    return f"{int(minutes // 60)} h {int(round(minutes % 60)):02d} min"


def light_for(points: float) -> str:
    return "green" if points >= GREEN_FROM else "yellow" if points >= YELLOW_FROM else "red"


def _is_high(metric: str, summary: dict) -> bool:
    """True when a stage share lost points for being above its full-points range."""
    value = summary["deep_pct"] if metric == "deep" else summary["rem_pct"]
    return value > SCORE_BANDS[metric][2]


def _item(metric: str, label: str, light: str, text: str) -> dict:
    return {"metric": metric, "label": label, "light": light, "word": LIGHT_WORDS[light], "text": text}


def _metric_items(summary: dict, breakdown: dict) -> list[dict]:
    deep_lo, deep_hi = SCORE_BANDS["deep"][1:3]
    rem_lo, rem_hi = SCORE_BANDS["rem"][1:3]
    eff_full = round(SCORE_BANDS["efficiency"][1] * 100)
    latency_full = SCORE_BANDS["latency"][2]
    waso_full = SCORE_BANDS["waso"][2]
    awakenings = summary["awakenings"]  # wake runs of 2+ minutes, see metrics.py
    woke = "no longer awakenings" if awakenings == 0 else f"{awakenings} longer awakening{'s' if awakenings != 1 else ''}"
    texts = {
        "duration": ("Time asleep", f"You slept {duration_text(summary['total_sleep_min'])}. Adults usually need "
                     f"{RECOMMENDED_MIN // 60}-{RECOMMENDED_MAX // 60} hours."),
        "efficiency": ("Efficiency", f"You were asleep for {round(summary['efficiency'] * 100)}% of the time in bed. "
                       f"{eff_full}% or more is ideal."),
        "deep": ("Deep sleep", f"Deep sleep made up {summary['deep_pct']:.0f}% of your sleep. It is the most restful stage, "
                 f"when the body recovers; {deep_lo}-{deep_hi}% is typical."),
        "rem": ("REM sleep", f"Dream (REM) sleep made up {summary['rem_pct']:.0f}% of your sleep. It helps memory and mood; "
                f"{rem_lo}-{rem_hi}% is typical."),
        "latency": ("Fell asleep after", f"You fell asleep after {summary['sleep_latency_min']} minutes. "
                    f"Falling asleep within about {latency_full} minutes is ideal."),
        "waso": ("Awake during night", f"After falling asleep, you were awake for {summary['waso_min']} minutes in total ({woke}). "
                 f"Up to about {waso_full} minutes is ideal."),
    }
    return [_item(metric, label, light_for(breakdown[metric]), text) for metric, (label, text) in texts.items()]


def _oxygen_item(summary: dict) -> dict | None:
    if summary.get("odi") is None:
        return None  # the file had no SpO2 column
    if summary.get("spo2_attention"):
        return _item("oxygen", "Blood oxygen", "yellow",
                     f"Your blood oxygen dipped about {summary['odi']:.0f} times per hour of sleep (lowest reading {summary['spo2_min']}%). "
                     "A watch cannot diagnose anything, but if this happens often, especially with loud snoring or daytime "
                     "sleepiness, mention it to a doctor.")
    return _item("oxygen", "Blood oxygen", "green",
                 f"No repeated dips in your blood oxygen (lowest reading {summary['spo2_min']}%; single short dips are common).")


def _duration_sentence(minutes: float) -> str:
    slept = f"You slept {duration_text(minutes)}"
    if minutes < MUCH_LESS_MIN:
        return f"{slept}, much less than the {RECOMMENDED_MIN // 60}-{RECOMMENDED_MAX // 60} hours adults usually need."
    if minutes < RECOMMENDED_MIN:
        return f"{slept}, a bit less than recommended."
    if minutes <= RECOMMENDED_MAX:
        return f"{slept}, within the recommended {RECOMMENDED_MIN // 60}-{RECOMMENDED_MAX // 60} hours."
    return f"{slept}, more than the usual {RECOMMENDED_MIN // 60}-{RECOMMENDED_MAX // 60} hours."


def headline(summary: dict, breakdown: dict) -> str:
    """One or two sentences: how long, the best thing and the weakest thing about the night."""
    first = _duration_sentence(summary["total_sleep_min"])
    others = {m: v for m, v in breakdown.items() if m != "duration"}
    best = max(others, key=others.get)
    worst = min(others, key=others.get)
    good = POSITIVE[best] if others[best] >= GREEN_FROM else None
    if others[worst] < GREEN_FROM:
        bad = NEGATIVE_HIGH[worst] if worst in NEGATIVE_HIGH and _is_high(worst, summary) else NEGATIVE_LOW[worst]
    else:
        bad = None
    if good and bad:
        second = f"{_first_upper(good)}, but {bad}."
    elif good:
        second = f"{_first_upper(good)}, and nothing else stood out."
    elif bad:
        second = f"{_first_upper(bad)}."
    else:
        second = ""
    return f"{first} {second}".strip()


def explain_night(summary: dict) -> dict:
    """{'headline': str, 'items': [{metric, label, light, word, text}, ...]} for one night's summary."""
    if summary["total_sleep_min"] == 0:
        return {"headline": "No sleep was detected in this recording.", "items": []}
    breakdown = summary["score_breakdown"]
    items = _metric_items(summary, breakdown)
    oxygen = _oxygen_item(summary)
    if oxygen:
        items.append(oxygen)
    return {"headline": headline(summary, breakdown), "items": items}


def explain_forecast(result: dict) -> str:
    """'Expected energy tomorrow: moderate, mostly because of ...' from the forecast's components."""
    weakest = min(result["components"], key=lambda c: c["value"])
    if weakest["value"] >= GOOD_COMPONENT:
        reason = "mostly thanks to good, regular sleep recently"
    else:
        reason = f"mostly because of {FORECAST_REASONS.get(weakest['name'], weakest['name'].lower())}"
    return f"Expected energy tomorrow: {result['label']}, {reason}. This is a rough estimate from a fixed formula."


def explain_model(metrics: dict) -> str:
    """What the sleep-stage model does, what it was checked on and what it does not know."""
    recall = metrics.get("recall_by_stage") or {}
    names = {"wake": "being awake", "light": "light sleep", "deep": "deep sleep", "rem": "REM sleep"}
    with_hrv = "hrv_rel" in metrics.get("features", [])
    signals = "your heart rate, heart-rate variability and movement" if with_hrv else "your heart rate and movement"
    parts = [f"Sleep stages are estimated for every minute from {signals}."]
    if metrics.get("trained_on") == "synthetic":
        parts.append(f"The model was trained on simulated nights. On {metrics['test_nights']} simulated nights it had never seen, "
                     f"it picked the right stage {metrics['accuracy'] * 100:.0f}% of the time.")
    else:
        people = metrics.get("subjects")
        parts.append(f"The model was trained on real recordings from {people} people whose sleep was also measured in a sleep lab. "
                     f"Tested on people it had not seen, it picked the right stage {metrics['accuracy'] * 100:.0f}% of the time.")
    if recall:
        best = max(recall, key=recall.get)
        worst = min(recall, key=recall.get)
        parts.append(f"It recognises {names.get(best, best)} best and {names.get(worst, worst)} worst.")
    if metrics.get("trained_on") == "synthetic":
        parts.append("It has not been tested on real people yet, so real accuracy will be lower.")
    else:
        parts.append("A watch cannot measure brain activity, so the estimate is much less exact than a sleep lab.")
    return " ".join(parts)
