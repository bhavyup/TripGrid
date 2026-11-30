# Changelog

All notable changes to TripGrid are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/). There are no
versioned releases yet; entries are grouped by date until the first tag.

## [Unreleased]

### Added

- Production documentation in `docs/` (guides, architecture, engine, ingest,
  benchmarks, API, deployment) and five decision records in `docs/decisions/`.
- GitHub community files: LICENSE (MIT), CONTRIBUTING, Code of Conduct,
  SECURITY, CODEOWNERS, PR and issue templates, and this changelog.

## 2026-11-30

### Added

- README rebuilt as a UI, not a document: a stat strip SVG, a scoreboard SVG
  with time and memory wins as split bars, the full 11-preset table inside a
  collapsible block, How it works as a 2x2 card grid, and docs as a link grid.
- CI/CD: GitHub Actions CI (Python 3.14 pytest + Node 22 build), CodeQL for
  Python and JavaScript/TypeScript, and Dependabot for pip, npm, and
  GitHub Actions.
- `requirements.txt` now declares `numba` (it was installed but undeclared).

### Fixed

- CI Python job: the 29 archive-dependent tests now skip cleanly when the
  16 GB archive is absent, instead of failing with `FileNotFoundError`.
  The 19 synthetic tests run everywhere.
- Web production build: restored `node_modules` (framer-motion and the
  Rollup native binary were missing) and fixed `tests/run_build_web.sh`
  line endings (CRLF to LF).
- Hero kernels row now reads "Numba + NumPy, Sparse bincount".

### Changed

- README hero redesigned as a living console UI: window chrome with a
  pulsing LIVE dot, an 11/11 gates pill, a System Contract ledger, and a
  live scan panel with a 16x4 partition grid lighting up in a wave.
- Badges switched to the `for-the-badge` style. The license badge was
  removed until a LICENSE file landed.

## 2026-11-29

### Added

- Fused Numba kernel (`avg_speed_hour`) for `city_speed`, with a NumPy
  fallback when numba is not installed. Bit-for-bit the same as the NumPy
  path, so the gate checksum is unchanged.

### Changed

- Batch size set to 256K rows (`POOL_BATCH_ROWS = 262_144`). At 1M rows,
  `city_speed` peaked at 2,160 MB and breached the 2,048 MB ceiling.
  At 256K, the full gate passes with roughly 550 MB of headroom.

### Measured

- Numba gate, all 11 presets, three engines, same machine and files.
  Time wins: TripGrid 4, DuckDB 7. Memory wins: DuckDB 6, pandas 5,
  TripGrid 0. Highest peak: busiest_routes at 1,679 MB.
  `city_speed`: TripGrid 24.9s (was 34.4s NumPy), DuckDB 35.5s,
  pandas 194.3s. `fare_percentiles`: TripGrid 44.3s, DuckDB 356.7s.

## 2026-11-28

### Added

- System Contract ledger in the console hero (Storage, Kernels, Parity
  gate, Honesty rule), with an amber left border.

### Changed

- Zero-copy engine: timestamps as int64 views, lazy dimension extraction,
  and the filter inside `np.bincount` via weights. No intermediate filtered
  copy exists in the hot path. `city_speed` went from 46.7s to 34.4s.

## 2026-11-27

### Added

- Full archive: 213 months (2009-01 to 2026-09), 1,860,520,505 trips,
  16 GB on disk, 1,680 partitions. The partition index is rebuilt after
  every ingest (`python -m ingest.manifest`).

### Changed

- 256K batch size approved after the 1M cold gate failed on `city_speed`
  (2,160 MB peak). The full gate re-ran with a one-hour timeout.
