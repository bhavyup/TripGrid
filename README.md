<p align="center">
  <img src="docs/assets/hero.svg" alt="TripGrid Command Deck: 1.86 billion trips, 2 GB memory ceiling, zero approximation" width="100%">
</p>

<p align="center">
  <a href="https://github.com/bhavyup/TripGrid/actions/workflows/ci.yml"><img src="https://img.shields.io/github/actions/workflow/status/bhavyup/TripGrid/ci.yml?style=flat-square&label=CI&color=22C55E&labelColor=12100E" alt="CI"></a>
  <a href="https://github.com/bhavyup/TripGrid/actions/workflows/codeql.yml"><img src="https://img.shields.io/github/actions/workflow/status/bhavyup/TripGrid/codeql.yml?style=flat-square&label=CodeQL&color=22C55E&labelColor=12100E" alt="CodeQL"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-F5A623?style=flat-square&labelColor=12100E" alt="License: MIT"></a>
  <img src="https://img.shields.io/badge/Python-3.14-3776AB?style=flat-square&logo=python&logoColor=white&labelColor=12100E" alt="Python 3.14">
  <img src="https://img.shields.io/badge/Numba-0.68-00A3E0?style=flat-square&labelColor=12100E" alt="Numba 0.68">
  <img src="https://img.shields.io/badge/FastAPI-SSE-009688?style=flat-square&logo=fastapi&logoColor=white&labelColor=12100E" alt="FastAPI">
  <img src="https://img.shields.io/badge/React_19-TypeScript_5.8-61DAFB?style=flat-square&logo=react&logoColor=black&labelColor=12100E" alt="React 19 + TypeScript 5.8">
</p>

<p align="center">
  <b>Out-of-core analytical query engine over 17 years of NYC Yellow Taxi data.</b><br>
  Scans 1.86 billion rows under a hard <code>2,048 MB</code> RAM ceiling and verifies every result bit-for-bit against DuckDB.
</p>

---

### Benchmark Telemetry

<p align="center">
  <img src="docs/assets/scoreboard.svg" alt="TripGrid vs DuckDB vs pandas benchmark telemetry and optimization progression" width="100%">
</p>

<details>
<summary><b>Inspect full 11-preset cold gate matrix (TripGrid vs DuckDB vs pandas)</b></summary>
<br>

Measured 29 Nov 2026 on identical hardware and Parquet partitions (`256K` L3-sized batches, Numba kernel enabled). Every engine must match DuckDB's checksum within floating-point tolerance or the gate fails. Peak RSS across all 11 presets capped at `1,679 MB` (`busiest_routes`).

| Preset | TripGrid | DuckDB | pandas | Winner |
| :--- | ---: | ---: | ---: | :--- |
| **Exact fare percentiles per borough** | **44.34s** | 356.65s | 107.39s | **TripGrid (8.0x)** |
| **How fast is the city? (`city_speed`)** | **24.95s** | 35.48s | 194.32s | **TripGrid (1.4x)** |
| **The demand clock (hour x weekday)** | **19.89s** | 25.26s | 117.18s | **TripGrid (1.3x)** |
| **The COVID collapse and recovery** | **1.59s** | 2.93s | 6.28s | **TripGrid (1.8x)** |
| Did congestion pricing work? | 1.17s | **1.10s** | 3.66s | DuckDB |
| Busiest routes (pickup -> drop-off) | 16.95s | **13.81s** | 45.06s | DuckDB |
| Trips per pickup zone, per month | 15.28s | **14.01s** | 44.80s | DuckDB |
| Airport pickups, fare & tip by payment | 23.41s | **13.97s** | 99.61s | DuckDB |
| Friday-evening Manhattan, top 20 drop-offs | 24.13s | **13.76s** | 89.92s | DuckDB |
| Tip behaviour (card vs cash) | 30.84s | **24.96s** | 138.33s | DuckDB |
| The junk audit (outlier & zero-mile scan) | 62.83s | **52.99s** | 319.27s | DuckDB |

</details>

---

### Engine Architecture

