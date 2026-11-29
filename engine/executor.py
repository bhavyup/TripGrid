"""Chunked executor (M1): runs a query over the partitioned dataset
by reading small pieces, never the whole thing.

For each Parquet file under data/partitioned it streams batches of
`batch_rows` rows (PyArrow `iter_batches`), turns each batch into a
partial result with the kernels, and merges partials by addition.
Peak memory is watched the whole time; if the process tree crosses
the ceiling, the run fails loudly instead of quietly swapping.

M1 runs single-process on purpose: the worker pool is M2. What M1
proves is the chunk-and-merge machinery and the memory ceiling.
"""
from __future__ import annotations

import json
import re
import sys
import time
from pathlib import Path

import numpy as np

from engine import kernels, storage
from engine.measure import PeakSampler

REPO_ROOT = Path(__file__).resolve().parent.parent
PART_DIR = REPO_ROOT / "data" / "partitioned"

ZONE_RANGE = 512  # zone ids are 0..265; 512 gives composite keys headroom
MONTHS = 12
DEFAULT_CEILING_MB = 2048.0
DEFAULT_BATCH_ROWS = 65_536

_MONTH_RE = re.compile(r"^(\d{4})-(\d{2})$")


class CeilingExceeded(RuntimeError):
    pass


def _month_index(path: Path) -> int:
    """The layout is partitioned/<YYYY-MM>/<borough>/<file>.parquet —
    find the path part that looks like a month and use it."""
    for part in path.parts:
        m = _MONTH_RE.match(part)
        if m:
            return int(m.group(2)) - 1
    raise ValueError(f"no YYYY-MM partition in path: {path}")


def iter_zone_chunks(year: int, batch_rows: int = DEFAULT_BATCH_ROWS):
    """Yield (month_index, pu_location_id array) pieces, one batch at a time."""
    files = sorted(PART_DIR.glob(f"{year}-*/**/*.parquet"))
    if not files:
        raise FileNotFoundError(f"no partitioned files for {year} under {PART_DIR}")
    for path in files:
        month_idx = _month_index(path)
        for _n, cols in storage.iter_canonical(
            path, ["pu_location_id"], batch_rows
        ):
            yield month_idx, cols["pu_location_id"]


def run_q1(
    year: int,
    batch_rows: int = DEFAULT_BATCH_ROWS,
    ceiling_mb: float = DEFAULT_CEILING_MB,
    workers: int = 1,
    pool=None,
    progress=None,
) -> tuple[np.ndarray, dict]:
    """Benchmark Query 1: trips per pickup zone per month.

    Returns (counts, stats) where counts is a (12, ZONE_RANGE) matrix:
    counts[month, zone] = trips that started in that zone that month.
    workers=1 is the original M1 single-process path; workers>1 uses
    the pool (one partial count vector per file, merged by addition).
    """
    if workers > 1:
        return _run_q1_pool(year, workers, ceiling_mb, pool=pool, progress=progress)
    counts = np.zeros(MONTHS * ZONE_RANGE, dtype=np.int64)
    rows = 0
    chunks = 0
    t0 = time.perf_counter()
    with PeakSampler() as sampler:
        for month_idx, zones in iter_zone_chunks(year, batch_rows):
            keys = kernels.composite_key(
                np.full(zones.shape, month_idx, dtype=np.int64), zones, ZONE_RANGE
            )
            counts = kernels.merge_partials(counts, kernels.group_count(keys, counts.size))
            rows += int(zones.size)
            chunks += 1
            if sampler.peak_mb > ceiling_mb:
                raise CeilingExceeded(
                    f"peak RSS {sampler.peak_mb:.0f} MB crossed ceiling {ceiling_mb:.0f} MB"
                )
    wall = time.perf_counter() - t0
    stats = {
        "query": "Q1 trips per pickup zone per month",
        "year": year,
        "rows_scanned": rows,
        "chunks": chunks,
        "batch_rows": batch_rows,
        "wall_seconds": round(wall, 3),
        "rows_per_second": int(rows / wall) if wall > 0 else 0,
        "peak_rss_mb": round(sampler.peak_mb, 1),
        "ceiling_mb": ceiling_mb,
        "under_ceiling": sampler.peak_mb <= ceiling_mb,
    }
    return counts.reshape(MONTHS, ZONE_RANGE), stats


# ---------------------------------------------------------------- M2
# Pruning (planner picks files from the index) + a small worker pool
# (2-3 workers, DESIGN Traps B) + the zone join + top-k.
# Each worker handles whole files and returns a small partial; the
# main process merges partials by addition, exactly as in M1.

from concurrent.futures import ThreadPoolExecutor

from engine import planner, zones

