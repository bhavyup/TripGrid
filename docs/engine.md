# Engine

The engine is the core of TripGrid: a chunked, out-of-core query pipeline over Parquet partitions, written in vectorised NumPy with a single fused Numba kernel for the hottest query. It answers questions under a hard 2,048 MB memory ceiling and proves every answer against DuckDB.

## Pipeline

```
planner → executor → composer → kernels
  (which       (stream      (per-batch      (bincount,
   partitions   batches      partials,      top-k,
   to open)     via pool)    merge)         radix)
```

A query enters as a spec (see `engine/spec.py`) or a named preset. The planner picks the partitions. The executor streams them in batches through a worker pool. The composer turns each batch into a partial aggregate. Partials merge by addition. The result is rows plus stats.

## Planner

`engine/planner.py` is the only module that reads the partition index, `data/partitioned/partitions.json`. It never opens the data itself.

- `load_index()` reads the index and raises `FileNotFoundError` ("run ingest.manifest first") when it does not exist.
- `select_partitions(partitions, months, boroughs)` filters the index by month (`YYYY-MM`) and/or borough names and returns the selected entries plus pruning stats: `partitions_total`, `partitions_selected`, `partitions_pruned`, `rows_total`, `rows_selected`.

Pruning is the engine's first and cheapest optimisation: most queries touch a fraction of the 1,680 partitions, and the skipped ones are never opened.

## Storage

`engine/storage.py` is the one place that knows how trips are physically stored. Everything above it (kernels, executor, composer, benchmark runners) speaks canonical names and canonical values: dollars as float64, real timestamps, int64 ids. Translation happens here, per batch, in vectorised NumPy.

Two layouts exist:

| Layout | Description | Size |
|---|---|---|
| **v1** | The original layout: canonical column names and types, money and distance as float64 dollars/miles, real timestamp columns | ~22.1 bytes/row |
| **v2** | The tight layout: money and distance as exact int32 cents/hundredths of a mile, pickup as a uint32 count of seconds into the partition month plus an int32 trip duration, ids narrowed to uint16/uint8 | 9.92 bytes/row (measured Jan 2024 probe) |

v2 stored columns: `pickup_off_s`, `dur_s`, `pu`, `do`, `pay`, `pax`, `dist_100mi`, `fare_c`, `tip_c`, `total_c`, `cong_c`, `airport_c`.

`iter_canonical(path, columns, batch_rows, month)` streams a partition file as `(n_rows, {canonical: ndarray})` batches. It detects the layout from the schema (`fare_c` present means v2) and translates per batch: cents are divided by 100 back to dollars, pickup offsets are added to the month base to rebuild timestamps, and dropoff is rebuilt as pickup plus duration. Requesting a column the layout does not store raises `KeyError` loudly, at the file that cannot answer, rather than as a silent null.

The v2 layout is fleet-agnostic: it is defined over the canonical schema that `ingest.schema` produces for every fleet, so green/FHV/HVFHV partitions will land in the same shape when their turn comes.

## Executor

`engine/executor.py` owns the worker pool, the batch streaming, and the ceiling.

- **Ceiling:** `DEFAULT_CEILING_MB = 2048.0`. `PeakSampler` (in `engine/measure.py`) samples tree RSS while a run is in flight. Crossing it raises `CeilingExceeded`.
- **Workers:** `DEFAULT_WORKERS = 8`. The pool fans partitions out across 8 workers; each worker runs the composer's `_partial` over its batches.
- **Batch size:** `POOL_BATCH_ROWS = 262_144` (256K rows per batch). See [ADR 0001](decisions/0001-256k-batch-size.md) for why 256K and not 1M.
- **Sequential batch size:** `DEFAULT_BATCH_ROWS = 65_536` for the non-pool paths.
- **Entry points:** `run_q1` through `run_q4` (the four original query shapes), plus `iter_zone_chunks` for zone iteration.

## Composer

`engine/composer.py` is where a spec becomes an answer.

- `run_preset(name)` runs one of the 11 named presets and returns `(rows, stats)`. `run_spec(spec)` runs an arbitrary declarative spec the same way.
- `_partial` is the per-batch pipeline: it streams batches via `storage.iter_canonical`, extracts only the dimensions the spec needs (lazily, so an unused column is never materialised), applies the spec's filters, and accumulates into partial count/sum vectors.
- **Zero-copy:** timestamps are int64 views (`.view("int64")` on datetime64[us]), never copies; the filter runs inside `np.bincount` via weights, so no intermediate filtered array exists. See [ADR 0003](decisions/0003-zero-copy-kernels.md).
- **Merging:** partials merge by addition. Counts add, sums add, and a mean is a merged sum divided by a merged count at the end. That merge property is what makes chunked, out-of-core execution give the same answer as reading everything at once.