<table>
  <tr>
    <td width="50%" valign="top">
      <h4>01 · Manifest Partition Pruning</h4>
      <code>1,680 ZSTD files</code> · <code>month x borough</code><br><br>
      The planner inspects per-partition row counts and min/max metadata before touching disk, skipping non-matching months and boroughs entirely.
    </td>
    <td width="50%" valign="top">
      <h4>02 · Zero-Copy NumPy Kernels</h4>
      <code>.view("int64")</code> · <code>256K batches</code> · <code>np.bincount</code><br><br>
      Timestamps cast in O(1) without allocation, dimensions extract lazily, and filters apply via weighted <code>bincount</code> passes so filtered array copies never materialize.
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <h4>03 · Fused Numba Execution</h4>
      <code>@njit(nogil=True)</code> · <code>8 worker threads</code><br><br>
      <code>city_speed</code> fuses validity checks, duration math, and accumulation into one GIL-free machine-code pass, cutting runtime from <code>46.7s</code> to <code>24.95s</code>.
    </td>
    <td width="50%" valign="top">
      <h4>04 · Exact Sparse Percentiles &amp; Parity Gate</h4>
      <code>O(N) cent histogram</code> · <code>DuckDB oracle</code><br><br>
      Fares count into sparse cent histograms with <code>quantile_cont</code> interpolation, beating DuckDB by 8x on Q4 while every query passes a strict checksum gate.
    </td>
  </tr>
</table>

```mermaid
%%{init: {'theme': 'base', 'themeVariables': {'background': '#0B0A09', 'primaryColor': '#171411', 'primaryTextColor': '#F4EFE6', 'primaryBorderColor': '#F5A623', 'lineColor': '#8E8579', 'secondaryColor': '#12100E', 'tertiaryColor': '#12100E'}}}%%
flowchart LR
    A[("16 GB Archive<br/>1,680 ZSTD Partitions")] --> B["Manifest Planner<br/>Prune by Date & Borough"]
    B --> C["ThreadPool Executor<br/>8 Workers · 256K Batches"]
    C --> D["NumPy / Numba Kernels<br/>Zero-Copy · Sparse Bincount"]
    D --> E{"DuckDB Parity Gate<br/>Checksum Match"}
    E -->|Verified| F["FastAPI + SSE<br/>128 MB LRU Cache"]
    F --> G["React 19 Console<br/>Live Scan & Evidence"]
```

---

### Run Locally & Repo Layout

<table>
  <tr>
    <td width="54%" valign="top">

**Quick Start**

```bash
git clone [https://github.com/bhavyup/TripGrid.git](https://github.com/bhavyup/TripGrid.git)
cd TripGrid

# 1. Engine & FastAPI backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# 2. React + TypeScript console
cd web && npm ci && cd ..

# 3. Launch API (:8000) + Vite UI (:5173)
bash tests/run_dev.sh
```

> **Note:** The 16 GB Parquet archive is gitignored (build it via [docs/ingest.md](docs/ingest.md)). Run `python -m pytest tests/ -q` anywhere: 19 synthetic unit tests execute immediately and 29 archive tests skip cleanly when data is absent.

</td>
    <td width="46%" valign="top">

**Repository Map**

```text
TripGrid/
├── engine/      # planner, executor, kernels, numba
├── api/         # FastAPI server, SSE, 128 MB cache
├── bench/       # 3-engine harness & cold gate runner
├── ingest/      # TLC fetch, GPS backfill, manifest
├── web/         # React 19 + TS live scan console
├── tests/       # 48 pytest checks (19 synthetic)
├── docs/        # architecture, API, 5 ADRs
└── .github/     # CI, CodeQL, Dependabot
```

</td>
  </tr>
</table>

---

### Engineering Docs & ADRs

| Guide | Scope | Decision Record | Measured Outcome |
| :--- | :--- | :--- | :--- |
| [Architecture](docs/architecture.md) | Layers, SSE flow, 2 GB ceiling, cache | [ADR-0001](docs/decisions/0001-256k-batches.md) | `256K` L3 batches vs `1M` OOM (`2,160 MB`) |
| [Engine Internals](docs/engine.md) | Planner, composer, Numba, sparse percentiles | [ADR-0002](docs/decisions/0002-numba-city-speed.md) | `@njit(nogil=True)` cuts `city_speed` to `24.95s` |
| [Benchmarks](docs/benchmarks.md) | Three-engine gate & checksum methodology | [ADR-0003](docs/decisions/0003-zero-copy-kernels.md) | `.view('int64')` drops `46.7s` to `34.4s` |
| [Ingest Pipeline](docs/ingest.md) | Schema normalization, 2009 GPS backfill | [ADR-0004](docs/decisions/0004-duckdb-differential-verification.md) | Differential parity gate against DuckDB |
| [API & Deploy](docs/deployment.md) | 15 endpoints, Oracle ARM, Docker `--memory=2g` | [ADR-0005](docs/decisions/0005-exact-percentiles.md) | Sparse cent histograms beat DuckDB by 8x |

---

<p align="center">
  <a href="docs/getting-started.md">Getting Started</a> ·
  <a href="docs/api.md">API Reference</a> ·
  <a href="CONTRIBUTING.md">Contributing</a> ·
  <a href="SECURITY.md">Security</a> ·
  <a href="LICENSE">MIT License</a><br><br>
  <sub>Measured on real hardware, never claimed.</sub>
</p>