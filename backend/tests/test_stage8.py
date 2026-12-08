"""Morning rating (F11), diary helpers (F12) and the weekly report (F13)."""
from app.services.insights import build_insights, rating_check, build_table
from app.services.report import weekly_report

from .test_alarm_insights_forecast import fake_night


# ----- F11 morning rating ------------------------------------------------------------------

def test_rating_is_saved_and_returned(client):
    client.post("/api/demo/seed", json={"nights": 3, "seed": 1})
    night_id = client.get("/api/nights").json()[-1]["id"]
    assert client.put(f"/api/nights/{night_id}/rating", json={"rested": 4}).json() == {"id": night_id, "rested": 4}
    assert client.get(f"/api/nights/{night_id}").json()["rested"] == 4


def test_rating_is_validated_and_private(client, other_client):
    client.post("/api/demo/seed", json={"nights": 3, "seed": 1})
    night_id = client.get("/api/nights").json()[-1]["id"]
    assert client.put(f"/api/nights/{night_id}/rating", json={"rested": 6}).status_code == 422
    assert other_client.put(f"/api/nights/{night_id}/rating", json={"rested": 3}).status_code == 404


def test_rating_check_needs_seven_rated_nights():
    nights = [{**fake_night(d), "rested": 3} for d in range(1, 6)]
    assert rating_check(build_table(nights, {}))["text"].startswith("Rate at least 7 mornings")


def test_rating_that_follows_the_score_is_called_a_match():
    nights = [{**fake_night(d, score=50 + 5 * d), "rested": 1 + (d - 1) // 2} for d in range(1, 10)]
    result = build_insights(nights, {})["rating_check"]
    assert result["r"] > 0.9 and result["text"].startswith("The sleep score matches how you feel")


def test_rating_that_ignores_the_score_is_reported_honestly():
    ratings = [3, 4, 2, 5, 3, 1, 4, 2, 3]
    nights = [{**fake_night(d, score=60 + d), "rested": r} for d, r in zip(range(1, 10), ratings)]
    result = rating_check(build_table(nights, {}))
    assert abs(result["r"]) < 0.3 and "do not move together much" in result["text"]


# ----- F12 diary ----------------------------------------------------------------------------

def test_saving_context_says_whether_a_night_exists(client):
    client.post("/api/demo/seed", json={"nights": 3, "seed": 1})
    night_date = client.get("/api/nights").json()[-1]["night_date"]
    assert client.put(f"/api/context/{night_date}", json={"steps": 5000}).json()["has_night"] is True
    assert client.put("/api/context/2020-01-01", json={"steps": 5000}).json()["has_night"] is False


# ----- F13 weekly report ----------------------------------------------------------------------

def week(start_day: int, **kw):
    return [fake_night(d, **kw) for d in range(start_day, start_day + 7)]


def test_report_compares_with_the_week_before():
    nights = week(1, score=60, tst=400) + week(8, score=70, tst=440)
    report = weekly_report(nights, {})
    assert (report["from"], report["to"], report["nights"], report["previous_nights"]) == ("2026-03-08", "2026-03-14", 7, 7)
    items = {i["label"]: i for i in report["items"]}
    assert items["Sleep score"]["change"] == "up 10 points (better)"
    assert items["Time asleep"]["value"] == "7 h 20 min" and items["Time asleep"]["change"].startswith("up 0 h 40 min")


def test_small_changes_are_about_the_same_and_lower_latency_is_better():
    nights = week(1, score=70, latency=30) + week(8, score=71, latency=10)
    items = {i["label"]: i for i in weekly_report(nights, {})["items"]}
    assert items["Sleep score"]["change"] == "about the same"
    assert items["Time to fall asleep"]["change"] == "down 20 min (better)"


def test_report_without_a_previous_week_has_no_comparison():
    report = weekly_report(week(1), {"2026-03-02": {"steps": 4000}, "2026-03-03": {"steps": 6000}})
    assert "change" not in report["items"][0] and "not enough nights" in report["summary"]
    assert report["diary"] == [{"label": "Steps", "value": "5,000", "days": 2}]


def test_report_api(client):
    assert client.get("/api/report/weekly").json()["nights"] == 0
    client.post("/api/demo/seed", json={"nights": 14, "seed": 3})
    body = client.get("/api/report/weekly").json()
    assert body["nights"] == 7 and body["previous_nights"] == 7 and body["summary"].startswith("In the 7 days up to")
