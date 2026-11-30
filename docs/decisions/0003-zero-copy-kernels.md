# ADR 0003: Zero-copy NumPy kernels

- **Status:** Accepted (28 Nov 2026)
- **Date:** 2026-11-28
- **Deciders:** Bhavya Upreti

## Context

Before this change, the composer copied data at every step: timestamps were converted to int64 with `astype` (a copy), dimensions were extracted eagerly for every column the spec mentioned, and the filter produced a boolean mask and then a filtered copy of the values (`v[idx]`) before the group-by. On 40M-row scans, those copies dominated the runtime and the memory peak.

## Decision

Three zero-copy techniques, all in `engine/composer.py` and `engine/kernels.py`:

1. **Timestamps as views.** `datetime64[us]` already stores int64 microseconds, so `_micros_since_epoch` reads it with `.view("int64")`, no allocation, no copy. Any other unit falls back to a converting `astype` (rare).
2. **Lazy dimension extraction.** The composer extracts only the dimensions the spec actually needs, and only when it needs them. An unused column is never materialised.
3. **Mask inside bincount.** The filter runs inside `np.bincount` via weights, so no intermediate filtered copy exists. There is no `v[idx]` copy anywhere in the hot path.

## Rationale

The copies were pure overhead: they allocated memory, touched the caches, and added nothing to the answer. Removing them is the cheapest speedup available, because it costs no correctness (the values are identical, just not copied) and no new dependency.

Measured on the same machine (Nov 2026):

| Change | city_speed wall |
|---|---|
| Before (copies) | 46.7s |
| After (zero-copy) | 34.4s |

The 256K batch size and the Numba kernel came after this change and are separate decisions. The speedups here came from removing copies, not from tuning.

## Consequences

- The engine's hot paths never allocate a filtered copy. Any new kernel that introduces one needs a reason and a gate run.
- The `.view("int64")` trick depends on the storage layer producing `datetime64[us]`. If a layout ever produces a different unit, the fallback `astype` path handles it, at the cost of a copy.
- Lazy extraction means the composer's column list is the spec's actual dimensions, not a fixed set. A spec that asks for a column the layout does not store raises `KeyError` at that file, loudly, rather than silently returning nulls.
