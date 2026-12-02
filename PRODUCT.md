# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

Primary user: **undecided**. The user did not confirm a single primary audience. Repository evidence suggests two audiences without confirming them as exhaustive:

- Data / analytics engineers running exact analytical queries over billion-row datasets on memory-constrained hardware.
- Reviewers / recruiters evaluating engineering quality; `docs/DESIGN.md` notes database engineers, backend/full-stack and data/ML tracks, and a full-stack layer that makes invisible engineering visible.

Open decision: whether to serve both audiences or pick one primary. Do not invent other audiences.

## Product Purpose

TripGrid is an out-of-core analytical query engine over NYC TLC Yellow Taxi trip records. It runs analytical queries when data does not fit in RAM under a hard configured memory ceiling (default 2 GB), producing results that are provably correct, wrapped in a thin full-stack product (FastAPI + React/TypeScript) that makes the engineering visible.

Success means: correct results under the memory ceiling; every benchmark result verified against DuckDB (bit-for-bit / `np.isclose` tolerance); no fast-but-wrong output; throughput and peak RSS measured, not claimed; and no invented benchmarks, customers, testimonials, pricing, licensing, or deployment claims. Confirmed by user.

## Positioning

The mechanism a neighboring product could not truthfully copy: a hard memory ceiling that is never crossed combined with exact results and measured speed. Specifically: configured RAM budget (default 2 GB, measured across the entire process tree); chunking, partition pruning, and scheduling instead of loading everything; manifest partition pruning; zero-copy NumPy/Numba kernels; exact sparse cent-histogram percentiles; and a differential DuckDB parity gate. Confirmed by user.

## Operating Context

- Local checkout; Python virtualenv; `pip install -r requirements.txt`; `cd web && npm ci`.
- Launch API on `:8000` + Vite UI on `:5173` via `bash tests/run_dev.sh`.
- Run `python -m pytest tests/ -q`; 19 synthetic tests run everywhere; 29 archive tests skip when data is absent.
- Source data: NYC TLC monthly Parquet, public domain; schema drift normalized; quarantine garbage rows; manifest rebuilt after ingest (`python -m ingest.manifest`).
- Full archive is gitignored: 16 GB on disk; reported 213 months (2009-01 to 2026-09), 1,860,520,505 trips, 1,680 partitions; build via `docs/ingest.md`. Local `data/partitioned`, `data/partitioned_v1`, `data/raw`, `data/quarantine` exist in this checkout.
- FastAPI async query jobs; progress streamed via SSE; result caching; REST query spec. React 19 + TypeScript console: query builder, partition-pruning visualiser, live RSS/latency, benchmark comparison.
- Docs in `docs/`; ADRs in `docs/decisions/`; benchmarks in `docs/benchmarks.md` and `bench/results/`; CI/CD in `.github/`.

## Capabilities and Constraints

Confirmed / repository-evidenced; not separately re-approved unless noted:

- Out-of-core chunked execution; configured hard RAM budget default 2 GB, never crossed; measured across process tree. Confirmed constraint.
- Exactness: no approximation; output must match DuckDB within float tolerance (`np.isclose`) / bit-for-bit; no fast-but-wrong. Confirmed constraint.
- Throughput measured not claimed; rows/sec and peak RSS recorded per query per engine on identical hardware/data; no invented evidence. Confirmed constraint.
- Partitioned Parquet layout by pickup month × borough; manifest per-partition row counts + min/max; partition pruning; quarantine; schema normalization.
- 256K-row batches (`POOL_BATCH_ROWS = 262_144`); 8 worker threads; Numba `@njit(nogil=True)` with NumPy fallback, bit-for-bit same; zero-copy int64 views; weighted `np.bincount`; exact sparse percentiles. Repository evidence.
- Stack: Python 3.14; NumPy; Numba; FastAPI + SSE; React 19; TypeScript 5.8; Vite 6; pytest. Existing codebase; not a greenfield choice.
- Product name **TripGrid**; web app `tripgrid-web`; command deck / console. MIT license. Repository evidence.
- Source is NYC TLC public-domain data; 16 GB archive not committed; no committed 16 GB dataset in repo. 
- Not known / undecided: primary user (above); success metrics beyond correctness + measured speed; accessibility requirement beyond web defaults; deployment target beyond docs (`docs/deployment.md`, Docker `--memory=2g`, Oracle ARM); visual world details (see existing `docs/DESIGN.md`; not recorded here).
- Do not fabricate testimonials, customers, benchmarks, pricing, licensing, or deployment claims.

## Brand Commitments

- Name: **TripGrid**. Tagline/repo description: "Out-of-core analytical query engine over 17 years of NYC Yellow Taxi data." Working name in `docs/DESIGN.md`; rename noted but not requested.
- License: MIT (`LICENSE`).
- Confirmed voice/style claims in repo: "measured, not claimed"; "honesty rule"; no fast-but-wrong; production-grade; engine-first; thin shell. Exact visual world is existing `docs/DESIGN.md`; not re-opened here.
- Assets on hand: `docs/assets/hero.svg`, `docs/assets/scoreboard.svg`, `docs/assets/stats.svg`; README hero/scoreboard; no invented logos. 
- No user-supplied binding visual constraints recorded during init. (Any binding visual constraint would be recorded without expanding it; none given.)

## Evidence on Hand

- `README.md`: product summary, quick start, 11-preset cold gate matrix, peak RSS, repo map, ADR links. (Note: there is a `README.md.bak-*` backup file; not authority.)
- `docs/DESIGN.md`: incumbent visual/design + product notes; **not** modified by init. Impeccable reported stale references in this file (e.g. `bench/results/` / `tests/` names); not repaired here.
- `docs/architecture.md`, `docs/engine.md`, `docs/ingest.md`, `docs/api.md`, `docs/benchmarks.md`, `docs/deployment.md`, `docs/getting-started.md`.
- `docs/decisions/`: ADR-0001 256K batches; ADR-0002 Numba city_speed; ADR-0003 zero-copy kernels; ADR-0004 DuckDB differential verification; ADR-0005 exact percentiles.
- `CHANGELOG.md`; `CONTRIBUTING.md`; `CODE_OF_CONDUCT.md`; `SECURITY.md`; `LICENSE`.
- `bench/results/` (local generated; gitignored, not committed): `baseline_2024-01.json`, `presets_cold.json`, `suite_2024.json`, `suite_2025.json`. Benchmarks measured on identical hardware; not invented.
- `tests/`: pytest suite; `tests/run_dev.sh`, `tests/run_build_web.sh`, `tests/stop_server.sh`.
- `web/dist/` build output; `web/src` React app; `docs/assets/`.
- Data on hand in checkout: `data/partitioned`, `data/partitioned_v1`, `data/raw`, `data/quarantine`. Full 16 GB archive not committed.
- Absences future work must not fabricate: no testimonials, no customers, no pricing, no licensing claims beyond MIT, no production deployment claims beyond docs, no invented benchmark numbers.

## Product Principles

1. **Correctness first.** No result ships without DuckDB parity; no fast-but-wrong. Exactness over speed.
2. **Hard memory ceiling.** Never cross the configured RAM budget; chunk, prune, and schedule instead of loading everything. Measured across the whole process tree.
3. **Measured, not claimed.** Record wall time, rows/sec, peak RSS on identical hardware and data; no invented evidence; "measured on real hardware, never claimed."
4. **Out-of-core by design.** Data need not fit in RAM; manifest partition pruning + bounded batches keep memory bounded.
5. **Engine first; thin shell.** Validate engine correctness before UI; full-stack layer makes engineering visible, not a BI replacement.
