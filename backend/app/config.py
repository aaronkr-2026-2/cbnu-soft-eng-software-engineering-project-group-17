"""Application settings, read once from environment variables.

Keeping every setting in one place makes it easy to see what can be
configured (see also `.env.example` in the repository root).
"""
import os
from pathlib import Path

# --- Database -------------------------------------------------------------
MONGO_URL = os.environ.get("MONGO_URL", "mongodb://localhost:27017")
DB_NAME = os.environ.get("DB_NAME", "sheepcounter")
# USE_MOCK_DB=1 runs the app against an in-memory fake MongoDB (mongomock).
# Handy for a quick demo or for tests; data is lost when the process stops.
USE_MOCK_DB = os.environ.get("USE_MOCK_DB", "0") == "1"

# --- Environment --------------------------------------------------------------
# ENV=production (set on Render) switches off the interactive API docs (/docs, /openapi.json).
ENV = os.environ.get("ENV", "development")
IS_PRODUCTION = ENV == "production"

# --- Visitor sandbox (see owner.py and docs/architecture/adr/004-visitor-sandbox.md) ---
# The anonymous id cookie is sent only over HTTPS when COOKIE_SECURE=1 (set on Render).
# It must stay off locally and in tests, which use plain http.
COOKIE_SECURE = os.environ.get("COOKIE_SECURE", "0") == "1"
DATA_TTL_DAYS = int(os.environ.get("DATA_TTL_DAYS", "7"))           # MongoDB deletes data this long after it was saved
MAX_NIGHTS_PER_VISITOR = int(os.environ.get("MAX_NIGHTS_PER_VISITOR", "120"))
# All visitors together. A night is about 55 KB in MongoDB, so 5000 nights are about 275 MB:
# roughly half of the 512 MB Atlas free tier, leaving room for indexes.
MAX_TOTAL_NIGHTS = int(os.environ.get("MAX_TOTAL_NIGHTS", "5000"))

# --- Rate limits: requests per minute per client address, and in total ------------
RATE_LIMITS = {          # name: (per client, all clients together)
    "seed": (5, 30),     # generating 28 nights is the most expensive call
    "import": (10, 60),
    "delete": (20, 200),
    "write": (60, 600),  # diary, rating
}

# --- Upload limits --------------------------------------------------------
MAX_UPLOAD_BYTES = int(os.environ.get("MAX_UPLOAD_MB", "10")) * 1024 * 1024
MIN_EPOCHS = 60      # at least one hour of data (1 epoch = 1 minute)
MAX_EPOCHS = 2000    # about 33 hours; protects against huge files

# --- Sleep-stage model ----------------------------------------------------
MODEL_DIR = Path(os.environ.get("MODEL_DIR", Path(__file__).resolve().parent / "model_store"))
TRAIN_NIGHTS = int(os.environ.get("TRAIN_NIGHTS", "60"))  # synthetic nights used for training
# The model trained on real recordings (scripts/train_real_model.py), committed to the repository.
# When the file exists the app uses it; set REAL_MODEL_FILE to an empty value to use the
# synthetic model instead (the tests do this, so they do not depend on the committed file).
_REAL_MODEL = os.environ.get("REAL_MODEL_FILE", str(Path(__file__).resolve().parent / "model_files" / "stage_model_real.joblib"))
REAL_MODEL_PATH = Path(_REAL_MODEL) if _REAL_MODEL else None

# --- Frontend -------------------------------------------------------------
# The backend serves the static web interface from ../../frontend.
FRONTEND_DIR = Path(__file__).resolve().parents[2] / "frontend"
