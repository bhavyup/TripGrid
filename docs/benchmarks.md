# Benchmarks

TripGrid's numbers are measured, not claimed. Every preset is run on three engines (TripGrid, DuckDB, pandas) over the exact same files on the exact same machine, and every answer is checked against DuckDB's checksum. Where DuckDB wins, the page says so.

## The three-engine gate

`bench/preset_cold3.py` is the gate runner. It runs all 11 presets on all three engines, each as a clean subprocess so the peak-RSS reading is clean, and writes `bench/results/presets_cold.json`.

```bash
python -m bench.preset_cold3
```

The output for each preset records, per engine: `wall_seconds`, `peak_rss_mb`, `rows_scanned`, `partitions_selected`, `rows_out`, and `checksum`. It also records `gate_vs_duckdb` for TripGrid and pandas (whether each engine's checksum matched DuckDB's). A failed engine run is recorded as `{status: "failed", error: ...}` and does not abort the rest. A failed gate is recorded, not fatal.

The gate is a cold run: each engine runs in a fresh subprocess, so no warm caches or leftover state carry over.

## The checksum

The gate compares answers, not just times. The checksum canonicalises rows before hashing:

- Strip derived name fields (`pu_zone_name`, `do_zone_name`, `weekday_name`, `sane_trips`).
- Drop the extra borough names (`pu_borough`, `do_borough`) when a zone code is present (TripGrid adds them as info; DuckDB and pandas return only the zone code). When the borough **is** the dimension (tip_behaviour, fare_percentiles), it stays.
- Round floats to 4 decimal places.
- Sort rows.

If the checksums differ, the gate fails for that engine on that preset. The runner is `bench/preset_runners.py` (DuckDB and pandas as a subprocess CLI) and `bench/preset_cold3.py` (the driver).

## The Numba gate (29 Nov 2026)

The latest full gate, run with 256K batches and the fused Numba kernel for `city_speed`, on the same machine and the same files. Wall time per engine, peak RSS is TripGrid's.

| Preset | TripGrid | DuckDB | pandas | TripGrid peak | Fastest |
|---|---:|---:|---:|---:|---|
| Did congestion pricing work? | 1.17s | 1.10s | 3.66s | 454 MB | DuckDB |
| The COVID collapse and recovery | 1.59s | 2.93s | 6.28s | 468 MB | TripGrid |
| How fast is the city? | 24.95s | 35.48s | 194.32s | 1,428 MB | TripGrid |
| The demand clock | 19.89s | 25.26s | 117.18s | 902 MB | TripGrid |
| Busiest routes | 16.95s | 13.81s | 45.06s | 1,679 MB | DuckDB |
| Tip behaviour | 30.84s | 24.96s | 138.33s | 1,220 MB | DuckDB |
| Airport pickups, fare and tip by payment | 23.41s | 13.97s | 99.61s | 1,418 MB | DuckDB |
| Trips per pickup zone, per month | 15.28s | 14.01s | 44.80s | 1,232 MB | DuckDB |
| Friday-evening Manhattan, top 20 drop-offs | 24.13s | 13.76s | 89.92s | 909 MB | DuckDB |
| Exact fare percentiles per borough | 44.34s | 356.65s | 107.39s | 712 MB | TripGrid |
| The junk audit | 62.83s | 52.99s | 319.27s | 1,444 MB | DuckDB |

**Winners: time TripGrid 4, DuckDB 7. Memory DuckDB 6, pandas 5, TripGrid 0.** All checksums matched DuckDB for all three engines, so the gate passed for every preset.

The highest peak was busiest_routes at 1,679 MB, well under the 2,048 MB ceiling. `city_speed` peaked at 1,428 MB.

## Reading the results

- **Time wins are split.** TripGrid wins the heavy scans where its vectorised kernels and the Numba kernel pay off (city_speed, demand_clock, fare_percentiles, covid_recovery). DuckDB wins the lighter, join-heavy and group-by-heavy presets where its optimiser and columnar execution are stronger.
- **Memory wins are not TripGrid's.** The parallel engine pays for its speed in RAM (8 workers, each holding batches and partials). DuckDB and pandas win on peak RSS. That is the honest trade, and it is why the ceiling exists: speed is only a win if it stays under 2,048 MB.
- **fare_percentiles is the outlier.** TripGrid's exact sparse-bincount hybrid answers in 44s where DuckDB takes 357s, because DuckDB sorts the fares and TripGrid counts them. That is the one preset where the engine's design (exploiting the structure of money) beats a general-purpose engine by an order of magnitude.
- **Small differences are noise.** Shifts of 0.15-0.22s on the ~1s presets are measurement noise, not a real gap.

## The 1M batch failure

Before the Numba gate, the same suite ran at 1M-row batches. `city_speed` peaked at 2,160 MB and breached the ceiling, failing the gate. That failure is what set the 256K batch size. See [ADR 0001](decisions/0001-256k-batch-size.md).

## Running the gate yourself

You need the full archive (see [Ingest](ingest.md)) and the dependencies in `requirements.txt`. The gate takes a while (the 11 presets across 3 engines, each in a fresh subprocess). Run it with:

```bash
python -m bench.preset_cold3
```

Results land in `bench/results/presets_cold.json` (gitignored). The API serves the latest gate at `GET /api/presets/cold`, and the console's Evidence view reads it.

## The honesty rule

No number goes in the README or the CV that was not measured on this machine. Where DuckDB beats TripGrid, the README says so and explains why. The gate is the mechanism that makes that rule enforceable: it is run, not asserted.
