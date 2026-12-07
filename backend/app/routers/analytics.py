"""Endpoints for the AI engine's outputs: insights, forecast, model information."""
from fastapi import APIRouter, Depends

from .. import repository
from ..db import get_db
from ..owner import get_owner
from ..services import staging
from ..services.explain import explain_forecast, explain_model
from ..services.forecast import energy_forecast
from ..services.insights import build_insights
from ..services.report import weekly_report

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


@router.get("/report/weekly")
def report(db=Depends(get_db), owner: str = Depends(get_owner)):
    """This week compared with the week before, in plain words."""
    result = weekly_report(repository.list_nights(db, owner), repository.context_by_date(db, owner))
    return result or {"nights": 0, "summary": "No nights recorded yet."}


# Kept in the saved model (training.py checks it when loading) but not published: the exact library
# version only helps someone look up known vulnerabilities, and tells a visitor nothing.
PRIVATE_MODEL_KEYS = {"sklearn_version"}


@router.get("/model-info")
def model_info():
    """Transparency: how the sleep-stage model was trained and how it scored, in words and in numbers."""
    real, synthetic = staging.get_model_bundle("real"), staging.get_model_bundle("synthetic")
    bundle = real or synthetic  # the model that stages the user's own files
    if not bundle:
        return {"error": "Model not available; rule-based staging is used.",
                "summary_text": "Sleep stages are estimated with simple rules based on heart rate and movement."}
    public = {k: v for k, v in bundle["metrics"].items() if k not in PRIVATE_MODEL_KEYS}
    text = explain_model(public)
    if real and synthetic:
        demo = synthetic["metrics"]
        public["demo_model"] = {k: demo[k] for k in ("trained_on", "accuracy", "cohen_kappa", "warning") if k in demo}
        text += " Demo nights are simulated, so they are staged by a second model trained on the simulator."
    public["summary_text"] = text
    return public
