# Contributing to Ceteris

Thanks for looking. Ceteris answers "did the launch work?" and its whole value is being right or saying it can't
tell. Contributions are judged on that first.

## Set up
```bash
git clone <this repo> && cd ceteris
uv sync                      # Python 3.11
cp .env.example .env         # optional: add a model key to use the agent
uv run pytest -q             # no network, no model calls
uv run ruff check . && uv run ruff format --check .
```

## The rules that don't bend
1. **Numbers come from code, never from a model.** The model reads text and names things. Don't add a path where
   model output reaches a reported number unchecked.
2. **No data rows go to a model.** Only table and column names, column descriptions, documents the agent reads, and
   category labels shared by many rows. There are tests for this; keep them passing and extend them when you add a
   tool.
3. **Predictions before results.** A change to a method, a check or a threshold needs an evaluation whose
   predictions are committed *before* the scored run, and whose misses are recorded next to them. Never edit a
   predictions section after a run, and never rerun a scored evaluation to get a better number.
4. **Don't loosen a check to make something pass.** If a check refuses too much, show it with data and propose a
   pre-registered alternative.
5. **Simulated results are labelled as simulated** everywhere they appear. They show the workflow works; they don't
   validate the statistics.
6. **Read-only on people's data.** Connectors and tools never write to a source.

## What a good pull request contains
- One change, with tests. New behaviour gets a negative test (what it must refuse) as well as a positive one.
- `uv run ruff check .`, `uv run pytest -q` and `uv run python -m evals.run --suite core` unchanged or explained.
- A short note in the pull request on why, when you change a method, a check, a threshold, a provider, a dependency
  or what the model is allowed to see. Say what you considered and why not.
- Plain words in anything a user reads. The reader is a product manager, not a statistician.

## Good first contributions
- A reader for another feature-flag tool's export (see `src/ceteris/connectors/flags.py`), with a fixture taken from
  that tool's documented format.
- A real, openly licensed dataset from a randomised experiment, added to the blind test with its licence.
- A use-case template (`src/ceteris/templates.py`) with the columns it needs and the ones that must not be
  adjusted for.

## What needs discussion first (open an issue)
New estimation methods, new model providers, new dependencies, anything that sends more to a model, anything that
connects to private systems.

## Conduct and security
See `CODE_OF_CONDUCT.md`. Report vulnerabilities privately as described in `SECURITY.md`, not in public issues.

By contributing you agree that your contribution is licensed under the Apache License 2.0 (see `LICENSE`).
