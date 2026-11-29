"""Schema normalisation for the GPS-era TLC files (2009 and 2010).

The 2009 and 2010 yellow files predate LocationID: they carry pickup and
dropoff GPS (lon/lat) and a different column vocabulary, and the two years
differ from each other too. This module maps either variant onto the ONE
canonical schema (ingest/schema.py CANONICAL), filling pu/do LocationID
from the GPS via ingest/gps_zones.ZoneMapper. Columns the file does not
have (congestion surcharge, airport fee, ...) become nulls, exactly as
the modern normaliser does.

2009 variant (string datetimes, string payment codes):
  vendor_name, Trip_Pickup_DateTime, Trip_Dropoff_DateTime,
  Passenger_Count, Trip_Distance, Start_Lon, Start_Lat, Rate_Code,
  store_and_forward, End_Lon, End_Lat, Payment_Type, Fare_Amt,
  surcharge, mta_tax, Tip_Amt, Tolls_Amt, Total_Amt
2010 variant (string datetimes AND string vendor/rate codes, lon/lat names):
  vendor_id, pickup_datetime, dropoff_datetime, passenger_count,
  trip_distance, pickup_longitude, pickup_latitude, rate_code,
  store_and_fwd_flag, dropoff_longitude, dropoff_latitude, payment_type,
  fare_amount, surcharge, mta_tax, tip_amount, tolls_amount, total_amount
  (vendor_id is a code like 'VTS', rate_code a string; both are unstored,
  so they fall back to nulls rather than failing the cast.)

Payment codes (2009 strings): CRD=1 credit, CSH=2 cash, NOC=3 no charge,
DIS=4 dispute, UNK=5 unknown, VOID=6 voided. Anything else -> 5.
"""

from __future__ import annotations

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc

from ingest.gps_zones import ZoneMapper
from ingest.schema import CANONICAL

PAYMENT_CODES = {"CRD": 1, "CSH": 2, "NOC": 3, "DIS": 4, "UNK": 5, "VOID": 6}

# canonical name -> list of raw names to try, in order (case-insensitive match
# is done by lowercasing both sides).
_RAW_NAMES: dict[str, list[str]] = {
    "vendor_id": ["vendor_id"],
    "pickup_datetime": ["trip_pickup_datetime", "pickup_datetime"],
    "dropoff_datetime": ["trip_dropoff_datetime", "dropoff_datetime"],
    "passenger_count": ["passenger_count"],
    "trip_distance": ["trip_distance"],
    "ratecode_id": ["rate_code", "ratecodeid"],
    "store_and_fwd_flag": ["store_and_fwd_flag", "store_and_forward"],
    "payment_type": ["payment_type"],
    "fare_amount": ["fare_amt", "fare_amount"],
    "extra": ["surcharge", "extra"],
    "mta_tax": ["mta_tax"],
    "tip_amount": ["tip_amt", "tip_amount"],
    "tolls_amount": ["tolls_amt", "tolls_amount"],
    "total_amount": ["total_amt", "total_amount"],
}

_GPS_NAMES = {
    "pu_lon": ["start_lon", "pickup_longitude"],
    "pu_lat": ["start_lat", "pickup_latitude"],
    "do_lon": ["end_lon", "dropoff_longitude"],
    "do_lat": ["end_lat", "dropoff_latitude"],
}


def _find(table: pa.Table, names: list[str]) -> pa.ChunkedArray | None:
    lowered = {c.lower(): c for c in table.column_names}
    for n in names:
        if n in lowered:
            return table.column(lowered[n])
    return None


def _to_datetime(col: pa.ChunkedArray) -> pa.ChunkedArray:
    if pa.types.is_timestamp(col.type):
        return col.cast(pa.timestamp("us"))
    # string datetimes: "2009-01-01 00:00:00"
    return pc.strptime(col, format="%Y-%m-%d %H:%M:%S", unit="us")


def _to_payment(col: pa.ChunkedArray) -> pa.ChunkedArray:
    if pa.types.is_string(col.type) or pa.types.is_large_string(col.type):
        vals = col.to_pylist()
        mapped = [PAYMENT_CODES.get((v or "").strip().upper(), 5) for v in vals]
        return pa.array(mapped, type=pa.int64())
    return col.cast(pa.int64(), safe=False)


