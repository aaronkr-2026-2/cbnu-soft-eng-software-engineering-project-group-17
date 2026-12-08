"""Personal insights: correlations between daily factors and sleep, plus recommendations.

Everything here is explainable on purpose: each recommendation carries the
numbers ("evidence") that triggered it. The advice is general sleep-hygiene
guidance, not medical advice.
"""
from datetime import datetime

import numpy as np
import pandas as pd
from scipy.stats import pearsonr

# --- thresholds (kept together so they are easy to find and discuss) ----------
MIN_NIGHTS_FOR_CORRELATION = 7
MIN_NIGHTS_FOR_PERSONAL_RULE = 14
PERSONAL_R_THRESHOLD = 0.4       # |r| at or above this counts as a 'notable' relationship
PERSONAL_P_THRESHOLD = 0.05
WINDOW = 7                       # recent nights used by the rules
SHORT_SLEEP_MIN = 6.5 * 60
IRREGULAR_BEDTIME_STD_H = 1.0
LOW_DEEP_PCT = 10.0
LONG_LATENCY_MIN = 30.0
LOW_EFFICIENCY = 0.85
ODI_ATTENTION_NIGHTS = 2         # nights with an elevated desaturation index in the window

# --- guideline rules on the daily context ------------------------------------------
# General sleep-hygiene guidance that applies to anyone, so (unlike the personal patterns
# below) it does not need weeks of data or day-to-day variation to say something.
MIN_CONTEXT_DAYS = 3             # logged days in the window before a habit is judged at all
LATE_CAFFEINE_SHARE = 0.5        # caffeine after 14:00 on at least half of the logged days
ALCOHOL_UNITS_PER_WEEK = 14      # UK Chief Medical Officers' low-risk drinking guideline
HIGH_STRESS = 4                  # 4 or 5 on the 1-5 scale
HIGH_STRESS_SHARE = 0.5          # ... on at least half of the logged days
LOW_STEPS = 5000                 # common cut-off for a "sedentary" day (Tudor-Locke et al.)
SEVERAL_HABITS = 3               # this many guideline rules at once -> one extra summary note

# --- morning rating vs sleep score (issue F11) ----------------------------------------
MIN_RATINGS = 7                  # same minimum as the correlations
RATING_AGREES_R = 0.3            # |r| from which the score and the rating "move together"

FACTOR_LABELS = {
    "steps": "Steps during the day",
    "caffeine_cups": "Caffeinated drinks after 14:00",
    "alcohol_units": "Alcohol (units)",
    "stress": "Stress level (1-5)",
    "late_workout": "Hard workout within 3 h of bedtime",
    "bedtime_hour": "Bedtime (hour of day)",
}

# How each factor reads in a sentence: "On days with <phrase>, your sleep score was usually lower."
FACTOR_PHRASES = {
    "steps": "more steps",
    "caffeine_cups": "more caffeine after 14:00",
    "alcohol_units": "more alcohol",
    "stress": "more stress",
    "late_workout": "a hard workout late in the evening",
    "bedtime_hour": "a later bedtime",
}

DISCLAIMER = (
    "General wellness information, not medical advice. A correlation shows that two things "
    "moved together in your data; it does not prove that one caused the other."
)


def bedtime_hour(start_iso: str) -> float:
    """Bedtime as hours after noon-of-the-evening, e.g. 23:30 -> 23.5, 00:30 -> 24.5."""
    t = datetime.fromisoformat(start_iso)
    hour = t.hour + t.minute / 60
    return hour + 24 if hour < 12 else hour


def build_table(nights: list[dict], context: dict[str, dict]) -> pd.DataFrame:
    """One row per night: summary metrics + bedtime + that day's context (if any)."""
    rows = []
    for night in nights:
        s = night["summary"]
        row = {
            "night_date": night["night_date"],
            "score": s["score"],
            "tst": s["total_sleep_min"],
            "deep_pct": s["deep_pct"],
            "latency": s["sleep_latency_min"],
            "efficiency": s["efficiency"],
            "odi": s.get("odi"),
            "bedtime_hour": bedtime_hour(night["start"]),
            "rested": night.get("rested", np.nan),
        }
        ctx = context.get(night["night_date"], {})
        for key in ("steps", "caffeine_cups", "alcohol_units", "stress", "late_workout"):
            value = ctx.get(key)
            row[key] = float(value) if value is not None else np.nan
        rows.append(row)
    if not rows:
        return pd.DataFrame()  # no nights yet: callers check `.empty`
    return pd.DataFrame(rows).sort_values("night_date").reset_index(drop=True)