PAYMENT_TYPES = 8  # payment_type values are 0..6 in practice
FRIDAY = 4  # in kernels.weekday_of numbering (Monday=0)
EVENING_START, EVENING_END = 17, 23  # 17:00 .. 23:59
POOL_BATCH_ROWS = 262_144  # 256K rows per batch: 1M measured faster but crossed the 2048MB ceiling on city_speed (2160MB); 256K keeps ~550MB headroom (2026-11-29)
# Workers are THREADS, not processes (changed after the process pool
# measured 1.4-1.8 GB peak: eight Python+PyArrow runtimes duplicated
# in RAM). The heavy work — Parquet decode/decompression in PyArrow's
# C++ layer and the NumPy kernels — releases the GIL, so threads get
# real multi-core execution while sharing ONE runtime; a thread's
# marginal cost is just its batch buffers. The ceiling is still
# enforced by measurement on every run (_run_pool raises if the
# process crosses it). If a future kernel turns out to hold the GIL,
# the suite numbers will show it and this goes back to processes.
DEFAULT_WORKERS = 8
# Cost-based fast path: when the planner's surviving row estimate is
# tiny, scheduling a pool costs more than the scan itself — run the
# partials inline on the calling thread instead. (Real engines do
# the same check; the manifest makes the estimate free.)
INLINE_ROWS_THRESHOLD = 1_000_000


def _months_of(year: int) -> set[str]:
    return {f"{year}-{m:02d}" for m in range(1, 13)}


def _run_pool(
    worker,
    jobs: list,
    workers: int,
    ceiling_mb: float,
    est_rows: int | None = None,
    pool=None,
    progress=None,
    rows_of=None,
):
    """Run worker over jobs, merge nothing — returns the list of
    partials plus run stats. Peak RSS is measured on the process
    (threads share it), and the ceiling is enforced on it.

    est_rows is the planner's surviving-row estimate: below
    INLINE_ROWS_THRESHOLD the pool is skipped entirely and the
    partials run inline — scheduling would cost more than the scan.

    pool: an optional caller-owned ThreadPoolExecutor (the API
    server lends its ONE shared pool; the CLI creates a private one
    per run). rows_of: optional callable mapping a completed
    partial to the rows it scanned — the composer passes one (its
    partials carry the count); the legacy question runners do not,
    so their progress events carry no live row count. progress:
    optional callback(done, total, rows, peak) fired as each job
    finishes — rows is the rows scanned so far (None when rows_of
    is unset), peak is the peak RSS so far in MB. The server
    bridges it to its event loop.
    """
    inline = est_rows is not None and est_rows < INLINE_ROWS_THRESHOLD
    t0 = time.perf_counter()
    # Live numbers for the console's progress stream, held in a
    # one-item list so the nested collector can update them.
    rows_so_far = [0]
    with PeakSampler() as sampler:
        def _fire(done: int, part=None) -> None:
            if part is not None and rows_of is not None:
                rows_so_far[0] += rows_of(part)
            if progress:
                progress(done, len(jobs),
                         rows_so_far[0] if rows_of is not None else None,
                         round(sampler.peak_mb, 1))

        if inline:
            partials = []
            for i, job in enumerate(jobs, start=1):
                partial = worker(job)
                partials.append(partial)
                _fire(i, partial)
        else:
            from concurrent.futures import as_completed

            def _collect(executor):
                futures = {executor.submit(worker, job): i for i, job in enumerate(jobs)}
                out = [None] * len(futures)
                done = 0
                for fut in as_completed(futures):
                    part = fut.result()
                    out[futures[fut]] = part
                    done += 1
                    _fire(done, part)
                return out

            if pool is not None:
                partials = _collect(pool)
            else:
                with ThreadPoolExecutor(max_workers=workers) as own_pool:
                    partials = _collect(own_pool)
    wall = time.perf_counter() - t0
    if sampler.peak_mb > ceiling_mb:
        raise CeilingExceeded(
            f"peak RSS {sampler.peak_mb:.0f} MB crossed ceiling {ceiling_mb:.0f} MB"
        )
    stats = {
        "wall_seconds": round(wall, 3),
        "peak_rss_mb": round(sampler.peak_mb, 1),
        "ceiling_mb": ceiling_mb,
        "under_ceiling": sampler.peak_mb <= ceiling_mb,
        "workers": 0 if inline else workers,
        "inline_fast_path": inline,
    }
    return partials, stats


