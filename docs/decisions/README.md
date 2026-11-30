# Decision records

Architectural decisions for TripGrid, in the order they were made. Each record states the context, the decision, the rationale with measured numbers, and the consequences. A decision is accepted when it is recorded here and the gate still passes.

| # | Decision | Date | Status |
|---|---|---|---|
| [0001](0001-256k-batch-size.md) | 256K-row batches | 2026-11-29 | Accepted |
| [0002](0002-numba-city-speed-kernel.md) | Numba kernel for city_speed | 2026-11-29 | Accepted |
| [0003](0003-zero-copy-kernels.md) | Zero-copy NumPy kernels | 2026-11-28 | Accepted |
| [0004](0004-duckdb-differential-verification.md) | Differential verification against DuckDB | 2026-11-21 | Accepted |
| [0005](0005-exact-percentiles.md) | Exact fare percentiles (sparse bincount hybrid) | 2026-11-21 | Accepted |

## How to add one

Copy the template below, number it with the next free number, and fill in the measured numbers. A decision without numbers is a preference, not a record.

```markdown
# ADR NNNN: Title

- **Status:** Proposed | Accepted | Superseded
- **Date:** YYYY-MM-DD
- **Deciders:** Bhavya Upreti

## Context
## Decision
## Rationale
## Consequences
```

Superseded records stay in the folder with their status changed, so the history is visible. Do not delete them.