def correlations(table: pd.DataFrame) -> list[dict]:
    """Pearson correlation of each factor with the sleep score (needs enough nights)."""
    results = []
    for factor, label in FACTOR_LABELS.items():
        if factor not in table:
            continue
        pair = table[["score", factor]].dropna()
        if len(pair) < MIN_NIGHTS_FOR_CORRELATION or pair[factor].nunique() < 2 or pair["score"].nunique() < 2:
            continue
        r, p = pearsonr(pair[factor], pair["score"])
        strength = "strong" if abs(r) >= 0.5 else "moderate" if abs(r) >= 0.3 else "weak"
        sentence = (f"On days with {FACTOR_PHRASES[factor]}, your sleep score was usually {'higher' if r > 0 else 'lower'} "
                    f"({len(pair)} nights, {strength} link).")
        results.append(
            {
                "factor": factor,
                "label": label,
                "r": round(float(r), 2),
                "p": round(float(p), 3),
                "n": int(len(pair)),
                "strength": strength,
                "direction": "higher score" if r > 0 else "lower score",
                "sentence": sentence,
                "notable": bool(abs(r) >= PERSONAL_R_THRESHOLD and p < PERSONAL_P_THRESHOLD and len(pair) >= MIN_NIGHTS_FOR_PERSONAL_RULE),
            }
        )
    return sorted(results, key=lambda c: -abs(c["r"]))


# Which block of the page a recommendation belongs to: measured sleep, general habits, or patterns in the user's own data.
GROUP_BY_LEVEL = {"guideline": "habits", "insight": "patterns"}


def _rec(rec_id: str, level: str, title: str, text: str, evidence: str, group: str | None = None) -> dict:
    return {"id": rec_id, "level": level, "group": group or GROUP_BY_LEVEL.get(level, "sleep"),
            "title": title, "text": text, "evidence": evidence}


def guideline_recommendations(recent: pd.DataFrame) -> list[dict]:
    """Advice from the diary itself, compared with general guidelines (not with the user's other days).

    A factor is only judged when it was logged on at least MIN_CONTEXT_DAYS of the recent
    nights: one heavy evening is not a habit.
    """
    out: list[dict] = []

    caffeine = recent["caffeine_cups"].dropna()
    if len(caffeine) >= MIN_CONTEXT_DAYS:
        late_days = int((caffeine >= 1).sum())
        if late_days / len(caffeine) >= LATE_CAFFEINE_SHARE:
            out.append(_rec(
                "late-caffeine", "guideline", "Move caffeine earlier in the day",
                "Caffeine stays in the body for many hours and can make it harder to fall asleep and sleep deeply. "
                "Try to have your last coffee, tea or energy drink before 14:00.",
                f"Caffeine after 14:00 on {late_days} of {len(caffeine)} logged days (average {caffeine.mean():.1f} drinks).",
            ))

    alcohol = recent["alcohol_units"].dropna()
    if len(alcohol) >= MIN_CONTEXT_DAYS:
        per_week = alcohol.mean() * 7
        if per_week > ALCOHOL_UNITS_PER_WEEK:
            out.append(_rec(
                "alcohol", "guideline", "Drink less alcohol, especially in the evening",
                "Alcohol can make you fall asleep faster, but it breaks up sleep in the second half of the night and reduces REM sleep. "
                "Alcohol-free days and stopping a few hours before bed help.",
                f"Average {alcohol.mean():.1f} units a day on {len(alcohol)} logged days, about {per_week:.0f} units a week "
                f"(low-risk guideline: at most {ALCOHOL_UNITS_PER_WEEK} a week).",
            ))

    stress = recent["stress"].dropna()
    if len(stress) >= MIN_CONTEXT_DAYS:
        high_days = int((stress >= HIGH_STRESS).sum())
        if high_days / len(stress) >= HIGH_STRESS_SHARE:
            out.append(_rec(
                "high-stress", "guideline", "Make room to unwind before bed",
                "Stress keeps the body alert at night. A fixed wind-down time, writing tomorrow's worries on paper, "
                "or a short walk or breathing exercise in the evening can help. If stress stays high, talking to someone you trust helps too.",
                f"Stress level {HIGH_STRESS} or 5 on {high_days} of {len(stress)} logged days.",
            ))

    steps = recent["steps"].dropna()
    if len(steps) >= MIN_CONTEXT_DAYS and steps.mean() < LOW_STEPS:
        out.append(_rec(
            "low-activity", "guideline", "Move more during the day",
            "People who are more active during the day usually fall asleep more easily. A daily walk, ideally in daylight, is a good start.",
            f"Average {steps.mean():.0f} steps a day on {len(steps)} logged days (below {LOW_STEPS} counts as a sedentary day).",
        ))

    if len(out) >= SEVERAL_HABITS:
        titles = ", ".join(r["id"].replace("-", " ") for r in out)
        out.insert(0, _rec(
            "several-habits", "attention", "Several habits that affect sleep at the same time",
            "Your diary shows several habits that are known to make sleep worse. Changing one of them at a time, "
            "for a week or two, makes it easier to see what helps.",
            f"{len(out)} guideline rules apply to your recent days: {titles}.",
            group="habits",
        ))
    return out


