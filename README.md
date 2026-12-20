# Sheepcounter

A sleep-analysis prototype: import a night of wearable data (or generate a realistic one),
get your sleep stages, the metrics behind them, explainable insights, a next-day energy
forecast and a smart-alarm simulation.

> **Not a medical device.** Sheepcounter produces general wellness information. It cannot
> diagnose, treat or rule out any condition, including sleep apnoea. Talk to a doctor about
> health concerns.

Course: Advanced Software Engineering (8866357-02), Chungbuk National University.
Semester project, repository group-17.

**[Live Demo](https://cbnu-soft-eng-software-engineering-puhw.onrender.com/)**

---

## Product vision

**FOR** people who already own a sleep-tracking wearable
**WHO** get a single "sleep score" every morning and no idea what to do with it,
**THE** Sheepcounter platform **IS A** personal sleep-analysis web application
**THAT** turns a night of raw biometric data into sleep stages, explainable patterns
("your score is lower on days with alcohol"), a next-day energy forecast and a smart alarm.
**UNLIKE** the closed apps shipped with wearables, which show a number and keep the reasoning,
**OUR PRODUCT** shows the evidence behind every statement: which rule fired, which numbers
triggered it, how the model was trained and how reliable it is.

---

## Status: MVP (week 3)

What works end to end today:

| Area | Status |
|---|---|
| CSV import of one night (validation, gap filling, resampling to 1-minute epochs) | done |
| Synthetic night generator (demo data without a wearable) | done |
| Sleep staging: wake / light / deep / REM (rule-based + RandomForest) | done |
| Night metrics: TST, latency, WASO, efficiency, stage shares, HR, HRV, SpO2, ODI | done |
| Sleep score 0–100 with a visible breakdown | done |
| Daily context (steps, caffeine, alcohol, stress, late workout) | done |
| Insights: correlations + rule-based recommendations with evidence | done |
| Next-day energy forecast (transparent formula) | done |
| Smart alarm (replay of a recorded night) | done |
| Web interface (charts, forms, dark mode) | done |
| Tests (156) | done |
| **Feedback round 1** (Dec 2026): plain-language explanations, guideline advice from the diary, per-visitor sandbox, rate limits, model trained on real nights, morning rating, weekly report, Samsung Health conversion — see [docs/feedback/](docs/feedback/) | done |
| Accounts (login), live wearable sync, audio monitoring, blood pressure | **not built** — see [ROADMAP.md](ROADMAP.md) |

---

## How to run it

### Option A — Docker (recommended, includes MongoDB)

```bash
docker compose up --build
# open http://localhost:8000
```

### Option B — locally with MongoDB

```bash
cd backend
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements.txt
export MONGO_URL=mongodb://localhost:27017            # Windows: set MONGO_URL=...
uvicorn app.main:app --reload
# open http://127.0.0.1:8000
```

### Option C — no database at all (quick demo)

```bash
cd backend
pip install -r requirements-dev.txt
USE_MOCK_DB=1 uvicorn app.main:app
```

`USE_MOCK_DB=1` runs the app against an in-memory fake MongoDB (`mongomock`). Everything
works; the data disappears when the process stops.

On first start the app trains the sleep-stage model on synthetic nights (a few seconds) and
saves it to `backend/app/model_store/`. The Docker image does this at build time.

### First steps in the interface

1. **Load demo data** — generates 28 synthetic nights with their daily context.
2. Read **Night detail**: a one-sentence summary, Good / Could be better / Needs attention on
   each metric, and a glossary. **Detailed view** (top right) adds the vitals chart, the score
   breakdown and the statistics.
3. Rate the morning (**How rested did you feel?**) and press **Simulate** under *Smart alarm*.
4. Look at **Insights** and **Recommendations** — advice from general guidelines appears after
   3 diary days, personal patterns after 7–14 nights.
5. **Report** compares the last 7 days with the 7 before; it can be printed or saved as PDF.
6. **Import CSV** with your own night, or with **Sample CSV** (top bar).
7. **Remove demo data** deletes only your synthetic records; imported nights stay.

Each browser gets its own private sandbox (a cookie with a random id), and everything is
deleted 7 days after it was saved — see [ADR 004](docs/architecture/adr/004-visitor-sandbox.md).

---

## CSV format

One row per measurement, 10 seconds to 1 minute apart. Everything is resampled to
1-minute epochs. See `sample_data/sample_night.csv` (generate it with
`python scripts/make_sample_data.py`).

| Column | Required | Unit | Accepted range |
|---|---|---|---|
| `timestamp` | **yes** | ISO 8601 (`2026-03-02T23:14:00`) | a UTC offset is accepted and dropped — the app works in local wall-clock time |
| `heart_rate` | **yes** | bpm | 25–220 |
| `hrv_rmssd` | no | ms | 0–500 |
| `spo2` | no | % | 50–100 |
| `movement` | no | activity index (see below) | 0–100 |
| `resp_rate` | no | breaths per minute | 2–60 |

Ranges are in `VALID_RANGES` in `backend/app/services/parser.py`.

Rules the parser enforces:

- 60 to 2000 epochs (≈1 to 33 hours), file at most 10 MB;
- gaps up to 3 minutes are interpolated, a longer gap is rejected with the file line number;
- values outside the ranges above are dropped and interpolated, and reported as warnings;
- unknown columns are ignored with a warning;
- the file must contain one night; a second import with the same night date replaces the first.

The optional columns change what the app can do: with `movement` the model trained on real
recordings stages the night (it needs heart rate and movement); without `movement` the
rule-based method is used; without `spo2` the oxygen metrics are empty.

**Movement index.** The model learned movement as computed from a wrist accelerometer: per
minute, the standard deviation of the acceleration magnitude (in g), minus 0.002, times 500,
clipped to 0–100 (`backend/app/services/walch.py`). Still sleep is about 0; ordinary awake
movement 5–25. A device's own "activity" number on another scale will be misread.

**From a Galaxy Watch:** [docs/data/samsung-health.md](docs/data/samsung-health.md) converts
one night of a Samsung Health export into this format.

---

## API

Interactive documentation while the app runs locally: <http://localhost:8000/docs>. It is
switched off in production (`ENV=production`). Every request is scoped to the visitor's cookie.

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/health` | liveness check |
| POST | `/api/nights/import` | upload one CSV night (multipart `file`) |
| GET | `/api/nights?limit=90` | night summaries, oldest first, without per-minute data |
| GET | `/api/nights/{id}` | one night including every epoch |
| DELETE | `/api/nights/{id}` | delete a night |
| POST | `/api/nights/{id}/smart-alarm` | replay the alarm (optional `window_start`, `window_end`; at most 90 min) |
| PUT | `/api/nights/{id}/rating` | how rested the user felt the next morning (`rested`: 1–5) |
| GET | `/api/context` | all daily-context records |
| PUT | `/api/context/{YYYY-MM-DD}` | save the context for one day |
| GET | `/api/insights` | correlations + recommendations |
| GET | `/api/forecast` | next-day energy forecast |
| GET | `/api/report/weekly` | the last 7 days compared with the 7 before, in plain words |
| GET | `/api/model-info` | how the staging model was trained and how it scored |
| POST | `/api/demo/seed` | generate synthetic nights (`nights`, `seed`) |
| DELETE | `/api/demo` | delete synthetic data only |

---

## Tests

```bash
cd backend
pip install -r requirements-dev.txt
pytest
```

156 tests, no MongoDB and no network needed (they run against `mongomock`). They cover the
CSV parser, the generator, staging, every night metric computed by hand, the smart alarm, the
insight and guideline rules, the explanations, the forecast, the weekly report, the visitor
sandbox and rate limits, the dataset conversion and training, the Samsung Health converter
and the HTTP API. The reviewer's eight points from feedback round 1 are tests too.

---

## How honest is the output?

This matters more than the feature list, so it is stated here rather than hidden in the code.

- **The staging model is right in about 59% of minutes.** It is a RandomForest trained on 29
  real Apple Watch nights scored in a sleep lab (Walch et al. 2019) and tested on people it had
  not seen: accuracy 59%, Cohen's κ 0.39. Always answering "light sleep" gets 55% (κ 0), the
  app's rules κ 0.17, and the earlier model trained on the simulator only κ 0.08 on the same
  real minutes — its old 0.90 measured the simulator. Details: [docs/data/walch.md](docs/data/walch.md).
- **Demo nights are still staged by the simulator-trained model**, because the simulator's
  movement signal does not look like a real watch's. They show the pipeline, not real accuracy.
- **The demo data has relationships planted in it** (caffeine, alcohol, stress and a late
  workout all worsen simulated sleep). Correlations found in demo data are therefore
  guaranteed to exist — they demonstrate the feature, they are not a finding.
- **The energy forecast is a fixed weighted formula**, not a trained model, and nothing has
  been calibrated against how anyone actually felt the next day.
- **The sleep score is this project's own definition** (weights in
  `backend/app/services/metrics.py`), not a clinical standard.
- **SpO2 and the desaturation index are not a sleep-apnoea test.** A wearable's optical
  sensor is not an oximeter used for diagnosis.
- **There are no accounts.** Each browser gets an anonymous sandbox (a cookie), so visitors
  cannot see each other's data, but whoever has the cookie has the data, and clearing cookies
  starts an empty sandbox. Data is deleted after 7 days. Do not put real health data on the
  public demo. See [ADR 004](docs/architecture/adr/004-visitor-sandbox.md).
- **The guideline advice is general.** Thresholds (14 alcohol units a week, caffeine after
  14:00, fewer than 5000 steps) are public-health rules of thumb, named in
  `backend/app/services/insights.py`, not personal medical advice.

---

## Repository layout

```
backend/
  app/
    main.py            FastAPI application, routers, static files
    config.py          all settings, read from environment variables
    db.py              MongoDB connection (or the in-memory fake)
    models.py          request validation (Pydantic)
    repository.py      every database query lives here
    routers/           HTTP endpoints: nights, context, analytics, demo
    services/          the actual logic (see docs/CODE_WALKTHROUGH.md)
    model_files/       the committed model trained on real nights, and its metrics
  tests/               156 tests
frontend/              plain HTML/CSS/JS, Chart.js vendored locally
docs/                  product, architecture, ADRs, code walkthrough, data, feedback
sample_data/           an example CSV
scripts/               helper scripts
```

A module-by-module explanation is in [docs/CODE_WALKTHROUGH.md](docs/CODE_WALKTHROUGH.md).
Architecture diagrams and the critique of the current design are in
[docs/architecture/](docs/architecture/).

---

## Third-party code

| What | Version | Licence | Why |
|---|---|---|---|
| FastAPI, Uvicorn, Pydantic | see `backend/requirements.txt` | MIT / BSD | HTTP API |
| pandas, NumPy, SciPy | see `backend/requirements.txt` | BSD | time series, statistics |
| scikit-learn, joblib | see `backend/requirements.txt` | BSD | sleep-stage model |
| PyMongo | see `backend/requirements.txt` | Apache-2.0 | MongoDB driver |
| mongomock | dev only | BSD | tests without a database |
| Chart.js 4 | `frontend/vendor/chart.umd.min.js` | MIT (`frontend/vendor/LICENSE-chartjs.md`) | charts, vendored so the page works offline |
| Walch et al. (2019) Apple Watch + polysomnography dataset | PhysioNet 1.0.0, [doi:10.13026/hmhs-py35](https://doi.org/10.13026/hmhs-py35) | ODC-By 1.0 | training data for the staging model (not in the repository; attribution in [docs/data/walch.md](docs/data/walch.md)) |

---

## AI assistance

This project is built with AI assistance, as the course allows and requires to be disclosed.
Every session is logged in [AI_LOG.md](AI_LOG.md), and the conventions given to AI tools are
in [AGENTS.md](AGENTS.md).
## Support

For questions, feedback, or issues, please contact the project team or open a GitHub issue.