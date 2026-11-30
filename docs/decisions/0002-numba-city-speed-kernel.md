# ADR 0002: Numba kernel for city_speed

- **Status:** Accepted (29 Nov 2026)
- **Date:** 2026-11-29
- **Deciders:** Bhavya Upreti

## Context

`city_speed` ("How fast is the city?") is the heaviest preset: it scans every trip, computes the hour of pickup, applies the sane-trip filter, and accumulates distance and duration per hour. At 256K batches with the NumPy path, it took 34.4s. DuckDB took 35.5s on the same data. TripGrid was barely ahead, and the preset is the one the console leads with.

## Decision

Add one fused Numba kernel, `avg_speed_hour`, in `engine/numba_kernels.py`, compiled with `@njit(nogil=True, cache=True)`, and wire it into `composer._partial` for the exact `city_speed` shape only (hour dimension, avg_speed + trips, sane filter).

## Rationale

The NumPy path walks the batch several times: once for the hour, once for the duration, once for the filter, once for the accumulation. The fused kernel does it in one pass, with no intermediate arrays. It is the single hottest loop in the engine, so it is the one worth compiling.

The kernel is bit-for-bit the same as the NumPy path it replaces: duration is floor((dropoff - pickup) / 1e6) seconds, hour is (pickup_us // 3.6e9) % 24, and every sum accumulates in row order, so the gate checksum is unchanged. That is what makes it safe: the gate would catch any divergence.

Measured (29 Nov 2026, Numba gate):

| Path | city_speed wall | city_speed peak | vs DuckDB 35.5s |
|---|---|---|---|
| NumPy, 256K | 34.4s | 1,493 MB | barely ahead |
| Numba, 256K | 24.9s | 1,428 MB | **clearly ahead** |

## Consequences

- The kernel lives in its own module so the engine imports cleanly when numba is not installed. `HAS_NUMBA` is False and callers fall back to the NumPy path. Nothing else in the engine imports numba directly.
- The kernel is wired only to the exact `city_speed` shape. Other presets use the NumPy path. Adding a Numba kernel for another preset is a separate decision, with its own gate run.
- The compiled kernel is cached (`cache=True`), so the first run after a deploy pays the compile cost and later runs do not.
