"""Endpoints for the AI engine's outputs: insights, forecast, model information."""
from fastapi import APIRouter, Depends

from .. import repository
from ..db import get_db
from ..owner import get_owner
from ..services import staging
from ..services.explain import explain_forecast, explain_model
from ..services.forecast import energy_forecast
from ..services.insights import build_insights

router = APIRouter(prefix="/api", tags=["analytics"])


@router.get("/insights")
def insights(db=Depends(get_db), owner: str = Depends(get_owner)):
    nights = repository.list_nights(db, owner)
    return build_insights(nights, repository.context_by_date(db, owner))


@router.get("/forecast")
def forecast(db=Depends(get_db), owner: str = Depends(get_owner)):
    result = energy_forecast(repository.list_nights(db, owner))
    if result is None:
        return {"energy_score": None, "note": "No nights recorded yet."}
    result["summary_text"] = explain_forecast(result)
    return result


# Kept in the saved model (training.py checks it when loading) but not published: the exact library
# version only helps someone look up known vulnerabilities, and tells a visitor nothing.
PRIVATE_MODEL_KEYS = {"sklearn_version"}


@router.get("/model-info")
def model_info():
    """Transparency: how the sleep-stage model was trained and how it scored, in words and in numbers."""
    bundle = staging.get_model_bundle()
    if not bundle:
        return {"error": "Model not available; rule-based staging is used.",
                "summary_text": "Sleep stages are estimated with simple rules based on heart rate and movement."}
    public = {k: v for k, v in bundle["metrics"].items() if k not in PRIVATE_MODEL_KEYS}
    public["summary_text"] = explain_model(public)
    return public