def pattern_notes(table: pd.DataFrame, corr: list[dict]) -> list[str]:
    """Explain, factor by factor, why no personal pattern is shown yet.

    Mirrors the conditions in `correlations` so the page never stays silent without a reason.
    """
    if table.empty:
        return []
    found = {c["factor"]: c for c in corr}
    notes: list[str] = []
    not_logged: list[str] = []
    for factor, label in FACTOR_LABELS.items():
        if factor == "bedtime_hour":
            continue  # measured, not logged: always present
        pair = table[["score", factor]].dropna()
        if pair.empty:
            not_logged.append(label)
        elif len(pair) < MIN_NIGHTS_FOR_CORRELATION:
            notes.append(f"{label}: logged on {len(pair)} night(s); at least {MIN_NIGHTS_FOR_CORRELATION} are needed to look for a pattern.")
        elif pair[factor].nunique() < 2:
            notes.append(f"{label}: the same value on every logged day, so its link with your sleep cannot be measured. "
                         "A pattern needs days that differ.")
        elif factor in found and len(pair) < MIN_NIGHTS_FOR_PERSONAL_RULE:
            notes.append(f"{label}: {len(pair)} nights so far; a personal pattern is reported from {MIN_NIGHTS_FOR_PERSONAL_RULE} nights on.")
    if not_logged:
        notes.append("Not logged yet: " + ", ".join(not_logged) + ". Add them in the Daily context form below.")
    return notes