def _q2_partial(job) -> tuple[np.ndarray, np.ndarray, np.ndarray, int]:
    path, month, airport_tuple = job
    airports = np.array(airport_tuple, dtype=np.int64)
    counts = np.zeros(PAYMENT_TYPES, dtype=np.int64)
    fare_sum = np.zeros(PAYMENT_TYPES, dtype=np.float64)
    tip_sum = np.zeros(PAYMENT_TYPES, dtype=np.float64)
    scanned = 0
    for _n, cols in storage.iter_canonical(
        path,
        ["pu_location_id", "payment_type", "fare_amount", "tip_amount"],
        POOL_BATCH_ROWS,
        month=month,
    ):
        pu = cols["pu_location_id"]
        scanned += pu.size
        mask = np.isin(pu, airports)
        if not mask.any():
            continue
        pay = cols["payment_type"][mask]
        fare = cols["fare_amount"][mask]
        tip = cols["tip_amount"][mask]
        counts += kernels.group_count(pay, PAYMENT_TYPES)
        fare_sum += kernels.group_sum(pay, fare, PAYMENT_TYPES)
        tip_sum += kernels.group_sum(pay, tip, PAYMENT_TYPES)
    return counts, fare_sum, tip_sum, scanned


def run_q2(year: int, workers: int = DEFAULT_WORKERS, ceiling_mb: float = DEFAULT_CEILING_MB, pool=None, progress=None):
    """Benchmark Query 2: for rides that START at an airport, the
    average fare and tip % per payment type. Pruning: only the
    boroughs that contain an airport (Queens, EWR) are read."""
    zone_map = zones.load_zones()
    airports = zones.airport_ids(zone_map)
    airport_boroughs = {zone_map[i]["borough"].replace("/", "-") for i in airports}
    index = planner.load_index()
    selected, prune = planner.select_partitions(
        index, months=_months_of(year), boroughs=airport_boroughs
    )
    jobs = [
        (str(REPO_ROOT / e["path"]), e["month"], tuple(sorted(airports)))
        for e in selected
    ]
    partials, stats = _run_pool(
        _q2_partial, jobs, workers, ceiling_mb,
        est_rows=prune["rows_selected"], pool=pool, progress=progress,
    )
    counts = sum(p[0] for p in partials)
    fare_sum = sum(p[1] for p in partials)
    tip_sum = sum(p[2] for p in partials)
    rows = []
    for pay in range(PAYMENT_TYPES):
        if counts[pay] == 0:
            continue
        rows.append(
            {
                "payment_type": pay,
                "trips": int(counts[pay]),
                "avg_fare": float(fare_sum[pay] / counts[pay]),
                "tip_pct": float(100.0 * tip_sum[pay] / fare_sum[pay])
                if fare_sum[pay] > 0
                else 0.0,
            }
        )
    stats.update(prune)
    stats["rows_scanned"] = int(sum(p[3] for p in partials))
    stats["query"] = "Q2 airport pickups: avg fare + tip % by payment type"
    stats["airport_zone_ids"] = sorted(airports)
    return rows, stats


def _q3_partial(job) -> tuple[np.ndarray, int]:
    path, month = job
    counts = np.zeros(ZONE_RANGE, dtype=np.int64)
    scanned = 0
    for _n, cols in storage.iter_canonical(
        path, ["pickup_datetime", "do_location_id"], POOL_BATCH_ROWS,
        month=month,
    ):
        dt = cols["pickup_datetime"]
        scanned += dt.size
        # One fused pass for weekday+hour, then keep only Fridays
        # (~1/7 of rows) before the hour check — the expensive
        # filtering then runs on the small subset, not the batch.
        weekday, hour = kernels.weekday_and_hour(dt)
        friday = np.nonzero(weekday == FRIDAY)[0]
        if friday.size == 0:
            continue
        evening = friday[
            (hour[friday] >= EVENING_START) & (hour[friday] <= EVENING_END)
        ]
        if evening.size == 0:
            continue
        do = cols["do_location_id"][evening]
        counts += kernels.group_count(do, ZONE_RANGE)
    return counts, scanned


def run_q3(year: int, workers: int = DEFAULT_WORKERS, ceiling_mb: float = DEFAULT_CEILING_MB, k: int = 20, pool=None, progress=None):
    """Benchmark Query 3: top-20 drop-off zones for rides that start
    in Manhattan on a Friday evening (17:00-23:59). Pruning: only
    Manhattan partitions are read. The zone join turns ids into
    names at the very end, on 20 rows only."""
    index = planner.load_index()
    selected, prune = planner.select_partitions(
        index, months=_months_of(year), boroughs={"Manhattan"}
    )
    jobs = [(str(REPO_ROOT / e["path"]), e["month"]) for e in selected]
    partials, stats = _run_pool(
        _q3_partial, jobs, workers, ceiling_mb,
        est_rows=prune["rows_selected"], pool=pool, progress=progress,
    )
    counts = sum(p[0] for p in partials)
    zone_map = zones.load_zones()
    rows = []
    for rank, zone_id in enumerate(kernels.topk_indices(counts, k), start=1):
        info = zone_map.get(int(zone_id), {"borough": "?", "zone": "?"})
        rows.append(
            {
                "rank": rank,
                "do_location_id": int(zone_id),
                "zone": info["zone"],
                "borough": info["borough"],
                "trips": int(counts[zone_id]),
            }
        )
    stats.update(prune)
    stats["rows_scanned"] = int(sum(p[1] for p in partials))
    stats["query"] = "Q3 Friday-evening Manhattan pickups: top-20 drop-off zones"
    return rows, stats


