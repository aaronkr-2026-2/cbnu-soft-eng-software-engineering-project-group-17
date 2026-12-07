"""FastAPI application: JSON API under /api and the static web interface at /."""
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pymongo.errors import ConnectionFailure

from . import config
from .db import ensure_indexes, get_client, remove_unowned
from .owner import owner_cookie_middleware
from .routers import analytics, context, demo, nights
from .services import staging

log = logging.getLogger("sheepcounter")


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup work: create indexes and make sure the sleep-stage model exists."""
    try:
        database = get_client()[config.DB_NAME]
        ensure_indexes(database)
        removed = remove_unowned(database)
        if removed:
            log.info("Removed %d documents from before the visitor sandbox.", removed)
    except ConnectionFailure:
        log.warning("MongoDB is not reachable at startup; API calls will return 503 until it is.")
    staging.get_model_bundle()  # trains once (a few seconds) if no saved model is found
    yield


app = FastAPI(
    title="Sheepcounter",
    description="Sleep analysis prototype: import or generate nights, detect sleep stages, get insights and a smart alarm. "
    "Not a medical device.",
    version="0.2.0",
    lifespan=lifespan,
    # The interactive docs offer "Try it out" on every endpoint: useful locally, not on the public site.
    docs_url=None if config.IS_PRODUCTION else "/docs",
    redoc_url=None,
    openapi_url=None if config.IS_PRODUCTION else "/openapi.json",
)
app.middleware("http")(owner_cookie_middleware)


@app.exception_handler(ConnectionFailure)
async def database_unavailable(request: Request, exc: ConnectionFailure):
    return JSONResponse(status_code=503, content={"detail": "Database is not available. Is MongoDB running?"})


@app.get("/api/health", tags=["meta"])
def health():
    return {"status": "ok"}


app.include_router(nights.router)
app.include_router(context.router)
app.include_router(analytics.router)
app.include_router(demo.router)

# Must come last: it serves everything that is not an /api route.
app.mount("/", StaticFiles(directory=config.FRONTEND_DIR, html=True), name="frontend")
