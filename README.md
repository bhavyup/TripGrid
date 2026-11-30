<p align="center">
  <img src="docs/assets/hero.svg" alt="TripGrid console: 1.86 billion trips, 2 GB memory, zero approximation" width="100%">
</p>

<p align="center">
  <a href="https://github.com/bhavyup/TripGrid/actions/workflows/ci.yml"><img src="https://github.com/bhavyup/TripGrid/actions/workflows/ci.yml/badge.svg?style=for-the-badge" alt="CI"></a>
  <a href="https://github.com/bhavyup/TripGrid/actions/workflows/codeql.yml"><img src="https://github.com/bhavyup/TripGrid/actions/workflows/codeql.yml/badge.svg?style=for-the-badge" alt="CodeQL"></a>
  <img src="https://img.shields.io/badge/Python-3.14-3776AB?style=for-the-badge&logo=python&logoColor=white" alt="Python 3.14">
  <img src="https://img.shields.io/badge/Node.js-22-339933?style=for-the-badge&logo=node.js&logoColor=white" alt="Node.js 22">
  <img src="https://img.shields.io/badge/React-19-61DAFB?style=for-the-badge&logo=react&logoColor=black" alt="React 19">
  <img src="https://img.shields.io/badge/TypeScript-5.8-3178C6?style=for-the-badge&logo=typescript&logoColor=white" alt="TypeScript 5.8">
</p>

TripGrid is an out-of-core analytical engine over the New York City yellow taxi archive. It holds 1.86 billion trips across 213 months, 16 GB of Parquet, and answers questions under a hard 2 GB memory ceiling on a machine where the data does not fit in RAM. It is wrapped in a full-stack product (FastAPI + React) that makes the engineering visible: every answer is checked against DuckDB before it is believed, and where DuckDB is faster, the page says so.

## The contract

- **Storage:** 1,680 Parquet partitions · ZSTD
- **Kernels:** Numba + NumPy · Sparse bincount
- **Parity gate:** 11 / 11 queries verified vs DuckDB
- **Honesty rule:** Where DuckDB wins, the log says so

## Evidence: the 11 presets, three engines, one machine

Measured 29 Nov 2026 on the same machine and the same files (Numba gate, 256K batches). Wall time per engine; every preset's answers matched DuckDB's checksum, so the gate passed for all three engines.

| Preset | TripGrid | DuckDB | pandas | Fastest |
|---|---:|---:|---:|---|
| Did congestion pricing work? | 1.17s | 1.10s | 3.66s | DuckDB |
| The COVID collapse and recovery | 1.59s | 2.93s | 6.28s | TripGrid |
| How fast is the city? | 24.95s | 35.48s | 194.32s | TripGrid |
| The demand clock | 19.89s | 25.26s | 117.18s | TripGrid |
| Busiest routes | 16.95s | 13.81s | 45.06s | DuckDB |
| Tip behaviour | 30.84s | 24.96s | 138.33s | DuckDB |
| Airport pickups, fare and tip by payment | 23.41s | 13.97s | 99.61s | DuckDB |
| Trips per pickup zone, per month | 15.28s | 14.01s | 44.80s | DuckDB |
| Friday-evening Manhattan, top 20 drop-offs | 24.13s | 13.76s | 89.92s | DuckDB |
| Exact fare percentiles per borough | 44.34s | 356.65s | 107.39s | TripGrid |
| The junk audit | 62.83s | 52.99s | 319.27s | DuckDB |

Time: TripGrid wins 4, DuckDB wins 7. Memory: DuckDB wins 6, pandas wins 5, TripGrid wins 0. The parallel engine pays for its speed in RAM, and it never crosses the 2,048 MB ceiling (highest peak: busiest_routes at 1,679 MB). The full method and the per-preset peaks are in [docs/benchmarks.md](docs/benchmarks.md).

## How it works

- **Partition pruning.** The archive is split into 1,680 month-by-borough Parquet files. The planner reads the manifest and opens only the partitions a query can touch.
- **Zero-copy kernels.** Timestamps are read as int64 views, never copied; dimensions are extracted lazily (a query grouped by hour never computes weekday); filters are applied inside `np.bincount` via weights, so no intermediate filtered copy exists.
- **A fused Numba kernel** for the flagship query (`city_speed`): one `@njit(nogil=True)` pass does the filter, the duration math, and the accumulation. It cut city_speed from 34.4s to 24.9s and past DuckDB's 35.5s.
- **Differential verification.** Every preset is also run on DuckDB and pandas over the exact same files. The answers must match DuckDB's checksum, or the gate fails. No fast-but-wrong numbers.

## Architecture

```mermaid
flowchart LR
    subgraph DATA["Data · 16 GB Parquet"]
        A["1,680 partitions<br/>month / borough · ZSTD"]
    end
    subgraph ENGINE["Engine · Python"]
        B["planner<br/>prune by manifest"]
        C["executor<br/>8 workers · 256K batches"]
        D["composer<br/>zero-copy NumPy kernels"]
        E["numba kernel<br/>city_speed only"]
    end
    subgraph VERIFY["Verification"]
        F["DuckDB<br/>reference"]
        G["pandas<br/>baseline"]
    end
    subgraph PRODUCT["Product · FastAPI + React"]
        H["api/app.py<br/>jobs + SSE progress"]
        I["web/<br/>console + evidence"]
    end
    A --> B --> C --> D
    D --> E
    D --> F
    D --> G
    D --> H --> I
```

## Quick start

```bash
git clone https://github.com/bhavyup/TripGrid.git
cd TripGrid

# Python engine + API
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# Web console
cd web && npm ci && cd ..

# Dev server: API on :8000, Vite on :5173
bash tests/run_dev.sh
```

Open http://localhost:5173. The console runs the 11 presets live; Evidence shows the three-engine comparison for every run.

The 16 GB archive is not in this repo. Build it with the ingest pipeline, see [docs/ingest.md](docs/ingest.md). The test suite runs without any data: the 19 synthetic tests run everywhere, and the 29 archive-dependent tests skip cleanly when the archive is absent.

```bash
python -m pytest tests/ -q
```

## Project structure

```
TripGrid/
├── engine/          # query engine: planner, executor, composer, kernels
├── api/             # FastAPI server, jobs, SSE progress
├── bench/           # three-engine runners + the cold gate
├── ingest/          # TLC download, GPS backfill, partition manifest
├── web/             # React + TypeScript console
├── tests/           # pytest suite (48 tests; 19 synthetic, 29 need the archive)
├── docs/            # architecture, guides, decision records
└── .github/         # CI, CodeQL, Dependabot
```

## Documentation

- [Getting started](docs/getting-started.md): setup, dev server, first query
- [Architecture](docs/architecture.md): how the pieces fit
- [Engine](docs/engine.md): planner, executor, composer, kernels, ceiling
- [Ingest](docs/ingest.md): building the 16 GB archive
- [Benchmarks](docs/benchmarks.md): the three-engine gate, method, numbers
- [API](docs/api.md): endpoints, jobs, SSE
- [Deployment](docs/deployment.md): Oracle ARM, Docker, 2 GB cap
- [Decision records](docs/decisions/): why 256K batches, why Numba, why this stack
- [Design](docs/DESIGN.md): the original design document

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). Bug reports and feature requests go through [GitHub Issues](https://github.com/bhavyup/TripGrid/issues). Please read the [Code of Conduct](CODE_OF_CONDUCT.md) first.

## License

MIT. See [LICENSE](LICENSE).

---

<p align="center"><i>Measured, not claimed.</i></p>
