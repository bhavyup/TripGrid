# API

The FastAPI service (`api/app.py`) wraps the engine in jobs, streams progress over SSE, and caches results. It runs on `:8000` in dev (see [Getting started](getting-started.md)). All responses are JSON.

## Endpoints

| Method | Path | What it does |
|---|---|---|
| GET | `/api/health` | `{"ok": true, "name": "TripGrid API"}` |
| GET | `/api/zones` | Zone id to `{borough, zone}` for the result views |
| GET | `/api/meta` | Archive summary: years, months, row counts, newest month, queries, partitions, total rows, archive size, freshness, ceiling, workers, cache stats |
| GET | `/api/plan?query=<id>&year=<yyyy>` | The planner's view for one query and year: pruning stats plus every partition in that year with a `selected` flag |
| POST | `/api/query` | Start a query job (a named query id plus a year) |
| GET | `/api/presets` | The 11 presets with titles, kinds, and specs |
| GET | `/api/builder` | The question-builder toggle surface, with the gate budgets stated up front |
| POST | `/api/spec/validate` | Validate a declarative spec without running it |
| POST | `/api/spec/run` | Start a job for an arbitrary spec |
| POST | `/api/preset/run` | Start a job for one preset |
| GET | `/api/jobs/{job_id}` | Job status: state, progress, result (when done), or error |
| GET | `/api/jobs/{job_id}/events` | SSE stream of progress events for a job |
| GET | `/api/benchmarks` | The benchmark view data (three-engine comparison) |
| GET | `/api/presets/cold` | The latest cold-gate results (`bench/results/presets_cold.json`) |
| GET | `/api/live` | The live-run log (recorded runs, keyed by start year and preset) |

## Jobs

A POST to `/api/query`, `/api/spec/run`, or `/api/preset/run` returns immediately with a `job_id`. The job runs in the background. Poll `GET /api/jobs/{job_id}` for its state, or subscribe to `GET /api/jobs/{job_id}/events` for the SSE progress stream.

A job's states: `queued`, `running`, `done`, `error`. When done, the response carries the rows and the stats (wall time, peak RSS, rows scanned, partitions selected). When it errors, it carries the error message. A run that crosses the 2,048 MB ceiling fails with `CeilingExceeded`.

## Requests

**POST /api/query**

```json
{"query": "q3", "year": 2024}
```

`query` is a named query id from `/api/meta`'s `queries` list. `year` selects the year's months.

**POST /api/preset/run**

```json
{"preset": "city_speed"}
```

**POST /api/spec/run**

```json
{"spec": {"dimensions": ["hour"], "filters": {}, "aggregations": ["avg_speed", "trips"], "range": "all"}}
```

The spec is the declarative form the engine runs natively (see [Engine](engine.md)). Validate it first with `POST /api/spec/validate` if you are building one by hand; it returns the validation errors without running anything.

## The cache

Results are cached in a byte-budgeted LRU (`ResultCache`, 128 MB) in `api/app.py`. The budget is on serialized bytes, not entry count, and a single result larger than the whole budget is not cached at all. The cache key is `preset:{name}:{range}` (and the equivalent for queries and specs).

A cached return is fast and free, but it is **not** a live run. It does not record in the live log, and it does not appear in Evidence as a fresh measurement.

## Live runs

Live runs are recorded separately, keyed by (start year, preset name), for any preset. The console's Evidence view reads `GET /api/live` for the live numbers and `GET /api/presets/cold` for the cold-gate numbers, and shows both. A preset's live bar is drawn as adjacent segments (the smaller first, live solid, cold hatched) so the two are comparable at a glance.

## The meta endpoint

`GET /api/meta` is the console's source of truth for the archive. It returns:

```json
{
  "years": [2009, 2010, "..."],
  "months": ["2009-01", "...", "2026-09"],
  "month_rows": {"2009-01": 1234567},
  "newest_month": "2026-09",
  "queries": [{"id": "q1", "...": "..."}],
  "partitions": 1680,
  "total_rows": 1860520505,
  "archive_bytes": 17179869184,
  "freshness": {"...": "..."},
  "ceiling_mb": 2048.0,
  "workers": 8,
  "cache": {"entries": 3, "bytes": 123456, "budget_bytes": 134217728}
}
```

The header years in the console are dynamic from this endpoint, not hardcoded.

## Errors

- `400` unknown query id on `/api/plan` or `/api/query` (the message lists the valid ids).
- `404` unknown job id on `/api/jobs/{job_id}`.
- `500` on an engine failure, with the error message (including `CeilingExceeded` when a run crosses the ceiling, and the planner's `FileNotFoundError` when the archive index is missing).