def recommendations(table: pd.DataFrame, corr: list[dict]) -> list[dict]:
    """Rule-based advice from the most recent nights."""
    if table.empty:
        return []
    recent = table.tail(WINDOW)
    n = len(recent)
    out: list[dict] = []

    avg_tst = recent["tst"].mean()
    if avg_tst < SHORT_SLEEP_MIN:
        out.append(_rec(
            "short-sleep", "advice", "Aim for more sleep",
            "Your recent sleep is short. Try moving bedtime 15-30 minutes earlier for a week and keep the wake time fixed.",
            f"Average sleep over the last {n} nights: {avg_tst / 60:.1f} h (guideline for adults: 7-9 h).",
        ))

    bed_std = recent["bedtime_hour"].std(ddof=0) if n >= 3 else 0.0
    if bed_std > IRREGULAR_BEDTIME_STD_H:
        out.append(_rec(
            "irregular-bedtime", "advice", "Keep a steadier schedule",
            "Your bedtime varies a lot from night to night. A regular schedule helps the body clock; try to stay within about 30 minutes.",
            f"Bedtime variation (std. deviation) over the last {n} nights: {bed_std * 60:.0f} min.",
        ))

    if recent["deep_pct"].mean() < LOW_DEEP_PCT:
        out.append(_rec(
            "low-deep", "advice", "Support deep sleep",
            "Deep sleep has been low. Keeping the bedroom cool (often suggested: about 16-19 °C), finishing exercise earlier in the evening "
            "and limiting alcohol can help.",
            f"Average deep sleep over the last {n} nights: {recent['deep_pct'].mean():.1f}% of sleep time.",
        ))

    if recent["latency"].mean() > LONG_LATENCY_MIN:
        out.append(_rec(
            "long-latency", "advice", "Wind down before bed",
            "It takes you a while to fall asleep. Try a 30-60 minute wind-down without screens, dim lights, and avoid caffeine for at least 6 hours before bed.",
            f"Average time to fall asleep over the last {n} nights: {recent['latency'].mean():.0f} min.",
        ))

    if recent["efficiency"].mean() < LOW_EFFICIENCY:
        out.append(_rec(
            "low-efficiency", "advice", "Spend less time awake in bed",
            "You spend a lot of time in bed awake. Go to bed when sleepy and get up if you cannot sleep for a long time.",
            f"Average sleep efficiency over the last {n} nights: {recent['efficiency'].mean() * 100:.0f}%.",
        ))

    odi_nights = int((recent["odi"].fillna(0) >= 5.0).sum())
    if odi_nights >= ODI_ATTENTION_NIGHTS:
        out.append(_rec(
            "oxygen-dips", "attention", "Repeated blood-oxygen dips",
            "Your oxygen level dipped repeatedly on several nights. Wearable SpO2 is not a diagnostic tool, but if this continues "
            "(especially with loud snoring or daytime sleepiness) consider discussing it with a doctor.",
            f"{odi_nights} of the last {n} nights had 5 or more desaturation events per hour.",
        ))

    out.extend(guideline_recommendations(recent))

    for c in corr:
        if c["notable"]:
            out.append(_rec(
                f"personal-{c['factor']}", "insight", f"Pattern in your data: {c['label']}",
                f"{c['sentence']} This is a pattern in your own records, not proof of cause.",
                f"Correlation r = {c['r']:+.2f}, p = {c['p']:.3f}, over {c['n']} nights.",
            ))

    if not out:
        out.append(_rec(
            "on-track", "info", "No problems in your sleep measurements",
            "Sleep length, bedtime regularity, deep sleep, time to fall asleep and time awake in bed look fine for the last nights.",
            f"Checked the last {n} nights.",
        ))
    return out


def rating_check(table: pd.DataFrame) -> dict | None:
    """Does the sleep score agree with how rested the user felt? The only check of the score against a person."""
    if table.empty:
        return None
    pair = table[["score", "rested"]].dropna()
    n = len(pair)
    if n < MIN_RATINGS:
        return {"n": n, "r": None, "text": f"Rate at least {MIN_RATINGS} mornings to see whether the sleep score matches "
                                          f"how rested you feel ({n} so far)."}
    if pair["rested"].nunique() < 2 or pair["score"].nunique() < 2:
        return {"n": n, "r": None, "text": "All your ratings are the same, so they cannot be compared with the score yet."}
    r, _ = pearsonr(pair["rested"], pair["score"])
    r = round(float(r), 2)
    if r >= RATING_AGREES_R:
        text = f"The sleep score matches how you feel: after nights with a higher score you usually felt more rested (r = {r:+.2f}, {n} nights)."
    elif r <= -RATING_AGREES_R:
        text = (f"Unusual: after nights with a higher score you felt less rested (r = {r:+.2f}, {n} nights). "
                "The score may be measuring something that does not matter to you.")
    else:
        text = (f"So far the sleep score and how rested you feel do not move together much (r = {r:+.2f}, {n} nights). "
                "The score may miss something that matters to you.")
    return {"n": n, "r": r, "text": text}


def build_insights(nights: list[dict], context: dict[str, dict]) -> dict:
    table = build_table(nights, context)
    corr = correlations(table)
    return {
        "nights_analyzed": int(len(table)),
        "correlations": corr,
        "recommendations": recommendations(table, corr),
        "pattern_notes": pattern_notes(table, corr),
        "rating_check": rating_check(table),
        "disclaimer": DISCLAIMER,
    }
