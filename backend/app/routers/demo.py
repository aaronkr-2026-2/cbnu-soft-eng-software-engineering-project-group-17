"""Endpoints that create or remove synthetic demo data."""
from datetime import date, timedelta

from fastapi import APIRouter, Depends

from .. import repository
from ..capacity import ensure_room
from ..db import get_db
from ..models import DemoRequest
from ..owner import get_owner
from ..ratelimit import limit
from ..services.pipeline import build_night_document
from ..services.synthetic import generate_nights

router = APIRouter(prefix="/api/demo", tags=["demo"])


@router.post("/seed", dependencies=[Depends(limit("seed"))])
def seed_demo(body: DemoRequest | None = None, db=Depends(get_db), owner: str = Depends(get_owner)):
    """Generate synthetic nights (and their daily context) ending last night."""
    body = body or DemoRequest()
    last_night = date.today() - timedelta(days=1)
    ensure_room(db, owner, {(last_night - timedelta(days=i)).isoformat() for i in range(body.nights)})
    nights, contexts = [], []
    for night in generate_nights(body.nights, body.seed, last_night):
        document = build_night_document(night["data"], source="synthetic")
        nights.append(document)
        contexts.append({"date": document["night_date"], "source": "synthetic", **night["factors"].as_context()})
    repository.save_demo(db, owner, nights, contexts)
    created = [n["night_date"] for n in nights]
    return {"nights_created": len(created), "first": created[0], "last": created[-1], "synthetic": True}


@router.delete("", dependencies=[Depends(limit("delete"))])
def clear_demo(db=Depends(get_db), owner: str = Depends(get_owner)):
    """Remove only this visitor's synthetic data; imported nights and their own context stay."""
    return repository.delete_synthetic(db, owner)