def _to_numeric_or_null(col: pa.ChunkedArray, typ: pa.DataType) -> pa.ChunkedArray:
    """Cast to a numeric type, falling back to nulls.

    vendor_id / ratecode_id are not stored in the tight layout, and the
    GPS-era files carry them as vendor-code strings ('VTS') that cannot
    cast to int. A failed cast becomes nulls instead of killing the month.
    """
    try:
        return col.cast(typ, safe=False)
    except (pa.ArrowInvalid, pa.ArrowNotImplementedError, ValueError):
        return pa.nulls(col.length(), type=typ)


def _to_flag(col: pa.ChunkedArray) -> pa.ChunkedArray:
    if pa.types.is_string(col.type) or pa.types.is_large_string(col.type):
        return col.cast(pa.string())
    # numeric 0/1 -> "N"/"Y"
    vals = col.to_numpy(zero_copy_only=False)
    out = np.where(np.nan_to_num(vals.astype(np.float64)) == 1, "Y", "N")
    return pa.array(out, type=pa.string())


def normalize_gps_table(
    table: pa.Table, mapper: ZoneMapper
) -> tuple[pa.Table, list[str], list[str]]:
    """Return (canonical table, columns_seen, columns_dropped).

    pu/do LocationID come from the GPS via the mapper; junk GPS maps to 264.
    """
    seen: list[str] = []
    dropped: list[str] = []
    lowered = {c.lower() for c in table.column_names}
    for raw in table.column_names:
        if raw.lower() in (
            "vendor_name",
            "trip_pickup_datetime",
            "trip_dropoff_datetime",
            "start_lon",
            "start_lat",
            "end_lon",
            "end_lat",
            "pickup_longitude",
            "pickup_latitude",
            "dropoff_longitude",
            "dropoff_latitude",
        ) or raw.lower().replace("_", "") in (
            "vendorname",
            "trippickupdatetime",
            "tripdropoffdatetime",
        ):
            seen.append(raw)
        elif raw.lower() in {n for names in _RAW_NAMES.values() for n in names}:
            seen.append(raw)
        else:
            dropped.append(raw)

    cols: dict[str, pa.ChunkedArray] = {}
    for name, typ in CANONICAL.items():
        if name in ("pu_location_id", "do_location_id"):
            continue
        raw = _find(table, _RAW_NAMES.get(name, [name]))
        if raw is None:
            cols[name] = pa.nulls(table.num_rows, type=typ)
            continue
        if name in ("pickup_datetime", "dropoff_datetime"):
            cols[name] = _to_datetime(raw)
        elif name == "payment_type":
            cols[name] = _to_payment(raw)
        elif name == "store_and_fwd_flag":
            cols[name] = _to_flag(raw)
        elif name in ("vendor_id", "ratecode_id"):
            # Not stored in the tight layout; a vendor-code string ('VTS')
            # must not kill the month. Falls back to nulls.
            cols[name] = _to_numeric_or_null(raw, typ)
        else:
            cols[name] = raw.cast(typ, safe=False)

    # GPS -> LocationID, in chunks so a 14M-row month stays bounded.
    pu_lon = _find(table, _GPS_NAMES["pu_lon"])
    pu_lat = _find(table, _GPS_NAMES["pu_lat"])
    do_lon = _find(table, _GPS_NAMES["do_lon"])
    do_lat = _find(table, _GPS_NAMES["do_lat"])
    if pu_lon is None or pu_lat is None or do_lon is None or do_lat is None:
        raise ValueError("GPS columns not found in this file")
    pu_ids, do_ids = mapper.map_trip_ends(
        pu_lon.to_numpy(zero_copy_only=False).astype(np.float64),
        pu_lat.to_numpy(zero_copy_only=False).astype(np.float64),
        do_lon.to_numpy(zero_copy_only=False).astype(np.float64),
        do_lat.to_numpy(zero_copy_only=False).astype(np.float64),
    )
    cols["pu_location_id"] = pa.array(pu_ids, type=pa.int64())
    cols["do_location_id"] = pa.array(do_ids, type=pa.int64())

    out = pa.Table.from_arrays(
        [cols[name] for name in CANONICAL], names=list(CANONICAL.keys())
    )
    return out, seen, dropped
