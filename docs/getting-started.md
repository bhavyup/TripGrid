# Getting started

TripGrid is an out-of-core analytical engine over the New York City yellow taxi archive, wrapped in a FastAPI + React product. This guide gets you from a fresh clone to a running console and your first query.

## Prerequisites

- **Python 3.14** (the engine is developed and tested on 3.14; `numba` is an optional dependency that falls back to NumPy when it is absent)
- **Node 22** (the web console)
- **Git**
- About **18 GB free disk** if you want the full archive (the 16 GB dataset plus working room). The test suite needs no data at all.

## Setup

```bash
git clone https://github.com/bhavyup/TripGrid.git
cd TripGrid

# Python engine + API
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# Web console
cd web && npm ci && cd ..
```

## Run the dev server

```bash
bash tests/run_dev.sh
```

This starts the API on `:8000` and the Vite dev server on `:5173`. Open http://localhost:5173. The console runs the 11 presets live, and Evidence shows the three-engine comparison for every run.

To stop everything: `bash tests/stop_server.sh`.

> **Note:** `run_dev.sh` only starts the API if `:8000` is free. If you changed `api/app.py`, kill the old API process first, then re-run the script, or your edits will not be live.

## The data

The 16 GB archive is **not** in this repo (it is gitignored). It holds 1,860,520,505 trips across 213 months (2009-01 to 2026-09) in 1,680 Parquet partitions. To build it, follow [Ingest](ingest.md). The short version:

1. Download TLC monthly files and partition them with `ingest.pipeline`.
2. Backfill the GPS era (2009-2010) with `ingest.gps_pipeline`.
3. Rebuild the partition index with `python -m ingest.manifest`. This step is mandatory after any ingest, or the app keeps showing the old archive.

Without the archive, the console starts but queries fail (the planner raises `FileNotFoundError` telling you to run `ingest.manifest` first). The test suite is unaffected: it runs without any data.

## Your first query

In the console, pick a preset (for example "How fast is the city?") and run it. Or use the API directly:

```bash
curl -X POST localhost:8000/api/query \
  -H 'Content-Type: application/json' \
  -d '{"query": "q3", "year": 2024}'
```

That returns a `job_id`. Poll it until it is done:

```bash
curl localhost:8000/api/jobs/<job_id>
```

See [API](api.md) for the full endpoint list, including the SSE progress stream and the preset/spec routes.

## Run the tests

```bash
python -m pytest tests/ -q
```

The suite has 48 tests. 19 are synthetic and run everywhere. 29 need the real archive (the API tests and the composer gates) and skip cleanly when it is absent, with the reason named. On a machine with the archive, all 48 run. See [Benchmarks](benchmarks.md) for the three-engine gate, which is a separate, longer run.

## Project layout

```
TripGrid/
├── engine/          # query engine: planner, executor, composer, kernels
├── api/             # FastAPI server, jobs, SSE progress
├── bench/           # three-engine runners + the cold gate
├── ingest/          # TLC download, GPS backfill, partition manifest
├── web/             # React + TypeScript console
├── tests/           # pytest suite (48 tests; 19 synthetic, 29 need the archive)
├── docs/            # architecture, guides, decision records
└── .github/         # CI, CodeQL, Dependabot
```

## Where to go next

- [Architecture](architecture.md): how the pieces fit and the request flow.
- [Engine](engine.md): planner, executor, composer, kernels, and the ceiling.
- [Ingest](ingest.md): building the 16 GB archive.
- [Benchmarks](benchmarks.md): the three-engine gate and the measured numbers.
- [API](api.md): endpoints, jobs, SSE, caching.
- [Deployment](deployment.md): Oracle ARM, Docker, and the 2 GB cap.
