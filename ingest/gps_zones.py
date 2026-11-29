"""GPS -> TLC zone mapping for pre-Jul-2016 trip files.

The Jan 2009-Jun 2016 yellow files carry pickup/dropoff GPS (lon/lat) and
no LocationID. This module maps each GPS point to its TLC zone LocationID
by point-in-polygon against the official taxi-zone file (NYC Open Data,
263 zones, data/raw/taxi_zones.geojson). Points that match no zone (junk
coordinates like 0,0, nulls, or outside NYC) map to LocationID 264
(Unknown), per the 2.0 spec.

Performance: a Shapely STRtree over the 263 zone polygons, queried
vectorised (shapely 2.x). A month is ~14M trips -> ~28M points; processed
in 1M-point chunks so peak memory stays bounded. A point on a shared
boundary matches two zones; the smaller LocationID wins (deterministic).

Predicate note: STRtree.query applies the predicate as
predicate(input_geom, tree_geom), so to find the polygon CONTAINING a
point we use "intersects" (symmetric, boundary-inclusive). "covers"
would read as point.covers(polygon) and match nothing; "within" would
miss boundary points. "intersects" is the correct one here.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
from shapely import points as shapely_points
from shapely.geometry import shape
from shapely.strtree import STRtree

REPO_ROOT = Path(__file__).resolve().parent.parent
GEOJSON_PATH = REPO_ROOT / "data" / "raw" / "taxi_zones.geojson"

UNKNOWN_ID = 264
CHUNK = 1_000_000


class ZoneMapper:
    """Load once, map many months. Build cost is ~1s (263 polygons)."""

    def __init__(self, geojson_path: Path = GEOJSON_PATH):
        d = json.loads(Path(geojson_path).read_text(encoding="utf-8"))
        polys = []
        ids = []
        for f in d["features"]:
            loc = int(f["properties"]["locationid"])
            polys.append(shape(f["geometry"]))
            ids.append(loc)
        self.ids = np.array(ids, dtype=np.int64)
        self.tree = STRtree(polys)

    def map_points(self, lon: np.ndarray, lat: np.ndarray) -> np.ndarray:
        """lon/lat: float64 arrays, same length. Returns int64 LocationIDs."""
        lon = np.asarray(lon, dtype=np.float64)
        lat = np.asarray(lat, dtype=np.float64)
        out = np.full(lon.shape[0], UNKNOWN_ID, dtype=np.int64)
        valid = np.isfinite(lon) & np.isfinite(lat) & ~((lon == 0) & (lat == 0))
        if not valid.any():
            return out
        idx = np.nonzero(valid)[0]
        for s in range(0, idx.size, CHUNK):
            part = idx[s : s + CHUNK]
            pts = shapely_points(lon[part], lat[part])
            # query returns (input_idx, tree_idx): first row indexes the
            # points, second row indexes the polygons.
            point_idx, tree_idx = self.tree.query(pts, predicate="intersects")
            if tree_idx.size:
                # A boundary point intersects two zones; the smaller id wins.
                np.minimum.at(out, part[point_idx], self.ids[tree_idx])
        return out

    def map_trip_ends(
        self,
        pu_lon: np.ndarray,
        pu_lat: np.ndarray,
        do_lon: np.ndarray,
        do_lat: np.ndarray,
    ) -> tuple[np.ndarray, np.ndarray]:
        """Return (pu_location_id, do_location_id) for a month of trips."""
        return self.map_points(pu_lon, pu_lat), self.map_points(do_lon, do_lat)
