# ADR 0005: Exact fare percentiles (sparse bincount hybrid)

- **Status:** Accepted (21 Nov 2026)
- **Date:** 2026-11-21
- **Deciders:** Bhavya Upreti

## Context

`fare_percentiles` ("Exact fare percentiles per borough") needs exact percentiles over 40M+ rows. An exact percentile cannot sort the data in memory, and a sketch (t-digest, DDSketch) is approximate, so both were rejected. Munro-Paterson says no one-pass exact method with tiny memory exists for arbitrary data. The design had to exploit the structure of money instead.

Three designs were considered and rejected:

- **The sketch.** Approximate, breaks the uniform DuckDB gate.
- **The pure two-pass partition.** Exact but slow (two full scans).
- **The dense cent-bucket array sized to the max fare seen.** One dirty $999,999 row would demand ~100M counters, about 800 MB per distance bucket. A production failure mode caught in design review.

## Decision

The locked hybrid design in `engine/percentile.py`, per chunk of fares:

1. Convert dollars to cents (x100). Fares that are exact cents in the normal range $0-$1,000 take the fast path: `np.bincount` over 100,001 counters (~800 KB, sized by the **cap**, never by the largest fare seen).
2. Everything else (negative fares, fares over $1,000, fares that are not an exact number of cents) goes through `np.unique` and is kept exactly, at its exact value.
3. Both parts merge into one small sparse table of (fare, count) pairs, sorted by fare. On TLC data a whole month has only ~9k-12k distinct fares, so the table stays tiny.

Chunk tables merge by adding counts for equal fares, so the final table is exactly the table a single pass over all rows would build. Percentiles are read off it with DuckDB's `quantile_cont` rule: `idx = p * (N - 1)`, linearly interpolating between the two neighbouring order statistics, including when they are different fare values.

**Fallback:** if a bucket's distinct fares ever exploded past ~2M, the sparse table would grow too big. The fallback is radix selection (`kernels.select_kth_int64` on int64 cents), synthetically tested, not a hot path. Measured TLC distinct counts (~12k/month) are two orders of magnitude below the trigger.

## Rationale

The design is exact (nothing is dropped or approximated), bounded (the fast-path array is sized by the cap, not by the data), and fast (one linear pass for 99.99% of rows). The `quantile_cont` interpolation is mandatory: DuckDB does not return the value where the cumulative count crosses p*N (that is a discrete quantile and fails the gate on boundary cases). It interpolates between the two neighbouring order statistics, so the walker must do the same.

Measured (29 Nov 2026, Numba gate): `fare_percentiles` took 44.34s for TripGrid, 356.65s for DuckDB, 107.39s for pandas. The engine's design (counting fares instead of sorting them) beats the general-purpose engine by an order of magnitude on this preset.

## Consequences

- The percentile kernel is exact by construction. Any change to it needs a gate run against DuckDB, because the gate is the only thing that catches a boundary error in the interpolation.
- The radix fallback is tested synthetically (with `np.random.uniform` floats that force the fallback path), because it will never trigger naturally on TLC data.
- Never bucket by the top byte of raw float64: IEEE-754 sign-magnitude means negative floats sort backwards. Radix operates on int64 cents; if a raw-float path is ever used, first map float64 to order-preserving uint64 (flip the sign bit for positives, flip all bits for negatives).
