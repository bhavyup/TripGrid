# Ingest

The archive is the engine's input: 1,860,520,505 trips across 213 months (2009-01 to 2026-09), stored as 1,680 Parquet partitions, 16 GB on disk. It is built from the public NYC TLC monthly files, normalised to one canonical schema, partitioned by pickup month and borough, and indexed for the planner.

The archive is **not** in this repo. `data/` is gitignored. Build it on your own machine with the pipeline below.

## Sources

Monthly Parquet files from the NYC TLC CDN, one per month, for example `yellow_tripdata_2024-01.parquet` (~48 MB, ~3.0M trips). The files drift over the years: column casing changes (`Airport_fee` vs `airport_fee`), `tpep_` prefixes come and go, and `cbd_congestion_fee` only exists from Jan 2025. Ingestion normalises all of that away.

## The pipeline

For one month, `ingest/pipeline.py`:

1. **Download** the month's file (`ingest/download.py`).
2. **Normalise** to the canonical schema (`ingest/schema.py`). Column names are lowercased, `tpep_` prefixes are stripped, and known aliases are mapped (`vendorid` to `vendor_id`, `pulocationid` to `pu_location_id`, and so on). Columns the file does not have are added as nulls of the canonical type. Columns nobody knows are dropped and recorded.
3. **Partition** by pickup month x pickup borough (borough via the TLC zone lookup).
4. **Quarantine** rows whose pickup timestamp falls outside the file's own month. TLC files routinely contain pickup timestamps from 2001, 2008, or 2099, and partitioning blindly by `pickup_datetime` would create garbage partitions and wreck the pruning stats. Quarantined rows go to `data/quarantine/` and are counted per file, not deleted.
5. **Update the manifest** for the month.

Run it for one month with:

```bash
python -m ingest.pipeline --year 2024 --month 1
```

## The GPS era (2009-2010)

Only 2009 and 2010 are GPS files (about 340M rows). They have latitude/longitude instead of LocationIDs. `ingest/gps_pipeline.py` (`ingest_gps_month`) maps each trip's pickup and dropoff coordinates to a TLC zone via the zone mapper (`ingest/gps_zones.py`, `ingest/gps_schema.py`), then writes the same partitioned layout. The GPS-to-LocationID cutoff is Jan 2011: from then on, the files carry LocationIDs natively.

## The canonical schema

`ingest/schema.py` defines 20 canonical columns, in stored order:

`vendor_id`, `pickup_datetime`, `dropoff_datetime`, `passenger_count`, `trip_distance`, `ratecode_id`, `store_and_fwd_flag`, `pu_location_id`, `do_location_id`, `payment_type`, `fare_amount`, `extra`, `mta_tax`, `tip_amount`, `tolls_amount`, `improvement_surcharge`, `total_amount`, `congestion_surcharge`, `airport_fee`, `cbd_congestion_fee`.

The engine never sees the drift. It reads canonical names only.

## The partition layout

```
data/
├── raw/                  # monthly TLC files as downloaded
├── partitioned/          # the engine layout
│   ├── 2024-01/
│   │   ├── Manhattan/
│   │   │   └── part-0.parquet
│   │   ├── Brooklyn/
│   │   └── ...
│   ├── 2024-02/
│   └── ...
│   └── partitions.json   # the partition index (built by ingest.manifest)
└── quarantine/           # out-of-range rows, per month
```

Each partition file is one month x one borough. The layout is fleet-aware: a fleet directory can sit above the month (`<fleet>/<month>/<borough>/<file>`), defaulting to `yellow`.

## The two storage layouts

The partitioned files exist in two layouts (see [Engine](engine.md#storage)):

- **v1:** canonical column names and types, money and distance as float64, real timestamp columns. ~22.1 bytes/row.
- **v2 (tight):** money and distance as exact int32 cents/hundredths of a mile, pickup as a uint32 count of seconds into the partition month plus an int32 trip duration, ids narrowed to uint16/uint8. 9.92 bytes/row measured on a Jan 2024 probe.

The engine detects the layout per file and translates on the fly, so a question's answer never depends on which layout a file happens to be in.

## The manifest

`ingest/manifest.py` builds the partition index, `data/partitioned/partitions.json`, from Parquet file metadata and column statistics. It reads no row data. Each entry is `{path, month, borough, rows, fare_min, fare_max, fleet, layout}`, plus a `generated_at` timestamp and a `total_rows` count.

**Rebuild it after every ingest:**

```bash
python -m ingest.manifest
```

The planner reads only this index. If you ingest new data and skip this step, the app keeps showing the old archive, because the API reads `partitions.json`, not the raw files.

## Freshness

`ingest/freshness.py` tracks how current the archive is (newest month, row counts, archive size on disk). The API surfaces it in `/api/meta` as `freshness`, and the console shows it in the header.

## What is gitignored

`data/` (raw files, partitions, quarantine, the index) and `bench/results/` (gate outputs) are gitignored. The repo holds code, docs, and tests. The data is built locally.
