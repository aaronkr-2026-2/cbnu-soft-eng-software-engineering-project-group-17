"""All MongoDB access lives here, so routers never talk to the database directly.

Every query is scoped to one visitor (`owner`, an anonymous id from a cookie, see owner.py):
every document carries `owner_id`, and every filter includes it. Keeping all queries in this
one file is what makes that rule checkable - grep for `find(` and each hit is below.
"""
from datetime import datetime, timedelta, timezone

from bson import ObjectId
from bson.errors import InvalidId

from . import config

# Internal fields that are never sent to the browser.
_PRIVATE_FIELDS = ("owner_id", "expires_at")


def _clean(doc: dict | None) -> dict | None:
    """Replace Mongo's `_id` (ObjectId) with a plain string `id` for JSON and drop internal fields."""
    if doc is None:
        return None
    doc = dict(doc)
    doc["id"] = str(doc.pop("_id"))
    for field in _PRIVATE_FIELDS:
        doc.pop(field, None)
    return doc


def _expiry() -> datetime:
    """When a document written now is removed by MongoDB's TTL index (see db.ensure_indexes)."""
    return datetime.now(timezone.utc) + timedelta(days=config.DATA_TTL_DAYS)


def _oid(night_id: str) -> ObjectId | None:
    try:
        return ObjectId(night_id)
    except (InvalidId, TypeError):
        return None


# --- nights ---------------------------------------------------------------------

def save_night(db, owner: str, night: dict) -> dict:
    """Insert the night, or replace this visitor's night with the same night_date."""
    doc = {**night, "owner_id": owner, "expires_at": _expiry()}
    key = {"owner_id": owner, "night_date": night["night_date"]}
    db.nights.replace_one(key, doc, upsert=True)
    return _clean(db.nights.find_one(key, {"epochs": 0}))


def save_demo(db, owner: str, nights: list[dict], contexts: list[dict]) -> None:
    """Save generated nights and their context with four database calls in total.

    Before, each night cost four round trips (replace + read back, for the night and for its
    context): 112 for 28 demo nights. Now: remove this visitor's records for those dates, then
    insert all new ones at once. As before, a demo night replaces a night with the same date.
    """
    expires = _expiry()
    dates = [n["night_date"] for n in nights]
    db.nights.delete_many({"owner_id": owner, "night_date": {"$in": dates}})
    db.nights.insert_many([{**n, "owner_id": owner, "expires_at": expires} for n in nights])
    db.daily_context.delete_many({"owner_id": owner, "date": {"$in": [c["date"] for c in contexts]}})
    db.daily_context.insert_many([{**c, "owner_id": owner, "expires_at": expires} for c in contexts])


def get_night(db, owner: str, night_id: str) -> dict | None:
    oid = _oid(night_id)
    return _clean(db.nights.find_one({"_id": oid, "owner_id": owner})) if oid else None


def get_night_by_date(db, owner: str, night_date: str) -> dict | None:
    return _clean(db.nights.find_one({"owner_id": owner, "night_date": night_date}, {"epochs": 0}))


def list_nights(db, owner: str, limit: int = 90, with_epochs: bool = False) -> list[dict]:
    """Newest `limit` nights returned oldest-first (the order charts need)."""
    projection = None if with_epochs else {"epochs": 0}
    docs = db.nights.find({"owner_id": owner}, projection).sort("night_date", -1).limit(limit)
    return [_clean(d) for d in reversed(list(docs))]


def night_dates(db, owner: str) -> set[str]:
    return {d["night_date"] for d in db.nights.find({"owner_id": owner}, {"night_date": 1})}


def total_nights(db) -> int:
    """All visitors together: a cheap estimate from collection metadata, used for the storage cap."""
    return db.nights.estimated_document_count()


def delete_night(db, owner: str, night_id: str) -> bool:
    oid = _oid(night_id)
    return bool(oid) and db.nights.delete_one({"_id": oid, "owner_id": owner}).deleted_count == 1


def set_rating(db, owner: str, night_id: str, rested: int) -> bool:
    oid = _oid(night_id)
    return bool(oid) and db.nights.update_one({"_id": oid, "owner_id": owner}, {"$set": {"rested": rested}}).matched_count == 1


def delete_synthetic(db, owner: str) -> dict:
    nights = db.nights.delete_many({"owner_id": owner, "source": "synthetic"}).deleted_count
    contexts = db.daily_context.delete_many({"owner_id": owner, "source": "synthetic"}).deleted_count
    return {"nights_deleted": nights, "context_deleted": contexts}


# --- daily context -----------------------------------------------------------------

def upsert_context(db, owner: str, day: str, values: dict, source: str = "user") -> dict:
    key = {"owner_id": owner, "date": day}
    doc = {**key, "source": source, "expires_at": _expiry(), **values}
    db.daily_context.replace_one(key, doc, upsert=True)
    return _clean(db.daily_context.find_one(key))


def context_by_date(db, owner: str) -> dict[str, dict]:
    return {c["date"]: c for c in (_clean(d) for d in db.daily_context.find({"owner_id": owner}))}
