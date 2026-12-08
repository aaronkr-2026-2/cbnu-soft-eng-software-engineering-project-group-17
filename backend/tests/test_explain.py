"""Plain-language explanations (feedback round 1, point 5)."""
from app.services.explain import explain_forecast, explain_model, explain_night, headline, light_for
from app.services.metrics import sleep_score


def summary(**changes) -> dict:
    """A summary like metrics.summarize_night produces, by default a good night."""
    s = {
        "total_sleep_min": 450, "efficiency": 0.94, "deep_pct": 18.0, "rem_pct": 22.0,
        "sleep_latency_min": 8, "waso_min": 6, "awakenings": 1,
        "odi": None, "spo2_min": None, "spo2_attention": False,
    }
    s.update(changes)
    s["score"], s["score_breakdown"] = sleep_score(s)
    return s


def by_metric(result: dict) -> dict:
    return {item["metric"]: item for item in result["items"]}


def test_light_thresholds():
    assert [light_for(p) for p in (100, 80, 79, 40, 39, 0)] == ["green", "green", "yellow", "yellow", "red", "red"]


def test_good_night_is_all_green_and_says_so():
    result = explain_night(summary())
    assert {item["light"] for item in result["items"]} == {"green"}
    assert result["headline"].startswith("You slept 7 h 30 min, within the recommended 7-9 hours.")


def test_short_night_is_not_green_and_quotes_the_guideline():
    item = by_metric(explain_night(summary(total_sleep_min=330)))["duration"]
    assert item["light"] != "green"
    assert "5 h 30 min" in item["text"] and "7-9 hours" in item["text"]
    assert item["word"] in {"Could be better", "Needs attention"}


def test_headline_names_the_best_and_the_worst_metric():
    # Fell asleep in 2 min (perfect), but 45 min awake in the night (waso band reaches 0 at 50).
    text = headline(s := summary(total_sleep_min=380, sleep_latency_min=2, waso_min=45), s["score_breakdown"])
    assert text.startswith("You slept 6 h 20 min, a bit less than recommended.")
    assert "but you were awake for a while during the night" in text


def test_headline_for_very_short_sleep():
    s = summary(total_sleep_min=300)
    assert "much less than the 7-9 hours" in headline(s, s["score_breakdown"])


def test_too_much_rem_is_called_high_not_low():
    s = summary(rem_pct=36.0)
    assert "higher than usual" in headline(s, s["score_breakdown"])


def test_headline_keeps_rem_in_capitals():
    s = summary(rem_pct=24.0, sleep_latency_min=0, efficiency=0.80, deep_pct=17.0, waso_min=0)
    s["score_breakdown"] = {"duration": 100, "efficiency": 30, "deep": 90, "rem": 100, "latency": 95, "waso": 99}
    assert headline(s, s["score_breakdown"]).split(". ")[1].startswith("You got a healthy amount of dream (REM) sleep")


def test_night_without_spo2_has_no_oxygen_item():
    assert "oxygen" not in by_metric(explain_night(summary()))


def test_oxygen_dips_are_described_without_a_diagnosis():
    item = by_metric(explain_night(summary(odi=9.0, spo2_min=86.0, spo2_attention=True)))["oxygen"]
    assert item["light"] == "yellow"
    assert "doctor" in item["text"] and "apnoea" not in item["text"].lower() and "apnea" not in item["text"].lower()


def test_no_sleep_detected():
    assert explain_night(summary(total_sleep_min=0, efficiency=0.0)) == {"headline": "No sleep was detected in this recording.", "items": []}


def test_forecast_reason_is_the_weakest_component():
    result = {"label": "moderate", "components": [
        {"name": "Last night's sleep score", "value": 80},
        {"name": "Sleep debt (7 nights)", "value": 35},
        {"name": "Bedtime regularity", "value": 90},
    ]}
    assert explain_forecast(result).startswith("Expected energy tomorrow: moderate, mostly because of the sleep you missed")


def test_model_text_says_what_it_was_trained_on():
    metrics = {"trained_on": "synthetic", "test_nights": 12, "accuracy": 0.9,
               "recall_by_stage": {"wake": 0.95, "light": 0.9, "deep": 0.97, "rem": 0.7}, "features": ["hr_rel", "hrv_rel"]}
    text = explain_model(metrics)
    assert "simulated" in text and "90%" in text and "deep sleep best and REM sleep worst" in text
    assert "heart-rate variability" in text


def test_night_api_includes_the_explanation(client):
    client.post("/api/demo/seed", json={"nights": 3, "seed": 2})
    night_id = client.get("/api/nights").json()[-1]["id"]
    explanation = client.get(f"/api/nights/{night_id}").json()["explanation"]
    assert explanation["headline"].startswith("You slept")
    assert {"duration", "efficiency", "deep", "rem", "latency", "waso"} <= {i["metric"] for i in explanation["items"]}


def test_forecast_and_correlations_carry_sentences(client):
    client.post("/api/demo/seed", json={"nights": 28, "seed": 42})
    assert client.get("/api/forecast").json()["summary_text"].startswith("Expected energy tomorrow:")
    corr = client.get("/api/insights").json()["correlations"]
    assert corr and all(c["sentence"].startswith("On days with") for c in corr)
