"""Endpoints for the daily context (steps, caffeine, ...)."""
from datetime import date

from fastapi import APIRouter, Depends, HTTPException

from .. import repository
from ..db import get_db
from ..models import DailyContext
from ..owner import get_owner
from ..ratelimit import limit

router = APIRouter(prefix="/api/context", tags=["context"])


@router.get("")
def list_context(db=Depends(get_db), owner: str = Depends(get_owner)):
    return list(repository.context_by_date(db, owner).values())


@router.put("/{day}", dependencies=[Depends(limit("write"))])
def save_context(day: str, body: DailyContext, db=Depends(get_db), owner: str = Depends(get_owner)):
    """Create or replace the context for `day` (YYYY-MM-DD) - the day BEFORE the night."""
    try:
        date.fromisoformat(day)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="Date must look like 2026-10-14.") from exc
    saved = repository.upsert_context(db, owner, day, body.model_dump(exclude_none=True))
    # Insights join the diary to nights by date, so an entry for a day without a night is not used (yet).
    saved["has_night"] = repository.get_night_by_date(db, owner, day) is not None
    return saved