# ---------------------------------------------------------------- M3

from engine import percentile


def _q1_partial(job) -> tuple[int, np.ndarray, int]:
    path, month_idx = job
    counts = np.zeros(ZONE_RANGE, dtype=np.int64)
    scanned = 0
    for _n, cols in storage.iter_canonical(
        path, ["pu_location_id"], POOL_BATCH_ROWS
    ):
        zones_arr = cols["pu_location_id"]
        scanned += zones_arr.size
        counts += kernels.group_count(zones_arr, ZONE_RANGE)
    return month_idx, counts, scanned


def _run_q1_pool(year: int, workers: int, ceiling_mb: float, pool=None, progress=None):
    index = planner.load_index()
    selected, prune = planner.select_partitions(index, months=_months_of(year))
    jobs = [
        (str(REPO_ROOT / e["path"]), int(e["month"][5:7]) - 1) for e in selected
    ]
    partials, stats = _run_pool(
        _q1_partial, jobs, workers, ceiling_mb,
        est_rows=prune["rows_selected"], pool=pool, progress=progress,
    )
    counts = np.zeros((MONTHS, ZONE_RANGE), dtype=np.int64)
    scanned = 0
    for month_idx, vec, n in partials:
        counts[month_idx] += vec
        scanned += n
    stats.update(prune)
    stats["rows_scanned"] = int(scanned)
    stats["rows_per_second"] = int(scanned / stats["wall_seconds"])
    stats["query"] = "Q1 trips per pickup zone per month (pool)"
    stats["year"] = year
    return counts, stats


def _q4_partial(job) -> tuple[str, np.ndarray, np.ndarray, int]:
    path, borough = job
    keys = np.empty(0, dtype=np.float64)
    counts = np.empty(0, dtype=np.int64)
    table = (keys, counts)
    scanned = 0
    for _n, cols in storage.iter_canonical(
        path, ["fare_amount"], POOL_BATCH_ROWS
    ):
        fares = cols["fare_amount"]
        scanned += fares.size
        table = percentile.merge_sparse(table, percentile.chunk_sparse_table(fares))
    return borough, table[0], table[1], scanned


def run_q4(year: int, workers: int = DEFAULT_WORKERS, ceiling_mb: float = DEFAULT_CEILING_MB, pool=None, progress=None):
    """Benchmark Query 4: exact fare percentiles (p50/p90/p99) per
    pickup borough, via the locked hybrid sparse-table design.
    Every partition of the year is read (percentiles are holistic —
    no borough or month can be skipped), but each file is one
    borough, so workers return one sparse table per file and the
    main process merges twelve small tables per borough."""
    index = planner.load_index()
    selected, prune = planner.select_partitions(index, months=_months_of(year))
    jobs = [(str(REPO_ROOT / e["path"]), e["borough"]) for e in selected]
    partials, stats = _run_pool(
        _q4_partial, jobs, workers, ceiling_mb,
        est_rows=prune["rows_selected"], pool=pool, progress=progress,
    )
    by_borough: dict[str, tuple[np.ndarray, np.ndarray]] = {}
    scanned = 0
    for borough, keys, counts, n in partials:
        scanned += n
        cur = by_borough.get(
            borough, (np.empty(0, dtype=np.float64), np.empty(0, dtype=np.int64))
        )
        by_borough[borough] = percentile.merge_sparse(cur, (keys, counts))
    rows = []
    for borough in sorted(by_borough):
        keys, counts = by_borough[borough]
        qs = percentile.percentiles_from_sparse(keys, counts)
        rows.append(
            {
                "borough": borough,
                "trips": int(counts.sum()),
                "distinct_fares": int(keys.size),
                "p50": qs[0.5],
                "p90": qs[0.9],
                "p99": qs[0.99],
            }
        )
    stats.update(prune)
    stats["rows_scanned"] = int(scanned)
    stats["query"] = "Q4 exact fare percentiles p50/p90/p99 per pickup borough"
    return rows, stats


if __name__ == "__main__":
    year = int(sys.argv[1]) if len(sys.argv) > 1 else 2024
    counts, stats = run_q1(year)
    print(json.dumps(stats, indent=2))
    out_dir = REPO_ROOT / "bench" / "results"
    out_dir.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(out_dir / f"q1_engine_{year}.npz", counts=counts)
    (out_dir / f"q1_engine_{year}.json").write_text(
        json.dumps(stats, indent=2), encoding="utf-8"
    )
    print(f"total trips counted: {int(counts.sum()):,}")
