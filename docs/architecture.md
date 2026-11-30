# Architecture

TripGrid is a query engine over 1.86 billion NYC taxi trips, wrapped in a product that makes the engineering visible. The engine answers questions under a hard 2 GB memory ceiling. The product (FastAPI + React) runs those questions, streams progress, and shows the three-engine evidence for every run.

## System overview

```mermaid
flowchart LR
    subgraph DATA["Data · 16 GB Parquet"]
        A["1,680 partitions<br/>month / borough · ZSTD"]
    end
    subgraph ENGINE["Engine · Python"]
        B["planner<br/>prune by manifest"]
        C["executor<br/>8 workers · 256K batches"]
        D["composer<br/>zero-copy NumPy kernels"]
        E["numba kernel<br/>city_speed only"]
    end
    subgraph VERIFY["Verification"]
        F["DuckDB<br/>reference"]
        G["pandas<br/>baseline"]
    end
    subgraph PRODUCT["Product · FastAPI + React"]
        H["api/app.py<br/>jobs + SSE progress"]
        I["web/<br/>console + evidence"]
    end
    A --> B --> C --> D
    D --> E
    D --> F
    D --> G
    D --> H --> I
```

## Layers

| Layer | What it does | Key modules |
|---|---|---|
| **Data** | 1,680 Parquet partitions (month x borough, ZSTD), plus a JSON partition index | `ingest/`, `data/partitioned/partitions.json` |
| **Engine** | Plans, executes, and composes answers under the ceiling | `engine/planner.py`, `engine/executor.py`, `engine/composer.py`, `engine/kernels.py`, `engine/numba_kernels.py`, `engine/percentile.py`, `engine/storage.py` |
| **Verification** | Runs every preset on DuckDB and pandas and checksums the answers | `bench/preset_cold3.py`, `bench/preset_runners.py` |
| **Product** | Jobs, SSE progress, a 128 MB result cache, and the React console | `api/app.py`, `web/` |

## Request flow

A query from the console travels like this:

1. **POST /api/query** (or `/api/preset/run`, `/api/spec/run`) creates a job and returns a `job_id`. The job is queued; the response is immediate.
2. **The planner** (`engine/planner.py`) loads `data/partitioned/partitions.json` and selects the partitions the question can touch, by month and borough. Everything else is pruned without being opened. The plan reports how much was skipped.
3. **The executor** (`engine/executor.py`) streams the selected partitions in 256K-row batches through a pool of 8 workers. Each worker runs the composer's `_partial` over its batches and returns partial aggregates.
4. **The composer** (`engine/composer.py`) merges the partials (counts and sums add; a mean is a merged sum over a merged count) and returns rows plus stats (wall time, peak RSS, rows scanned, partitions selected).
5. **The API** stores the result in the 128 MB LRU cache, marks the job done, and streams progress over SSE while it runs.
6. **The console** renders the result and, in Evidence, the three-engine comparison for that preset.

A cached return does **not** count as a live run. Live runs are recorded separately, keyed by (start year, preset name), for any preset.

## The memory ceiling

The ceiling is 2,048 MB (`DEFAULT_CEILING_MB` in `engine/executor.py`), enforced across the whole process tree, not just the main process. `engine/measure.py` provides `PeakSampler`, which samples RSS (via `psutil`, including child processes) while a run is in flight. If the sampled peak crosses the ceiling, the run raises `CeilingExceeded` and fails loudly instead of silently swapping or OOMing.

The ceiling is what drove the two biggest engineering decisions:

- **Batch size 256K** (`POOL_BATCH_ROWS = 262_144`). 1M-row batches were faster per row but spilled the CPU caches and peaked at 2,160 MB on `city_speed`, breaching the ceiling. 256K keeps roughly 550 MB of headroom. See [ADR 0001](decisions/0001-256k-batch-size.md).
- **Zero-copy kernels.** Timestamps are read as int64 views, dimensions are extracted lazily, and filters run inside `np.bincount` via weights, so no intermediate filtered copy exists. See [ADR 0003](decisions/0003-zero-copy-kernels.md).

## The result cache

`api/app.py` keeps a byte-budgeted LRU cache (`ResultCache`, 128 MB). It is budgeted by serialized byte size, not entry count, and a single result larger than the whole budget is not cached at all. The cache key is `preset:{name}:{range}` (and the equivalent for queries and specs). A cache hit returns instantly and does not record a live run.

## Module map

| Module | Responsibility |
|---|---|
| `engine/planner.py` | Load the partition index; select partitions by month/borough; report pruning stats |
| `engine/storage.py` | The one place that knows the on-disk layouts (v1 and the v2 tight layout); translates stored columns to canonical values per batch |
| `engine/executor.py` | Worker pool, batch streaming, the 2,048 MB ceiling, `run_q1`..`run_q4` |
| `engine/composer.py` | `run_preset` and `run_spec`; the `_partial` per-batch pipeline; merges partials into rows |
| `engine/kernels.py` | Vectorised NumPy kernels: bincount group-by, composite keys, top-k, radix selection |
| `engine/numba_kernels.py` | The fused `@njit` kernel for `city_speed` (with a NumPy fallback when numba is absent) |
| `engine/percentile.py` | Exact fare percentiles: the sparse bincount hybrid and the `quantile_cont` walker |
| `engine/spec.py` | The declarative query spec, the 11-preset catalog, and the spec validator |
| `engine/zones.py` | The TLC zone lookup (265 zones, borough mapping) |
| `engine/measure.py` | `PeakSampler`: tree-RSS sampling during a run |
| `api/app.py` | FastAPI: jobs, SSE, cache, meta, plan, presets, builder, benchmarks, live |
| `ingest/` | Download, normalise, partition, GPS backfill, manifest, freshness |
| `bench/` | Three-engine runners and the cold gate (`preset_cold3.py`) |
| `web/` | React + TypeScript console |

## Key invariants

These are the rules the engine never breaks. They are locked in the design doc and enforced by the test suite and the gate.

- **Sane trips:** a trip counts toward speed averages only when its duration is 60..14,400 seconds and its distance is 0.1..200 miles. Average speed is the ratio of sums (total distance over total time), never the mean of per-trip speeds.
- **Exact percentiles:** fares are counted exactly (bincount fast path plus an outlier slice), and the quantile walker uses DuckDB's `quantile_cont` rule, `idx = p * (N - 1)` with linear interpolation between neighbours.
- **Checksums:** every preset's answers must match DuckDB's checksum, or the gate fails. The checksum strips derived name fields, drops borough names when a zone code is present, rounds floats to 4 decimal places, and sorts rows.
- **No fast-but-wrong numbers:** if a run cannot be verified, it is not reported as a result.
- **Where DuckDB wins, the log says so.** The honesty rule is a feature, not a footnote.
