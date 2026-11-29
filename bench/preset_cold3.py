"""Cold benchmark: all three engines (TripGrid, DuckDB, pandas) over all
11 presets, each run as a clean subprocess, with a correctness gate
(TripGrid and pandas compared against DuckDB by checksum).

Writes bench/results/presets_cold.json:
{generated_at, archive{months,total_rows},
 presets{id:{title,kind,range,engines{
   tripgrid:{wall_seconds,peak_rss_mb,rows_scanned,partitions_selected,rows_out,checksum},
   duckdb:{...}, pandas:{...}},
   gate_vs_duckdb:{tripgrid:bool, pandas:bool}}}}

A failed engine run is recorded as {status:"failed", error:...} and
does not abort the rest. A failed gate is recorded, not fatal.

Usage: python -m bench.preset_cold3
"""
from __future__ import annotations

import json
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from engine import planner
from engine.spec import PRESETS

REPO_ROOT = Path(__file__).resolve().parent.parent
ENGINES = ["tripgrid", "duckdb", "pandas"]
# strip TripGrid's derived name fields before checksumming so the
# three engines compare on the same keys
STRIP_KEYS = {"pu_zone_name", "do_zone_name", "weekday_name", "sane_trips"}


def _canon_rows(rows):
    out = []
    for r in rows:
        d = {k: v for k, v in r.items() if k not in STRIP_KEYS}
        # TripGrid adds pu_borough/do_borough as extra info when a zone
        # is a dimension; DuckDB/pandas return only the zone code, so
        # drop the extra borough when a zone code is present. When
        # pu_borough IS the dimension (tip_behaviour, fare_percentiles)
        # there is no zone code, so it stays.
        if "pu_zone" in d or "do_zone" in d:
            d.pop("pu_borough", None)
            d.pop("do_borough", None)
        out.append(d)
    return out


def _checksum(rows):
    from bench.preset_runners import _checksum as _cs

    return _cs(_canon_rows(rows))


def _run_tripgrid(preset_name: str) -> dict:
    """Run TripGrid in-process (it already manages its own pool) but
    in a fresh subprocess so the peak-RSS reading is clean."""
    code = (
        "import json, time\n"
        "from engine import composer\n"
        "from engine.measure import PeakSampler\n"
        f"rows, stats = composer.run_preset({preset_name!r})\n"
        "print(json.dumps({'rows': rows, 'stats': stats}))\n"
    )
    # run_preset returns (rows, stats); stats has wall_s, peak_rss_mb,
    # rows_scanned, partitions_selected. Re-run under PeakSampler for a
    # clean peak is not possible in-process (the pool already ran), so
    # use the stats' own peak_rss_mb.
    proc = subprocess.run(
        [sys.executable, "-c", code],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=1800,
    )
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr[-2000:])
    data = json.loads(proc.stdout.strip().splitlines()[-1])
    rows, stats = data["rows"], data["stats"]
    return {
        "wall_seconds": round(float(stats.get("wall_s", 0.0)), 3),
        "peak_rss_mb": round(float(stats.get("peak_rss_mb", 0.0)), 1),
        "rows_out": len(rows),
        "rows_scanned": int(stats.get("rows_scanned", 0)),
        "partitions_selected": int(stats.get("partitions_selected", 0)),
        "checksum": _checksum(rows),
    }


def _run_other(engine: str, preset_name: str) -> dict:
    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "bench.preset_runners",
            "--engine",
            engine,
            "--preset",
            preset_name,
        ],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=1800,
    )
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr[-2000:])
    d = json.loads(proc.stdout.strip().splitlines()[-1])
    return {
        "wall_seconds": d["wall_seconds"],
        "peak_rss_mb": d["peak_rss_mb"],
        "rows_out": d["rows_out"],
        "rows_scanned": d["rows_scanned"],
        "partitions_selected": d["partitions_selected"],
        "checksum": d["checksum"],
    }


def main() -> int:
    archive_months = sorted({p["month"] for p in planner.load_index()})
    total_rows = sum(p.get("rows", 0) for p in planner.load_index())
    out = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "archive": {"months": len(archive_months), "total_rows": total_rows},
        "presets": {},
    }
    for name in PRESETS:
        preset = PRESETS[name]
        rng = preset.get("spec", {}).get("range", "all")
        if preset.get("kind") == "audit":
            rng = "all"
        entry = {
            "title": preset["title"],
            "kind": preset.get("kind", "spec"),
            "range": rng,
            "engines": {},
            "gate_vs_duckdb": {},
        }
        print(f"cold {name} ...", flush=True)
        for engine in ENGINES:
            try:
                if engine == "tripgrid":
                    res = _run_tripgrid(name)
                else:
                    res = _run_other(engine, name)
                entry["engines"][engine] = res
                print(
                    f"  {engine}: {res['wall_seconds']}s, peak {res['peak_rss_mb']}MB, "
                    f"scanned {res['rows_scanned']:,}, out {res['rows_out']}",
                    flush=True,
                )
            except Exception as exc:  # noqa: BLE001 - record, don't abort
                entry["engines"][engine] = {"status": "failed", "error": str(exc)[:500]}
                print(f"  {engine}: FAILED: {exc}", flush=True)
        # gate: every engine's checksum vs duckdb's
        ref = entry["engines"].get("duckdb", {})
        ref_cs = ref.get("checksum")
        for engine in ("tripgrid", "pandas"):
            got = entry["engines"].get(engine, {}).get("checksum")
            entry["gate_vs_duckdb"][engine] = bool(ref_cs and got and got == ref_cs)
        print(f"  gate: {entry['gate_vs_duckdb']}", flush=True)
        out["presets"][name] = entry
    out_dir = REPO_ROOT / "bench" / "results"
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "presets_cold.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(f"wrote {out_dir / 'presets_cold.json'} ({len(out['presets'])} presets)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