## Kernels

`engine/kernels.py` holds the vectorised NumPy building blocks. No Python row loops anywhere in a hot path.

| Kernel | What it does |
|---|---|
| `group_count` / `group_sum` / `group_mean` | Count/sum/mean per key via `np.bincount`, one linear pass, O(N) |
| `composite_key(high, low, low_range)` | Combine two int key columns into one: `high * low_range + low` |
| `weekday_of` / `hour_of` / `weekday_and_hour` | Weekday (Mon=0..Sun=6) and hour (0..23) from the int64 microsecond view; the fused version converts once and derives both |
| `topk_indices(values, k)` | Top-k via `np.argpartition` (O(N), no full sort), then sorts only the k winners |
| `select_kth_int64(values, k)` | Radix selection on int64 cents: bucket by the top byte, keep the bucket holding rank k, repeat. The percentile fallback |
| `merge_partials(a, b)` | Add two partial count/sum vectors |

## Numba kernel

`engine/numba_kernels.py` holds one fused kernel, `avg_speed_hour`, compiled with `@njit(nogil=True, cache=True)`. It is the only place in the engine that imports numba, and it is guarded: if numba is not installed, `HAS_NUMBA` is False and callers fall back to the NumPy path.

The kernel does the whole `city_speed` batch in one pass: hour, the sane filter, duration, and accumulation. It is bit-for-bit the same as the NumPy path it replaces (duration is floor((dropoff - pickup) / 1e6) seconds, hour is (pickup_us // 3.6e9) % 24, every sum accumulates in row order), so the gate checksum is unchanged. It cut `city_speed` from 34.4s to 24.9s, past DuckDB's 35.5s. See [ADR 0002](decisions/0002-numba-city-speed-kernel.md).

## Exact percentiles

`engine/percentile.py` implements the locked hybrid design (from the design doc, Traps C). An exact percentile over 40M+ rows cannot sort the data in memory, and a sketch (t-digest etc.) is approximate, so both were rejected. The design exploits the structure of money instead.

Per chunk of fares:

1. Convert dollars to cents (x100). Fares that are exact cents in the normal range $0-$1,000 take the fast path: `np.bincount` over 100,001 counters (~800 KB, sized by the **cap**, never by the largest fare seen, so one $335,544 fare cannot demand ~800 MB of counters).
2. Everything else (negative fares, fares over $1,000, fares that are not an exact number of cents) goes through `np.unique` and is kept exactly, at its exact value.
3. Both parts merge into one small sparse table of (fare, count) pairs, sorted by fare. On TLC data a whole month has only ~9k-12k distinct fares, so the table stays tiny.

Chunk tables merge by adding counts for equal fares, so the final table is exactly the table a single pass over all rows would build. Percentiles are then read off it with DuckDB's `quantile_cont` rule: `idx = p * (N - 1)`, linearly interpolating between the two neighbouring order statistics, including when they are different fare values.

**Fallback:** if a bucket's distinct fares ever exploded past ~2M, the sparse table would grow too big. The fallback is radix selection (`kernels.select_kth_int64` on int64 cents), synthetically tested, not a hot path. Measured TLC distinct counts (~12k/month) are two orders of magnitude below the trigger.

## The preset catalog

`engine/spec.py` defines 11 presets. Each has a title, a kind (`spec` or `audit`), and a spec (dimensions, filters, aggregations, range).

| # | Preset | Title | Kind |
|---|---|---|---|
| 1 | `congestion_verdict` | Did congestion pricing work? | spec |
| 2 | `covid_recovery` | The COVID collapse and recovery | spec |
| 3 | `city_speed` | How fast is the city? | spec |
| 4 | `demand_clock` | The demand clock | spec |
| 5 | `busiest_routes` | Busiest routes | spec |
| 6 | `tip_behaviour` | Tip behaviour | spec |
| 7 | `airport_payments` | Airport pickups, fare and tip by payment | spec |
| 8 | `zone_month_trips` | Trips per pickup zone, per month | spec |
| 9 | `friday_manhattan` | Friday-evening Manhattan, top 20 drop-offs | spec |
| 10 | `fare_percentiles` | Exact fare percentiles per borough | spec |
| 11 | `junk_audit` | The junk audit | audit |

## Sane trips

A trip counts toward speed averages only when it is sane: duration 60..14,400 seconds **and** distance 0.1..200 miles. Average speed is the ratio of sums (total distance over total time), never the mean of per-trip speeds. The sane filter is applied in the Numba kernel and in the NumPy path identically.
