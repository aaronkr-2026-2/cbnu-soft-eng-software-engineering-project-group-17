"""Visitor sandbox, storage caps and rate limits (feedback round 1, issue F8)."""
import os
import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path

from app import config, ratelimit, repository
from app.db import ensure_indexes, remove_unowned
from app.owner import COOKIE

from .conftest import csv_bytes


def seed(client, nights=3, seed=1):
    return client.post("/api/demo/seed", json={"nights": nights, "seed": seed})


def upload(client, data: bytes):
    return client.post("/api/nights/import", files={"file": ("night.csv", data, "text/csv")})


# ----- isolation between visitors ----------------------------------------------------------

def test_first_response_sets_an_httponly_cookie(client):
    response = client.get("/api/health")
    assert COOKIE in response.cookies
    assert "httponly" in response.headers["set-cookie"].lower()


def test_visitors_do_not_see_each_others_nights(client, other_client):
    seed(client, 3)
    assert len(client.get("/api/nights").json()) == 3
    assert other_client.get("/api/nights").json() == []
    assert other_client.get("/api/insights").json()["nights_analyzed"] == 0


def test_clearing_demo_data_only_affects_your_own(client, other_client):
    seed(client, 3)
    seed(other_client, 4, seed=2)
    assert client.delete("/api/demo").json()["nights_deleted"] == 3
    assert len(other_client.get("/api/nights").json()) == 4


def test_night_of_another_visitor_gives_404(client, other_client, sample_nights):
    night_id = upload(client, csv_bytes(sample_nights[0]["data"])).json()["id"]
    assert other_client.get(f"/api/nights/{night_id}").status_code == 404
    assert other_client.post(f"/api/nights/{night_id}/smart-alarm").status_code == 404
    assert other_client.delete(f"/api/nights/{night_id}").status_code == 404
    assert client.get(f"/api/nights/{night_id}").status_code == 200  # still there for its owner


def test_same_dates_for_two_visitors_do_not_collide(client, other_client):
    assert seed(client, 3).status_code == 200
    assert seed(other_client, 3).status_code == 200  # same dates, same seed: separate copies


def test_context_is_private(client, other_client):
    client.put("/api/context/2026-03-01", json={"steps": 1234})
    assert other_client.get("/api/context").json() == []


def test_a_forged_cookie_is_replaced(client):
    client.cookies.set(COOKIE, "hello")
    response = client.get("/api/health")
    assert response.cookies.get(COOKIE) not in (None, "hello")


def test_internal_fields_are_not_sent_to_the_browser(client):
    seed(client, 3)
    night = client.get("/api/nights").json()[0]
    assert "owner_id" not in night and "expires_at" not in night
    assert "owner_id" not in client.get(f"/api/nights/{night['id']}").json()


def test_seed_dates_are_the_dates_the_cap_checks(client, db):
    """capacity.ensure_room is called with last_night - i days; the generator must produce exactly those."""
    seed(client, 5)
    owner = client.cookies.get(COOKIE)
    last = date.today() - timedelta(days=1)
    assert repository.night_dates(db, owner) == {(last - timedelta(days=i)).isoformat() for i in range(5)}


# ----- storage caps ----------------------------------------------------------------------------

def test_per_visitor_cap(client, monkeypatch):
    monkeypatch.setattr(config, "MAX_NIGHTS_PER_VISITOR", 5)
    assert seed(client, 4).status_code == 200
    assert seed(client, 4).status_code == 200  # the same dates again: replacing is free
    response = seed(client, 6)
    assert response.status_code == 409 and "at most 5 nights" in response.json()["detail"]


def test_total_cap(client, other_client, monkeypatch):
    monkeypatch.setattr(config, "MAX_TOTAL_NIGHTS", 5)
    assert seed(client, 4).status_code == 200
    response = seed(other_client, 3)
    assert response.status_code == 503 and "full" in response.json()["detail"]


# ----- rate limits -----------------------------------------------------------------------------

def test_rate_limit_per_client(client, monkeypatch):
    monkeypatch.setitem(config.RATE_LIMITS, "write", (3, 100))
    codes = [client.put("/api/context/2026-03-01", json={"steps": i}).status_code for i in range(4)]
    assert codes == [200, 200, 200, 429]


def test_rate_limit_counts_every_client_in_total(monkeypatch):
    ratelimit.reset()
    monkeypatch.setitem(config.RATE_LIMITS, "write", (10, 3))  # 10 per client, 3 for everyone together
    assert [ratelimit.hit("write", f"10.0.0.{i}") for i in range(4)] == [True, True, True, False]
    ratelimit.reset()


# ----- database migration and production settings ------------------------------------------------

def test_legacy_indexes_and_unowned_documents_are_removed(db):
    db.nights.drop_indexes()
    db.nights.create_index("night_date", unique=True)  # the pre-sandbox index, named night_date_1
    db.nights.insert_one({"night_date": "2026-01-01", "source": "synthetic"})
    db.daily_context.insert_one({"date": "2026-01-01", "steps": 10})
    ensure_indexes(db)
    assert "night_date_1" not in db.nights.index_information()
    assert remove_unowned(db) == 2
    assert db.nights.count_documents({}) == 0


def test_docs_are_switched_off_in_production():
    backend = Path(__file__).resolve().parents[1]
    env = {**os.environ, "ENV": "production", "USE_MOCK_DB": "1"}
    code = "from app.main import app; print(app.docs_url, app.openapi_url)"
    out = subprocess.run([sys.executable, "-c", code], cwd=backend, env=env, capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "None None"
