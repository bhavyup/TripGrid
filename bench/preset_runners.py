"""Run one preset (engine.spec.PRESETS) under DuckDB or pandas, as a
subprocess, so each engine gets a clean process and an honest peak-RSS
reading. Prints exactly one JSON line:
{engine, preset, wall_seconds, peak_rss_mb, rows_out, rows_scanned,
 partitions_selected, checksum, status}.

Fairness rules (same as bench/runners.py):
- All three engines read the SAME partitioned files, the exact file
  list the planner selects for that preset (pruning is a property of
  the data layout, not of one engine). The TripGrid numbers come from
  engine.composer.run_preset over the same selection.
- Wall time excludes interpreter/import startup; peak RSS includes
  the interpreter baseline. All three engines are Python processes,
  so the baseline is the same shape for everyone.
- pandas runs the way it is actually used on data this size: one file
  at a time, aggregating as it goes. Loading the whole archive into
  one DataFrame first is the M0 baseline's job, not this runner's.
  Percentiles are exact via a fare histogram (fare_c is int32 cents,
  so a bincount per group is exact and memory-bounded); concatenating
  every fare in the archive into one array would OOM, and the
  histogram gives the identical p50/p90/p99 under the locked
  interpolation idx = p * (N - 1).
- DuckDB runs the same spec as SQL over the same files, with the same
  sane-trip rule (duration 60..14400 s, distance 0.1..200 mi) and the
  same card-only tip rule (payment_type = 1).

Usage: python -m bench.preset_runners --engine duckdb --preset city_speed
"""
from __future__ import annotations

import argparse
import hashlib
import json
import time
from pathlib import Path

import numpy as np

