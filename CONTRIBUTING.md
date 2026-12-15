# Contributing

Read the [blueprint](docs/07-candidate-platform.md) and [task tracker](todo.md). Keep changes small enough to verify independently. Include the observed behavior, proposed fix, regression tests and any changed configuration in a pull request.

## Development

Use Python 3.12, uv and a clean checkout. Install Chrome to run the optional browser checks.

```sh
uv sync --locked --extra dev --extra live
uv run --locked --extra dev --extra live python -m pytest -q
uv build --wheel
uv run --locked --extra dev python tests/check_wheel.py
uv run --no-project --with playwright python tests/check_browser.py
```

The wheel test uses new temporary environments and requires registry access on a cold cache. The Chrome test uses a temporary data folder, fake model responses, simulated unavailable dictation and an ephemeral loopback port. It verifies both screen widths, a reload, report rendering, print to PDF and JSON download. It does not measure actual speech.

## Quality and data

Unit tests must be deterministic and offline. Use fictional input. Never commit credentials, identifying documents, real candidate transcripts or local reports. Update the lockfile with uv lock for dependency changes. Keep the CLI backend developer-only. Version prompt, model and rubric changes and run separate authorized evaluations before claiming any quality improvement. Keep earlier results intact.

Use evals/run_eval.py and evals/run_resume_eval.py for explicit model benchmarks. Read the scripts first. Real model runs can cost money. Draft labels cannot support accuracy claims. For consented voice runs, evals/voice_metrics.py reads an array of observations with session_id, first_audio_s, substantive_audio_s, reference_terms (individual words), recognized (text) and session_cost_usd (same total for all turns in that session). Keep that input private.

Follow the [conduct policy](CODE_OF_CONDUCT.md). Contributions use the project's [MIT license](LICENSE).

## Independent question review

The 20 cases in [fit_pairs.json](evals/fit_pairs.json) are unlabeled. For each case, read the matching fictional resume, seed question and rubric. Record the case ID and an independent yes or no for grounding, junior difficulty, rubric consistency, single ask, absence of leading hints and job relevance. A proposed question passes only if all six are yes. Resolve disagreements before comparing against the automated judge. Keep working sheets in the ignored evals/labels directory. Do not mark an automated judgment as human review.
