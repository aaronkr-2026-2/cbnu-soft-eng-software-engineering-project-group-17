"""Storage caps checked before nights are written (see ADR 004).

Two limits: nights per visitor, and nights in the whole database. The second one is what
keeps the free 512 MB Atlas cluster from filling up even if someone creates new sandboxes
in a loop; the TTL index then frees the space within config.DATA_TTL_DAYS.
"""
from fastapi import HTTPException

from . import config, repository


def ensure_room(db, owner: str, new_dates: set[str]) -> None:
    """Raise 409/503 if saving nights for `new_dates` would go over a cap. Replacing an existing date is free."""
    existing = repository.night_dates(db, owner)
    added = len(new_dates - existing)
    if added == 0:
        return
    if len(existing) + added > config.MAX_NIGHTS_PER_VISITOR:
        raise HTTPException(
            status_code=409,
            detail=f"You can keep at most {config.MAX_NIGHTS_PER_VISITOR} nights. Remove the demo data or some nights first.",
        )
    if repository.total_nights(db) + added > config.MAX_TOTAL_NIGHTS:
        raise HTTPException(
            status_code=503,
            detail=f"The demo database is full right now. Data is removed automatically after {config.DATA_TTL_DAYS} days; "
            "please try again later or run the app locally.",
        )
