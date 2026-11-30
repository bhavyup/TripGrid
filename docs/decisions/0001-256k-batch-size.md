# ADR 0001: 256K-row batches

- **Status:** Accepted (29 Nov 2026)
- **Date:** 2026-11-29
- **Deciders:** Bhavya Upreti

## Context

The executor streams partitions in batches through an 8-worker pool (`POOL_BATCH_ROWS` in `engine/executor.py`). The batch size sets how much data each worker holds at once, and therefore the peak memory of a run. The ceiling is hard: 2,048 MB, enforced by `PeakSampler` and `CeilingExceeded`.

The batch size was 1M rows. At 1M, the cold gate failed: `city_speed` peaked at 2,160 MB and breached the ceiling. The per-row speed was good, but the run was not allowed to finish.

## Decision

Set `POOL_BATCH_ROWS = 262_144` (256K rows per batch).

## Rationale

The 1M failure was a cache spill, not a data problem. 8 threads x 1M rows means each worker holds a batch too large for the CPU caches, so the working set spills to main memory and the peak balloons. At 256K, the batches fit the caches better, the peak drops, and the per-row cost barely changes.

Measured on the same machine and the same files (29 Nov 2026, Numba gate):

| Batch size | city_speed wall | city_speed peak | Gate |
|---|---|---|---|
| 1M | (faster per row) | 2,160 MB | **FAIL** (ceiling breach) |
| 256K | 24.9s | 1,428 MB | **PASS** |

At 256K, the busiest preset (`busiest_routes`) peaked at 1,679 MB, leaving roughly 550 MB of headroom under the ceiling. The 256K gate passed all 11 presets.

## Consequences

- The ceiling is never breached by batch size alone. A future regression in batch sizing would show up as a gate failure, not a silent OOM.
- Batch size is a tuning knob, not a free speedup. Raising it again needs a full gate run, not a single-preset timing.
- The speedups that made the gate pass came from the zero-copy fixes and the Numba kernel, not from the batch size. Do not credit the batch size for them.
