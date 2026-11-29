"""Ingest one GPS-era month (2009 or 2010) into the partitioned archive.

Same flow as ingest.pipeline.ingest_month, but the raw file is normalised
by ingest.gps_schema (GPS -> LocationID via the zone mapper) instead of
the modern schema normaliser. Output layout, validation, quarantine and
manifest entries are identical to the modern path, so the engine cannot
tell a GPS month from a LocationID month once stored.
"""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

from ingest.gps_schema import normalize_gps_table
from ingest.gps_zones import ZoneMapper
from ingest.pipeline import (
    PART_DIR,
    QUAR_DIR,
    RAW_DIR,
    _update_manifest,
    fare_measurements,
    load_borough_map,
    month_window,
)
from ingest.tight import overflow_mask, to_tight, write_tight

_MAPPER: ZoneMapper | None = None


def get_mapper() -> ZoneMapper:
    global _MAPPER
    if _MAPPER is None:
        _MAPPER = ZoneMapper()
    return _MAPPER


def ingest_gps_month(year: int, month: int, fleet: str = "yellow") -> dict:
    raw_path = RAW_DIR / f"{fleet}_tripdata_{year}-{month:02d}.parquet"
    if not raw_path.exists():
        raise FileNotFoundError(f"{raw_path} — run ingest.download first")
    boroughs = load_borough_map()
    mapper = get_mapper()

    table = pq.read_table(raw_path)
    rows_in = table.num_rows
    table, seen, dropped = normalize_gps_table(table, mapper)

    pickup = table.column("pickup_datetime").to_numpy(zero_copy_only=False)
    start, end = month_window(year, month)
    valid = (pickup >= start) & (pickup < end)
    n_quar = int(np.count_nonzero(~valid))

    pu = table.column("pu_location_id").to_numpy(zero_copy_only=False)
    borough = np.array(
        [boroughs.get(int(x), "Unknown").replace("/", "-") for x in pu], dtype=object
    )
    month_label = f"{year}-{month:02d}"

    good = table.filter(valid)
    borough_good = borough[valid]

    overflow = overflow_mask(good)
    n_overflow = int(np.count_nonzero(overflow))
    if n_overflow:
        keep = ~overflow
        bad_overflow = good.filter(overflow)
        good = good.filter(keep)
        borough_good = borough_good[keep]
    else:
        bad_overflow = None

    tight_table, order, tight_info = to_tight(good, year, month)
    borough_sorted = borough_good[order]

    PART_DIR.mkdir(parents=True, exist_ok=True)
    for label in sorted(set(borough_sorted.tolist())):
        rows = np.nonzero(borough_sorted == label)[0]
        out_dir = PART_DIR / month_label / label
        out_dir.mkdir(parents=True, exist_ok=True)
        write_tight(tight_table.take(pa.array(rows)), out_dir / "part-0.parquet")

    reasons: dict[str, int] = {}
    if n_quar:
        reasons["pickup_out_of_month"] = n_quar
    if n_overflow:
        reasons["value_overflows_int32"] = n_overflow
    if reasons:
        QUAR_DIR.mkdir(parents=True, exist_ok=True)
        bad_parts = []
        if n_quar:
            bad_parts.append(
                table.filter(~valid).append_column(
                    "quarantine_reason",
                    pa.array(["pickup_out_of_month"] * n_quar),
                )
            )
        if bad_overflow is not None:
            bad_parts.append(
                bad_overflow.append_column(
                    "quarantine_reason",
                    pa.array(["value_overflows_int32"] * n_overflow),
                )
            )
        pq.write_table(
            pa.concat_tables(bad_parts),
            QUAR_DIR / f"{fleet}_tripdata_{year}-{month:02d}.parquet",
        )

    fares = good.column("fare_amount").to_numpy(zero_copy_only=False)
    entry = {
        "source_file": raw_path.name,
        "fleet": fleet,
        "layout": "v2",
        "gps_mapped": True,
        "dur_saturated": tight_info["dur_saturated"],
        "rows_in": rows_in,
        "rows_partitioned": int(good.num_rows),
        "rows_quarantined": n_quar + n_overflow,
        "quarantine_reasons": reasons,
        "columns_seen": seen,
        "columns_dropped": dropped,
        "zero_distance_trips": int(
            np.count_nonzero(good.column("trip_distance").to_numpy(zero_copy_only=False) == 0)
        ),
        **fare_measurements(fares),
        "boroughs": {
            b: int(np.count_nonzero(borough_good == b)) for b in sorted(set(borough_good))
        },
    }
    _update_manifest(entry)
    return entry


if __name__ == "__main__":
    # usage: python -m ingest.gps_pipeline 2009 1 [2 3 ...]
    year = int(sys.argv[1])
    months = [int(a) for a in sys.argv[2:]] or [1]
    for m in months:
        result = ingest_gps_month(year, m)
        print(json.dumps(result, indent=2))
