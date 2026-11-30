## What this PR does

<!-- One or two sentences. What changes, and why. -->

## Type of change

- [ ] Bug fix
- [ ] New feature
- [ ] Engine change (planner, executor, composer, kernels, percentile)
- [ ] API change
- [ ] Web console change
- [ ] Docs only
- [ ] CI / tooling

## How it was tested

<!-- What you ran. Paste the command and the result. -->

- [ ] `python -m pytest tests/ -q`
- [ ] `npm run build` in `web/` (web changes)
- [ ] The three-engine gate, `python -m bench.preset_cold3` (engine changes)

## Measured numbers

<!-- Engine changes only. Paste the gate numbers: wall time and peak RSS
per preset, before and after. If DuckDB wins on a preset, say so. -->

| Preset | Before | After | DuckDB |
|---|---|---|---|
| | | | |

## Checklist

- [ ] No number in this PR was estimated or extrapolated. Every number was measured on a real machine.
- [ ] The gate passes (every preset's checksum matches DuckDB).
- [ ] No em dashes, no AI tells, in code comments, docs, or this description.
- [ ] If this PR adds a decision (a new batch size, kernel, layout, or trade-off), an ADR is included in `docs/decisions/`.
- [ ] The 2,048 MB ceiling is not breached by any preset.
