"""Cold runs for all 11 presets: one fresh process per preset.

Each preset runs through engine.composer.run_preset in its own
subprocess (a cold start, nothing warm, no cache), and the run's
own wall time + peak RSS are recorded. This is the Evidence
section's Cold data for the presets — the same numbers the live
server reports for a real run, measured here in isolation.

Usage:
  python -m bench.preset_cold            # all 11, writes bench/results/presets_cold.json
  python -m bench.preset_cold --preset city_speed   # one preset, prints its JSON

Output (bench/results/presets_cold.json):
  { "generated_at": ..., "archive": {"months": N, "total_rows": N},
    "presets": { "<id>": {"title", "kind", "range", "wall_seconds",
      "peak_rss_mb", "rows_scanned", "partitions_selected", "rows_out"} } }
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
OUT = REPO_ROOT / "bench" / "results" / "presets_cold.json"


def _run_one(name: str) -> dict:
    """Run one preset in a fresh subprocess; return its stats."""
    proc = subprocess.run(
        [sys.executable, "-m", "bench.preset_cold", "--preset", name],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=1800,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"preset {name} failed:\n{proc.stderr[-2000:]}")
    return json.loads(proc.stdout.strip().splitlines()[-1])


def _run_preset_in_process(name: str) -> dict:
    from engine import composer
    from engine.spec import PRESETS

    rows, stats = composer.run_preset(name)
    spec = PRESETS[name].get("spec") or {}
    rng = spec.get("range", "all")
    return {
        "title": PRESETS[name]["title"],
        "kind": PRESETS[name].get("kind", "spec"),
        "range": rng if isinstance(rng, list) else rng,
        "wall_seconds": round(float(stats.get("wall_s", 0.0)), 2),
        "peak_rss_mb": round(float(stats.get("peak_rss_mb", 0.0)), 1),
        "rows_scanned": int(stats.get("rows_scanned", 0)),
        "partitions_selected": int(stats.get("partitions_selected", 0)),
        "rows_out": len(rows),
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--preset", default=None)
    args = ap.parse_args()

    if args.preset:
        # Child mode: run one preset, print only its JSON.
        print(json.dumps(_run_preset_in_process(args.preset)))
        return

    from engine.spec import PRESETS

    presets: dict[str, dict] = {}
    for name in PRESETS:
        print(f"cold {name} ...", flush=True)
        presets[name] = _run_one(name)
        p = presets[name]
        print(
            f"  {name}: {p['wall_seconds']}s, peak {p['peak_rss_mb']}MB, "
            f"scanned {p['rows_scanned']:,} rows",
            flush=True,
        )

    from engine import planner

    index = planner.load_index()
    doc = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "archive": {
            "months": len({p["month"] for p in index}),
            "total_rows": sum(p["rows"] for p in index),
        },
        "presets": presets,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(doc, indent=2), encoding="utf-8")
    print(f"wrote {OUT} ({len(presets)} presets)")


if __name__ == "__main__":
    main()