from engine import planner, storage, zones
from engine.measure import PeakSampler
from engine.spec import (
    PRESETS,
    SANE_DIST_MAX_MI,
    SANE_DIST_MIN_MI,
    SANE_DUR_MAX_S,
    SANE_DUR_MIN_S,
    Spec,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
ZONE_RANGE = 266
CARD_PAYMENT_TYPE = 1
# sane-trip bounds in the packed parquet units
SANE_DUR_LO = SANE_DUR_MIN_S
SANE_DUR_HI = SANE_DUR_MAX_S
SANE_DIST_LO_100MI = int(SANE_DIST_MIN_MI * 100)
SANE_DIST_HI_100MI = int(SANE_DIST_MAX_MI * 100)
AIRPORT_IDS: list[int] = []


def _airport_ids() -> list[int]:
    global AIRPORT_IDS
    if not AIRPORT_IDS:
        AIRPORT_IDS = sorted(zones.airport_ids(zones.load_zones()))
    return AIRPORT_IDS


def _months_for(spec: Spec) -> set[str]:
    return set(spec.months)


def _selected(spec: Spec) -> list[dict]:
    """The exact partition list TripGrid reads for this spec."""
    partitions = planner.load_index()
    index_months = sorted({p["month"] for p in partitions})
    # Spec needs the index months to resolve range "all".
    s = Spec(spec.to_dict(), index_months=index_months)
    months = set(s.months)
    boroughs = None
    f = s.filters
    if "pu_boroughs" in f:
        boroughs = {b.replace("/", "-") for b in f["pu_boroughs"]}
    selected, _ = planner.select_partitions(partitions, months=months, boroughs=boroughs)
    return selected


def _files(selected: list[dict]) -> list[str]:
    return [str(REPO_ROOT / e["path"]) for e in selected]


def _checksum(rows: list[dict]) -> str:
    """Checksum over a canonical form: floats rounded to 4dp (so
    engine float noise doesn't false-fail the gate — a large sum
    over 1.86B rows can differ in the 6th decimal by accumulation
    order alone, as junk_audit proved) and rows sorted, so row
    order doesn't matter."""
    def norm(v):
        if isinstance(v, float):
            return round(v, 4)
        if isinstance(v, dict):
            return {k: norm(x) for k, x in v.items()}
        if isinstance(v, (list, tuple)):
            return [norm(x) for x in v]
        return v
    canon_rows = sorted(
        (json.dumps(norm(r), sort_keys=True, default=str) for r in rows)
    )
    canon = json.dumps(canon_rows, sort_keys=True)
    return hashlib.sha256(canon.encode()).hexdigest()[:16]


# ------------------------------------------------------------------
# DuckDB
# ------------------------------------------------------------------
def _duckdb_sql(spec: Spec, files: list[str]) -> str:
    """Build the SQL for one spec. Derived columns first, then the
    spec's filters, group-by and measures on top."""
    f = spec.filters
    dims = list(spec.dimensions)
    measures = set(spec.measures)

    # --- derived columns (CTE) ---
    # m: month string from the filename; ts: pickup timestamp;
    # borough: the partition directory label; hr/wd: hour + Python
    # weekday (Mon=0) from ts; dist_mi/fare/tip in dollars/miles.
    derived = (
        "SELECT *, "
        "regexp_extract(filename, '(\\d{4}-\\d{2})', 1) AS m, "
        "CAST(regexp_extract(filename, '(\\d{4}-\\d{2})', 1) || '-01' AS TIMESTAMP) "
        "  + pickup_off_s * INTERVAL 1 SECOND AS ts, "
        "regexp_extract(filename, '/\\d{4}-\\d{2}/([^/]+)/', 1) AS borough, "
        "dist_100mi / 100.0 AS dist_mi, fare_c / 100.0 AS fare, tip_c / 100.0 AS tip "
        f"FROM read_parquet({files!r}, filename = true)"
    )

    # --- WHERE ---
    wheres: list[str] = []
    if f.get("airport") == "any":
        ids = ", ".join(str(i) for i in _airport_ids())
        wheres.append(f"pu IN ({ids})")
    if "weekdays" in f:
        # DuckDB dayofweek: 0=Sun..6=Sat; Python weekday: 0=Mon..6=Sun.
        py = sorted(int(v) for v in f["weekdays"])
        duck = sorted((v + 1) % 7 for v in py)
        wheres.append(f"dayofweek(ts) IN ({', '.join(str(d) for d in duck)})")
    if "hours" in f:
        hrs = ", ".join(str(int(h)) for h in sorted(f["hours"]))
        wheres.append(f"hour(ts) IN ({hrs})")
    if "payment_types" in f:
        pays = ", ".join(str(int(v)) for v in sorted(f["payment_types"]))
        wheres.append(f"pay IN ({pays})")
    if "fare_min" in f:
        wheres.append(f"fare_c >= {int(round(float(f['fare_min']) * 100))}")
    if "fare_max" in f:
        wheres.append(f"fare_c <= {int(round(float(f['fare_max']) * 100))}")
    if "dist_min" in f:
        wheres.append(f"dist_100mi >= {int(round(float(f['dist_min']) * 100))}")
    if "dist_max" in f:
        wheres.append(f"dist_100mi <= {int(round(float(f['dist_max']) * 100))}")
    if "dur_min" in f:
        wheres.append(f"dur_s >= {int(f['dur_min'])}")
    if "dur_max" in f:
        wheres.append(f"dur_s <= {int(f['dur_max'])}")
    if "min_passengers" in f:
        wheres.append(f"pax >= {int(f['min_passengers'])}")

    # --- GROUP BY expressions (aliased to TripGrid's row keys) ---
    # TripGrid decodes hour_weekday into hour+weekday and route into
    # pu_zone+do_zone, so select those components, not a packed key.
    dim_expr = {
        "month": "m AS month",
        "hour": "hour(ts) AS hour",
        "hour_weekday": "hour(ts) AS hour, ((dayofweek(ts) + 6) % 7) AS weekday",
        # "do" is a reserved word in DuckDB, so it must be quoted.
        "route": 'pu AS pu_zone, "do" AS do_zone',
        "pu_borough": "borough AS pu_borough",
        "payment_type": "pay AS payment_type",
        "pu_zone": "pu AS pu_zone",
        "do_zone": '"do" AS do_zone',
    }
    # group-by uses the bare expressions (no alias)
    dim_group = {
        "month": "m",
        "hour": "hour(ts)",
        "hour_weekday": "hour(ts), ((dayofweek(ts) + 6) % 7)",
        "route": 'pu, "do"',
        "pu_borough": "borough",
        "payment_type": "pay",
        "pu_zone": "pu",
        "do_zone": '"do"',
    }
    group_cols = [dim_group[d] for d in dims]

    # --- SELECT measures ---
    sane = (
        f"(dur_s BETWEEN {SANE_DUR_LO} AND {SANE_DUR_HI} "
        f"AND dist_100mi BETWEEN {SANE_DIST_LO_100MI} AND {SANE_DIST_HI_100MI})"
    )
    sel: list[str] = []
    for d in dims:
        sel.append(dim_expr[d])
    if "trips" in measures:
        sel.append("count(*) AS trips")
    if "sum_fare" in measures:
        sel.append("sum(fare_c) / 100.0 AS sum_fare")
    if "avg_fare" in measures:
        sel.append("avg(fare_c) / 100.0 AS avg_fare")
    if "sum_tip" in measures:
        sel.append("sum(tip_c) / 100.0 AS sum_tip")
    if "avg_tip" in measures:
        sel.append("avg(tip_c) / 100.0 AS avg_tip")
    if "tip_pct" in measures:
        sel.append(
            "CASE WHEN sum(fare_c) > 0 THEN 100.0 * sum(tip_c) / sum(fare_c) "
            "ELSE 0.0 END AS tip_pct"
        )
    if "tip_pct_card" in measures:
        sel.append(
            "CASE WHEN sum(CASE WHEN pay = 1 THEN fare_c ELSE 0 END) > 0 "
            "THEN 100.0 * sum(CASE WHEN pay = 1 THEN tip_c ELSE 0 END) "
            "/ sum(CASE WHEN pay = 1 THEN fare_c ELSE 0 END) "
            "ELSE 0.0 END AS tip_pct_card"
        )
    if "sum_total" in measures:
        sel.append("sum(total_c) / 100.0 AS sum_total")
    if "sum_distance" in measures:
        sel.append("sum(dist_100mi) / 100.0 AS sum_distance")
    if "avg_distance" in measures:
        sel.append("avg(dist_100mi) / 100.0 AS avg_distance")
    if "sum_passengers" in measures:
        sel.append("sum(pax) AS sum_passengers")
    if "avg_passengers" in measures:
        sel.append("avg(pax) AS avg_passengers")
    if "avg_speed" in measures:
        sel.append(
            "CASE WHEN sum(CASE WHEN " + sane + " THEN dur_s ELSE 0 END) > 0 "
            "THEN 3600.0 * sum(CASE WHEN " + sane + " THEN dist_100mi / 100.0 ELSE 0 END) "
            "/ sum(CASE WHEN " + sane + " THEN dur_s ELSE 0 END) "
            "ELSE NULL END AS avg_speed"
        )
    if "avg_duration" in measures:
        sel.append(
            "CASE WHEN sum(CASE WHEN " + sane + " THEN 1 ELSE 0 END) > 0 "
            "THEN sum(CASE WHEN " + sane + " THEN dur_s ELSE 0 END) "
            "/ sum(CASE WHEN " + sane + " THEN 1 ELSE 0 END) "
            "ELSE NULL END AS avg_duration"
        )
    # Percentiles are NOT computed here with quantile_cont — over
    # 1.86B rows it sorts everything in memory and OOMs (the box
    # has 7GB). duckdb_preset runs a separate fare histogram query
    # (group by dims + fare_c, count) and computes the exact
    # percentile from it in Python, the same way pandas does.
    sql = "WITH t AS (" + derived + ") SELECT " + ", ".join(sel) + " FROM t"
    if wheres:
        sql += " WHERE " + " AND ".join(wheres)
    if group_cols:
        sql += " GROUP BY " + ", ".join(group_cols)
    if spec.top_k:
        # sort by the first measure desc, like the composer
        first = spec.measures[0]
        sql += f" ORDER BY {first} DESC NULLS LAST LIMIT {int(spec.top_k)}"
    return sql


def _borough_label_to_name(label: str) -> str:
    zone_map = zones.load_zones()
    names = {z["borough"].replace("/", "-"): z["borough"] for z in zone_map.values()}
    names["N-A"] = "N/A"
    return names.get(label, label)


def duckdb_preset(preset_name: str, spec_dict: dict) -> dict:
    import duckdb

    partitions = planner.load_index()
    index_months = sorted({p["month"] for p in partitions})
    spec = Spec(spec_dict, index_months=index_months)
    selected = _selected(spec)
    files = _files(selected)
    sql = _duckdb_sql(spec, files)
    cur = duckdb.sql(sql)
    cols = [d[0] for d in cur.description]
    rows_out = []
    scanned = 0
    for tup in cur.fetchall():
        row = dict(zip(cols, tup))
        # map the borough label back to the borough name
        if "pu_borough" in row and isinstance(row["pu_borough"], str):
            row["pu_borough"] = _borough_label_to_name(row["pu_borough"])
        rows_out.append(row)
    # Percentiles: exact, from a fare histogram (group by dims +
    # fare_c, count). quantile_cont over 1.86B rows OOMs on this
    # 7GB box, so we count frequencies and interpolate in Python,
    # the same locked idx = q*(N-1) as engine.percentile.
    pct_measures = [m for m in spec.measures if m in ("p50_fare", "p90_fare", "p99_fare")]
    if pct_measures:
        _duckdb_fill_percentiles(duckdb, spec, files, rows_out, pct_measures)
    # rows_scanned: count(*) over the same files+filters (cheap second
    # pass is avoided; use the planner's row estimate when the query
    # itself is a count, else sum the selected partitions' rows).
    # We report the planner's selected-row count as rows_scanned, the
    # same number TripGrid reports for the same selection.
    scanned = int(sum(e.get("rows", 0) for e in selected))
    return {
        "rows": rows_out,
        "rows_scanned": scanned,
        "partitions_selected": len(selected),
        "checksum": _checksum(rows_out),
    }


def _duckdb_fill_percentiles(duckdb, spec: Spec, files: list[str], rows_out: list[dict], pct_measures: list[str]) -> None:
    """Fill p50/p90/p99_fare into rows_out from a fare histogram.
    Groups by the spec's dimensions + fare_c, counts, then
    interpolates each percentile from the per-group histogram."""
    import numpy as np

    dims = list(spec.dimensions)
    # Rebuild the derived CTE + WHERE from _duckdb_sql by reusing its
    # pieces: the CTE and the where list are built the same way.
    # Simplest robust route: rebuild the histogram SQL from scratch
    # using the same derived expression and filters.
    f = spec.filters
    derived = (
        "SELECT *, "
        "regexp_extract(filename, '(\\d{4}-\\d{2})', 1) AS m, "
        "CAST(regexp_extract(filename, '(\\d{4}-\\d{2})', 1) || '-01' AS TIMESTAMP) "
        "  + pickup_off_s * INTERVAL 1 SECOND AS ts, "
        "regexp_extract(filename, '/\\d{4}-\\d{2}/([^/]+)/', 1) AS borough, "
        "dist_100mi / 100.0 AS dist_mi, fare_c / 100.0 AS fare, tip_c / 100.0 AS tip "
        f"FROM read_parquet({files!r}, filename = true)"
    )
    # dimension expressions (same aliases as _duckdb_sql)
    dim_expr = {
        "month": "m AS month",
        "hour": "hour(ts) AS hour",
        "hour_weekday": "hour(ts) AS hour, ((dayofweek(ts) + 6) % 7) AS weekday",
        "route": 'pu AS pu_zone, "do" AS do_zone',
        "pu_borough": "borough AS pu_borough",
        "payment_type": "pay AS payment_type",
        "pu_zone": "pu AS pu_zone",
        "do_zone": '"do" AS do_zone',
    }
    dim_group = {
        "month": "m",
        "hour": "hour(ts)",
        "hour_weekday": "hour(ts), ((dayofweek(ts) + 6) % 7)",
        "route": 'pu, "do"',
        "pu_borough": "borough",
        "payment_type": "pay",
        "pu_zone": "pu",
        "do_zone": '"do"',
    }
    # where clauses (same as _duckdb_sql)
    wheres: list[str] = []
    if f.get("airport") == "any":
        ids = ", ".join(str(i) for i in _airport_ids())
        wheres.append(f"pu IN ({ids})")
    if "weekdays" in f:
        py = sorted(int(v) for v in f["weekdays"])
        duck = sorted((v + 1) % 7 for v in py)
        wheres.append(f"dayofweek(ts) IN ({', '.join(str(d) for d in duck)})")
    if "hours" in f:
        hrs = ", ".join(str(int(h)) for h in sorted(f["hours"]))
        wheres.append(f"hour(ts) IN ({hrs})")
    if "payment_types" in f:
        pays = ", ".join(str(int(v)) for v in sorted(f["payment_types"]))
        wheres.append(f"pay IN ({pays})")
    if "fare_min" in f:
        wheres.append(f"fare_c >= {int(round(float(f['fare_min']) * 100))}")
    if "fare_max" in f:
        wheres.append(f"fare_c <= {int(round(float(f['fare_max']) * 100))}")
    if "dist_min" in f:
        wheres.append(f"dist_100mi >= {int(round(float(f['dist_min']) * 100))}")
    if "dist_max" in f:
        wheres.append(f"dist_100mi <= {int(round(float(f['dist_max']) * 100))}")
    if "dur_min" in f:
        wheres.append(f"dur_s >= {int(f['dur_min'])}")
    if "dur_max" in f:
        wheres.append(f"dur_s <= {int(f['dur_max'])}")
    if "min_passengers" in f:
        wheres.append(f"pax >= {int(f['min_passengers'])}")
    sel_dims = [dim_expr[d] for d in dims]
    grp_dims = [dim_group[d] for d in dims]
    hsql = (
        "WITH t AS (" + derived + ") SELECT " + ", ".join(sel_dims) +
        ", fare_c, count(*) AS n FROM t"
    )
    if wheres:
        hsql += " WHERE " + " AND ".join(wheres)
    hsql += " GROUP BY " + ", ".join(grp_dims) + ", fare_c"
    cur = duckdb.sql(hsql)
    hcols = [d[0] for d in cur.description]
    # histogram per group key: {fare_c: count}
    groups: dict[tuple, dict[int, int]] = {}
    for tup in cur.fetchall():
        d = dict(zip(hcols, tup))
        key = _dim_key(dims, d)
        fare = int(d["fare_c"])
        groups.setdefault(key, {})[fare] = groups.setdefault(key, {}).get(fare, 0) + int(d["n"])
    # compute percentiles per group and merge into rows_out
    qmap = {"p50_fare": 0.5, "p90_fare": 0.9, "p99_fare": 0.99}
    for row in rows_out:
        key = _dim_key(dims, row)
        hist = groups.get(key)
        if not hist:
            for pm in pct_measures:
                row[pm] = None
            continue
        n = sum(hist.values())
        for pm in pct_measures:
            row[pm] = _pct_from_sparse_hist(hist, n, qmap[pm])


def _pct_from_sparse_hist(hist: dict[int, int], n: int, q: float) -> float:
    """Exact percentile from a sparse fare histogram {fare_c: count},
    locked interpolation idx = q * (n - 1), matching
    engine.percentile. Walks the sorted fares (no dense array — the
    fare range spans billions of cents with junk extremes, so a
    dense array would need 16GB)."""
    idx = q * (n - 1)
    lo = int(idx // 1)
    frac = idx - lo
    # value at rank lo (0-based) and lo+1
    cum = 0
    v_lo = None
    v_hi = None
    for fare in sorted(hist):
        cnt = hist[fare]
        if v_lo is None and cum + cnt > lo:
            v_lo = fare
        if v_lo is not None and cum + cnt > lo + 1:
            v_hi = fare
            break
        cum += cnt
    if v_lo is None:
        v_lo = sorted(hist)[-1]
    if v_hi is None:
        v_hi = v_lo
    return (v_lo + frac * (v_hi - v_lo)) / 100.0


def _dim_key(dims: list[str], row: dict) -> tuple:
    """The group key for one row, using the dimension names TripGrid
    emits (month/hour/weekday/pu_zone/do_zone/pu_borough/
    payment_type). hour_weekday expands to (hour, weekday); route
    expands to (pu_zone, do_zone)."""
    key: list = []
    for d in dims:
        if d == "hour_weekday":
            key.append(row.get("hour"))
            key.append(row.get("weekday"))
        elif d == "route":
            key.append(row.get("pu_zone"))
            key.append(row.get("do_zone"))
        elif d == "pu_borough":
            # histogram rows carry the raw borough label; map it
            v = row.get("pu_borough")
            key.append(_borough_label_to_name(v) if isinstance(v, str) else v)
        else:
            key.append(row.get(d))
    return tuple(key)


# ------------------------------------------------------------------
# pandas
# ------------------------------------------------------------------
def _pandas_needed_columns(spec: Spec) -> list[str]:
    return spec.needed_columns()


def pandas_preset(preset_name: str, spec_dict: dict) -> dict:
    import pandas as pd

    partitions = planner.load_index()
    index_months = sorted({p["month"] for p in partitions})
    spec = Spec(spec_dict, index_months=index_months)
    selected = _selected(spec)
    cols_needed = _pandas_needed_columns(spec)
    # A pure count (trips by month) needs no data column, but
    # iter_canonical yields an empty dict then, so nothing gets
    # counted. Read one cheap column so the file is genuinely read
    # and the rows counted.
    if not cols_needed:
        cols_needed = ["pu_location_id"]
    f = spec.filters
    dims = list(spec.dimensions)
    measures = set(spec.measures)
    has_pct = bool(spec.percentile_measures)

    # Accumulators keyed by the mixed-radix group key, mirroring the
    # composer's bucket layout so the checksum matches.
    from engine.spec import Spec as _Spec  # noqa
    cards = [spec.cardinality(d) for d in dims]
    buckets = 1
    for c in cards:
        buckets *= c
    acc_count = np.zeros(buckets, dtype=np.int64)
    acc_fare = np.zeros(buckets)
    acc_tip = np.zeros(buckets)
    acc_card_fare = np.zeros(buckets)
    acc_card_tip = np.zeros(buckets)
    acc_total = np.zeros(buckets)
    acc_dist = np.zeros(buckets)
    acc_pax = np.zeros(buckets)
    acc_sane_count = np.zeros(buckets, dtype=np.int64)
    acc_sane_dist = np.zeros(buckets)
    acc_sane_dur = np.zeros(buckets)
    # percentile histograms: sparse {fare_c: count} per bucket
    hist: dict[int, dict[int, int]] = {}

    zone_map = zones.load_zones()
    borough_names = sorted({z["borough"] for z in zone_map.values()} | {"Unknown"})
    borough_code = {b: i for i, b in enumerate(borough_names)}
    airports = np.array(_airport_ids(), dtype=np.int64)
    scanned = 0

    for e in selected:
        path = REPO_ROOT / e["path"]
        month_str = e["month"]
        pu_borough_label = e["borough"]
        for n_rows, cols in storage.iter_canonical(path, cols_needed, 1 << 20, month=month_str):
            if n_rows == 0:
                continue
            scanned += n_rows
            df = pd.DataFrame({k: v for k, v in cols.items()})
            # --- filters (pandas masks) ---
            mask = pd.Series(True, index=df.index)
            if "airport" in f and f.get("airport") == "any":
                mask &= df["pu_location_id"].isin(airports)
            if "weekdays" in f or "hours" in f:
                wd = df["pickup_datetime"].dt.dayofweek
                hr = df["pickup_datetime"].dt.hour
                if "weekdays" in f:
                    mask &= wd.isin(sorted(int(v) for v in f["weekdays"]))
                if "hours" in f:
                    mask &= hr.isin(sorted(int(v) for v in f["hours"]))
            if "payment_types" in f:
                mask &= df["payment_type"].isin(sorted(int(v) for v in f["payment_types"]))
            if "fare_min" in f:
                mask &= df["fare_amount"] >= float(f["fare_min"])
            if "fare_max" in f:
                mask &= df["fare_amount"] <= float(f["fare_max"])
            if "dist_min" in f:
                mask &= df["trip_distance"] >= float(f["dist_min"])
            if "dist_max" in f:
                mask &= df["trip_distance"] <= float(f["dist_max"])
            if "dur_min" in f or "dur_max" in f:
                dur = (df["dropoff_datetime"] - df["pickup_datetime"]).dt.total_seconds().astype(np.int64)
                if "dur_min" in f:
                    mask &= dur >= int(f["dur_min"])
                if "dur_max" in f:
                    mask &= dur <= int(f["dur_max"])
            if "min_passengers" in f:
                mask &= df["passenger_count"] >= int(f["min_passengers"])
            if not bool(mask.all()):
                df = df[mask]
                if len(df) == 0:
                    continue
            # --- dimension codes (same packing as the composer) ---
            key = np.zeros(len(df), dtype=np.int64)
            for dim, card in zip(dims, cards):
                if dim == "month":
                    code = np.full(len(df), list(spec.months).index(month_str), dtype=np.int64)
                elif dim == "pu_borough":
                    bname = pu_borough_label.replace("-", "/")
                    if bname not in borough_code:
                        # "Staten-Island" -> "Staten Island"; "N-A" -> "N/A"
                        bname = {"Staten-Island": "Staten Island", "N-A": "N/A"}.get(
                            pu_borough_label, pu_borough_label
                        )
                    code = np.full(len(df), borough_code.get(bname, borough_code["Unknown"]), dtype=np.int64)
                elif dim == "pu_zone":
                    code = df["pu_location_id"].to_numpy(dtype=np.int64)
                elif dim == "do_zone":
                    code = df["do_location_id"].to_numpy(dtype=np.int64)
                elif dim == "route":
                    code = (
                        df["pu_location_id"].to_numpy(dtype=np.int64) * 266
                        + df["do_location_id"].to_numpy(dtype=np.int64)
                    )
                elif dim == "hour":
                    code = df["pickup_datetime"].dt.hour.to_numpy(dtype=np.int64)
                elif dim == "weekday":
                    code = df["pickup_datetime"].dt.dayofweek.to_numpy(dtype=np.int64)
                elif dim == "hour_weekday":
                    code = (
                        df["pickup_datetime"].dt.hour.to_numpy(dtype=np.int64) * 7
                        + df["pickup_datetime"].dt.dayofweek.to_numpy(dtype=np.int64)
                    )
                elif dim == "payment_type":
                    code = df["payment_type"].to_numpy(dtype=np.int64)
                else:
                    raise ValueError(f"unhandled dim {dim}")
                key = key * card + code
            # --- accumulate ---
            acc_count += np.bincount(key, minlength=buckets)
            if "fare_amount" in df.columns:
                fare = df["fare_amount"].to_numpy(dtype=np.float64)
                acc_fare += np.bincount(key, weights=fare, minlength=buckets)
                if "tip_amount" in df.columns:
                    tip = df["tip_amount"].to_numpy(dtype=np.float64)
                    acc_tip += np.bincount(key, weights=tip, minlength=buckets)
                if "payment_type" in df.columns:
                    card = df["payment_type"].to_numpy() == CARD_PAYMENT_TYPE
                    if card.any():
                        acc_card_fare += np.bincount(key[card], weights=fare[card], minlength=buckets)
                        acc_card_tip += np.bincount(key[card], weights=tip[card], minlength=buckets)
            if "total_amount" in df.columns:
                acc_total += np.bincount(
                    key, weights=df["total_amount"].to_numpy(dtype=np.float64), minlength=buckets
                )
            if "trip_distance" in df.columns:
                acc_dist += np.bincount(
                    key, weights=df["trip_distance"].to_numpy(dtype=np.float64), minlength=buckets
                )
            if "passenger_count" in df.columns:
                acc_pax += np.bincount(
                    key, weights=df["passenger_count"].to_numpy(dtype=np.float64), minlength=buckets
                )
            need_sane = bool(measures & {"avg_speed", "avg_duration"})
            if need_sane:
                dur = (df["dropoff_datetime"] - df["pickup_datetime"]).dt.total_seconds().to_numpy(dtype=np.float64)
                dist = df["trip_distance"].to_numpy(dtype=np.float64)
                sane = (
                    (dur >= SANE_DUR_MIN_S) & (dur <= SANE_DUR_MAX_S)
                    & (dist >= SANE_DIST_MIN_MI) & (dist <= SANE_DIST_MAX_MI)
                )
                if sane.any():
                    sk = key[sane]
                    acc_sane_count += np.bincount(sk, minlength=buckets)
                    acc_sane_dist += np.bincount(sk, weights=dist[sane], minlength=buckets)
                    acc_sane_dur += np.bincount(sk, weights=dur[sane], minlength=buckets)
            if has_pct:
                fare_c = np.round(df["fare_amount"].to_numpy(dtype=np.float64) * 100).astype(np.int64)
                # Fare histogram per bucket as a sparse dict
                # {fare_c: count}. A dense bincount would need an
                # array spanning the full fare range (billions of
                # cents with junk extremes) — 16GB. Sparse handles
                # negative fares naturally, no shift needed.
                for b in np.unique(key):
                    sub = fare_c[key == b]
                    if sub.size == 0:
                        continue
                    vals, counts = np.unique(sub, return_counts=True)
                    d = hist.setdefault(int(b), {})
                    for v, c in zip(vals, counts):
                        d[int(v)] = d.get(int(v), 0) + int(c)

    # --- decode rows ---
    rows_out: list[dict] = []
    present = np.nonzero(acc_count > 0)[0]
    for b in present:
        b = int(b)
        codes = []
        rest = b
        for card in reversed(cards):
            codes.append(rest % card)
            rest //= card
        codes.reverse()
        row: dict = {}
        for dim, code in zip(dims, codes):
            code = int(code)
            if dim == "month":
                row["month"] = list(spec.months)[code]
            elif dim == "pu_borough":
                row["pu_borough"] = borough_names[code]
            elif dim == "pu_zone":
                row["pu_zone"] = code
            elif dim == "do_zone":
                row["do_zone"] = code
            elif dim == "route":
                pu, do = divmod(code, 266)
                row["pu_zone"] = pu
                row["do_zone"] = do
            elif dim == "hour":
                row["hour"] = code
            elif dim == "weekday":
                row["weekday"] = code
            elif dim == "hour_weekday":
                row["hour"], row["weekday"] = divmod(code, 7)
            elif dim == "payment_type":
                row["payment_type"] = code
        count = int(acc_count[b])
        get = lambda a: float(a[b])
        for m in spec.measures:
            if m == "trips":
                row["trips"] = count
            elif m == "sum_fare":
                row["sum_fare"] = get(acc_fare)
            elif m == "avg_fare":
                row["avg_fare"] = get(acc_fare) / count if count else None
            elif m == "sum_tip":
                row["sum_tip"] = get(acc_tip)
            elif m == "avg_tip":
                row["avg_tip"] = get(acc_tip) / count if count else None
            elif m == "tip_pct":
                fs = get(acc_fare)
                row["tip_pct"] = 100.0 * get(acc_tip) / fs if fs > 0 else 0.0
            elif m == "tip_pct_card":
                fs = get(acc_card_fare)
                row["tip_pct_card"] = 100.0 * get(acc_card_tip) / fs if fs > 0 else 0.0
            elif m == "sum_total":
                row["sum_total"] = get(acc_total)
            elif m == "sum_distance":
                row["sum_distance"] = get(acc_dist)
            elif m == "avg_distance":
                row["avg_distance"] = get(acc_dist) / count if count else None
            elif m == "sum_passengers":
                row["sum_passengers"] = get(acc_pax)
            elif m == "avg_passengers":
                row["avg_passengers"] = get(acc_pax) / count if count else None
            elif m == "avg_duration":
                sc = int(acc_sane_count[b])
                row["avg_duration"] = get(acc_sane_dur) / sc if sc else None
            elif m == "avg_speed":
                sd = get(acc_sane_dur)
                row["avg_speed"] = get(acc_sane_dist) / (sd / 3600.0) if sd > 0 else None
            elif m in ("p50_fare", "p90_fare", "p99_fare"):
                h = hist.get(b)
                if h is None:
                    row[m] = None
                else:
                    n = sum(h.values())
                    if n == 0:
                        row[m] = None
                    else:
                        q = {"p50_fare": 0.5, "p90_fare": 0.9, "p99_fare": 0.99}[m]
                        row[m] = _pct_from_sparse_hist(h, n, q)
        rows_out.append(row)
    if spec.sort == "measure" or spec.top_k:
        first = spec.measures[0]
        rows_out.sort(
            key=lambda r: (r.get(first) if r.get(first) is not None else float("-inf")),
            reverse=True,
        )
    if spec.top_k:
        rows_out = rows_out[: spec.top_k]
    return {
        "rows": rows_out,
        "rows_scanned": int(scanned),
        "partitions_selected": len(selected),
        "checksum": _checksum(rows_out),
    }


def _pct_from_hist(h: np.ndarray, n: int, q: float, shift: int = 0) -> float:
    """Exact percentile from a fare histogram (cents), locked
    interpolation idx = q * (n - 1), matching engine.percentile.
    `shift` is the amount the histogram index was shifted by (to
    keep negative fares non-negative); it is subtracted back."""
    idx = q * (n - 1)
    lo = int(np.floor(idx))
    frac = idx - lo
    cum = np.cumsum(h)
    # value at rank lo (0-based) and lo+1
    v_lo = int(np.searchsorted(cum, lo + 1, side="left"))
    v_hi = int(np.searchsorted(cum, lo + 2, side="left")) if lo + 1 < n else v_lo
    return (v_lo + frac * (v_hi - v_lo) - shift) / 100.0


ENGINES = {"duckdb": duckdb_preset, "pandas": pandas_preset}


def run_one(engine: str, preset_name: str) -> dict:
    preset = PRESETS[preset_name]
    if preset.get("kind") == "audit":
        # one pass per part, like composer.run_preset
        rows: list[dict] = []
        wall_total = 0.0
        peak_max = 0.0
        scanned_total = 0
        parts_selected = 0
        for part in preset["parts"]:
            t0 = time.perf_counter()
            with PeakSampler() as sampler:
                res = ENGINES[engine](preset_name + "/" + part["name"], part["spec"])
            wall_total += time.perf_counter() - t0
            peak_max = max(peak_max, sampler.peak_mb)
            scanned_total += res["rows_scanned"]
            parts_selected += res["partitions_selected"]
            row = {"part": part["name"], "label": part["label"]}
            if res["rows"]:
                row.update(res["rows"][0])
            else:
                row["trips"] = 0
            rows.append(row)
        # The checksum is over the combined part rows, the same way
        # the driver's _run_tripgrid checksums TripGrid's combined
        # rows — so the gate compares like with like. (Hashing the
        # joined per-part checksums would never match TripGrid's
        # combined-rows checksum, even when every value agrees.)
        return {
            "engine": engine,
            "preset": preset_name,
            "wall_seconds": round(wall_total, 3),
            "peak_rss_mb": round(peak_max, 1),
            "rows_out": len(rows),
            "rows_scanned": scanned_total,
            "partitions_selected": parts_selected,
            "checksum": _checksum(rows),
            "rows": rows,
        }
    t0 = time.perf_counter()
    with PeakSampler() as sampler:
        res = ENGINES[engine](preset_name, preset["spec"])
    wall = time.perf_counter() - t0
    return {
        "engine": engine,
        "preset": preset_name,
        "wall_seconds": round(wall, 3),
        "peak_rss_mb": round(sampler.peak_mb, 1),
        "rows_out": len(res["rows"]),
        "rows_scanned": res["rows_scanned"],
        "partitions_selected": res["partitions_selected"],
        "checksum": res["checksum"],
        "rows": res["rows"],
    }


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--engine", required=True, choices=list(ENGINES))
    ap.add_argument("--preset", required=True, choices=list(PRESETS))
    args = ap.parse_args()
    out = run_one(args.engine, args.preset)
    # keep the printed line small: rows only for gating are already
    # checksummed; drop the full rows from stdout.
    out.pop("rows", None)
    print(json.dumps(out))
