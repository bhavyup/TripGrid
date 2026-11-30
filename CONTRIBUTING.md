# Contributing to TripGrid

Thanks for wanting to contribute. TripGrid is a query engine with a product wrapped around it, and the bar is set by the engine: every number is measured, every answer is verified, and nothing ships that the gate has not seen.

## The rules that matter most

These are not style preferences. They are the project's contract, and a PR that breaks one will not merge.

1. **No number that was not measured on a real machine.** If your change affects performance, run the gate (`python -m bench.preset_cold3`) and report the numbers. Do not estimate, do not extrapolate, do not cite a benchmark you did not run.
2. **The gate must pass.** Every preset's answers must match DuckDB's checksum. A fast-but-wrong change is a regression, not an optimisation.
3. **Where DuckDB wins, say so.** If your change makes TripGrid faster on some presets and slower on others, report both. The honesty rule applies to contributors too.
4. **Write like a human.** Plain sentences, contractions, natural phrasing. No em dashes, no AI tells. This applies to code comments, docs, commit messages, and PR descriptions.
5. **Do not break the ceiling.** The 2,048 MB memory ceiling is hard. A change that pushes a preset over it fails the gate.

## Getting set up

Follow [docs/getting-started.md](docs/getting-started.md). The short version:

```bash
git clone https://github.com/bhavyup/TripGrid.git
cd TripGrid
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cd web && npm ci && cd ..
```

The test suite runs without any data (the 29 archive-dependent tests skip cleanly). The full gate needs the 16 GB archive; see [docs/ingest.md](docs/ingest.md).

## Making a change

1. Fork the repo and create a branch from `main`. Name it after the change (`fix/city-speed-peak`, `feat/green-fleet`).
2. Make the change. Keep it focused: one concern per PR.
3. Run the tests: `python -m pytest tests/ -q`. For web changes, run `npm run build` in `web/`.
4. If your change touches the engine, run the gate and include the numbers in the PR.
5. If your change adds a decision (a new batch size, a new kernel, a new layout), write an ADR in `docs/decisions/` using the template in `docs/decisions/README.md`.
6. Push and open a PR against `main`. Fill in the PR template.

## Code style

- **Python:** follow the existing style in the module you are editing. Type hints where the file already uses them. No new dependencies without a reason stated in the PR.
- **TypeScript/React:** the console follows the nocturnal archival editorial theme (warm near-black, bone, taxi amber, hairlines, square corners, no gradients, no shadows, no glass, no glow). Do not introduce a new visual language in a PR.
- **Docs:** Markdown, plain sentences, no em dashes. Link to the code you are describing. Every number in a doc must be one that was measured.

## Reporting a bug

Open an issue using the bug report template. Include: what you ran, what you expected, what happened, and the relevant log or output. If the bug is a wrong answer (a checksum mismatch), include the preset name, the range, and the checksum values.

## Requesting a feature

Open an issue using the feature request template. Describe the problem it solves, not just the feature. If it is a new preset or a new fleet, say which data it needs and how it would be verified.

## The review process

- The maintainer reviews every PR. Expect questions about numbers, not just code.
- A PR that changes engine behaviour needs a gate run before it merges.
- A PR that changes the console needs a screenshot or a screen recording.
- When the PR is approved, it is squashed and merged.

## Code of Conduct

This project follows the [Contributor Covenant](CODE_OF_CONDUCT.md). Be kind, be direct, and assume good faith.
