"""MongoDB connection helpers."""
from functools import lru_cache

from pymongo import ASCENDING, MongoClient

from . import config


@lru_cache(maxsize=1)
def get_client():
    """Create the MongoDB client once and reuse it (the client pools connections)."""
    if config.USE_MOCK_DB:
        import mongomock  # imported lazily: only needed for demo/tests

        return mongomock.MongoClient()
    # Fail fast (3 s) instead of hanging when MongoDB is not running.
    return MongoClient(config.MONGO_URL, serverSelectionTimeoutMS=3000)


def get_db():
    """FastAPI dependency: returns the application database."""
    return get_client()[config.DB_NAME]


# Indexes from before the visitor sandbox: unique per date for everyone. They must go, or a
# second visitor seeding the same dates would collide with the first one's nights.
LEGACY_INDEXES = {"nights": "night_date_1", "daily_context": "date_1"}


def ensure_indexes(db) -> None:
    """One night and one context record per visitor and date; data expires via a TTL index."""
    for collection, name in LEGACY_INDEXES.items():
        if name in db[collection].index_information():
            db[collection].drop_index(name)
    db.nights.create_index([("owner_id", ASCENDING), ("night_date", ASCENDING)], unique=True)
    db.nights.create_index([("owner_id", ASCENDING), ("source", ASCENDING)])  # "remove demo data"
    db.daily_context.create_index([("owner_id", ASCENDING), ("date", ASCENDING)], unique=True)
    # expireAfterSeconds=0: MongoDB deletes a document once its `expires_at` time has passed
    # (checked about once a minute). mongomock accepts the index but never expires anything.
    for collection in (db.nights, db.daily_context):
        collection.create_index([("expires_at", ASCENDING)], expireAfterSeconds=0)


def remove_unowned(db) -> int:
    """Delete documents written before the sandbox existed: no visitor can ever see them again."""
    removed = db.nights.delete_many({"owner_id": {"$exists": False}}).deleted_count
    removed += db.daily_context.delete_many({"owner_id": {"$exists": False}}).deleted_count
    return removed
