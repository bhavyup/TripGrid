# Deployment

TripGrid deploys to a small VM, not a PaaS container. The engine needs real RAM: it scans multi-GB Parquet files under a 2,048 MB ceiling, and a 512 MB free container would OOM on the first multi-year query.

## Target

**Oracle Cloud Always Free, Ampere A1: 2 OCPU, 12 GB RAM.** That is the current shape (not the older 4-OCPU assumption). The 12 GB gives the engine its 2 GB ceiling plus room for the API, the web server, and the OS. The 2 OCPU shape is enough for the 8-worker pool because the workers are I/O and memory bound on Parquet scans, not CPU bound on a single core.

## Docker

Run the API in a container with the ceiling enforced at the container level as well as the application level:

```bash
docker run --memory=2g -p 8000:8000 tripgrid-api
```

`--memory=2g` is the hard backstop. The application-level ceiling (`DEFAULT_CEILING_MB = 2048.0`, enforced by `PeakSampler` and `CeilingExceeded`) is the one that fails a single run cleanly with an error instead of letting the container get killed. Both should be set; the container limit protects the host, the application limit protects the user experience.

The 16 GB archive is mounted as a volume, not baked into the image. The image holds code and dependencies only.

## The dev server

In development, `tests/run_dev.sh` starts the API on `:8000` and Vite on `:5173`. It only starts the API if `:8000` is free, so kill the old API process first when `api/app.py` changes. Stop everything with `tests/stop_server.sh`.

A proc-manager runs on `:5180` (in `tools/`) with a "Restart dev server" button. It is a convenience for local development, not part of the deployed stack.

## Production notes

- **Pre-warm the preset cache on startup.** The 11 presets are the console's front page. Running them once at startup (or on a schedule) fills the 128 MB LRU cache, so the first visitor gets instant answers instead of waiting for a cold scan. A cached return does not record a live run, so pre-warming does not pollute the live log.
- **Measure on the box.** After deploying, run `city_speed` once on the deployed machine and record its wall time and peak. The numbers in the README were measured on the dev PC; the deployed box is a different machine, and its numbers belong in the deployment notes, not the README.
- **Keep the ceiling.** Do not raise `DEFAULT_CEILING_MB` to make a slow query pass. The ceiling is the product's guarantee. If a query cannot run under it, the query or the engine needs work, not the limit.
- **The archive is a volume.** Keep `data/` outside the image and outside the repo. Rebuild the partition index (`python -m ingest.manifest`) after any ingest on the deployed box, or the API will serve the old archive.

## Environment

- Python 3.14, dependencies in `requirements.txt` (`numpy`, `pandas`, `pyarrow`, `duckdb`, `numba`, `psutil`, `fastapi`, `uvicorn`, `pytest`, `matplotlib`, `httpx`).
- Node 22, web dependencies in `web/package.json` (React 19, TypeScript 5.8, Vite 6, framer-motion 12).
- The engine falls back to NumPy when `numba` is not installed, so the Numba kernel is optional at deploy time, but the deployed box should have it: it is what makes `city_speed` beat DuckDB.
