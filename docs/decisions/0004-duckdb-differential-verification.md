# ADR 0004: Differential verification against DuckDB

- **Status:** Accepted (21 Nov 2026)
- **Date:** 2026-11-21
- **Deciders:** Bhavya Upreti

## Context

TripGrid is a query engine. A fast engine that returns wrong answers is worse than a slow one, because the wrongness is invisible. The engine needed a way to prove its answers, not just assert them.

## Decision

Every preset is also run on DuckDB (as the reference) and pandas (as the baseline), over the exact same files on the exact same machine, and TripGrid's answers must match DuckDB's checksum, or the gate fails. This is differential testing, the way real query engines are tested.

The gate runner is `bench/preset_cold3.py`. It runs all 11 presets on all three engines, each as a clean subprocess, and writes `bench/results/presets_cold.json` with per-engine wall time, peak RSS, rows scanned, partitions selected, rows out, checksum, and `gate_vs_duckdb`.

## Rationale

DuckDB is the right reference: it is a correct, general-purpose analytical engine over the same Parquet files, and it is not in the engine path (it never answers a TripGrid query, it only checks one). Pandas is the baseline a naive implementation would use, so beating it is the minimum bar, not the goal.

The checksum canonicalises rows before hashing (strips derived name fields, drops borough names when a zone code is present, rounds floats to 4dp, sorts rows), so the three engines compare on the same keys even though they format their output differently.

## Consequences

- No number goes in the README or the CV that was not measured on this machine and passed the gate. The gate is the mechanism that enforces that rule.
- Where DuckDB wins, the README says so. The honesty rule is a consequence of this decision: if the gate shows DuckDB faster on 7 of 11 presets, the page reports 7, not 0.
- A failed engine run is recorded, not fatal, so one broken preset does not hide the other ten. A failed gate is recorded, not fatal, so the numbers are always visible even when they are bad.
- The gate is a cold run (fresh subprocess per engine per preset), so no warm cache or leftover state inflates a number.
