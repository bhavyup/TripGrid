"""Numba-compiled kernels for the hottest per-batch loops.

Kept in its own module so the engine imports cleanly when numba
is not installed: HAS_NUMBA is False and callers fall back to the
NumPy path. Nothing else in the engine imports numba directly.
"""
from __future__ import annotations

import numpy as np

try:
    from numba import njit

    HAS_NUMBA = True
except ImportError:  # numba not installed: NumPy path stays the default
    njit = None  # type: ignore[assignment]
    HAS_NUMBA = False

if HAS_NUMBA:
    from engine.spec import (
        SANE_DIST_MAX_MI,
        SANE_DIST_MIN_MI,
        SANE_DUR_MAX_S,
        SANE_DUR_MIN_S,
    )

    @njit(nogil=True, cache=True)
    def avg_speed_hour(pickup_us, dropoff_us, dist, count, sane_count, sane_dist, sane_dur):
        """Fused city_speed batch: hour, sane filter, duration, accumulate.

        One pass over the batch, no intermediate arrays. count[h] is
        every trip; the sane_* accumulators only count sane trips
        (duration 60..14400 s and distance 0.1..200 mi).

        Bit-for-bit the same as the NumPy path it replaces:
        duration is floor((dropoff - pickup) / 1e6) seconds, hour is
        (pickup_us // 3.6e9) % 24, and every sum accumulates in row
        order, so the gate checksum is unchanged.
        """
        for i in range(pickup_us.shape[0]):
            h = (pickup_us[i] // 3600000000) % 24
            count[h] += 1
            dur_s = (dropoff_us[i] - pickup_us[i]) // 1000000
            d = dist[i]
            if (
                dur_s >= SANE_DUR_MIN_S
                and dur_s <= SANE_DUR_MAX_S
                and d >= SANE_DIST_MIN_MI
                and d <= SANE_DIST_MAX_MI
            ):
                sane_count[h] += 1
                sane_dist[h] += d
                sane_dur[h] += float(dur_s)
