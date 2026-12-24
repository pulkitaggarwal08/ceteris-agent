# Architecture (for contributors)

**The one rule:** the AI reads and chooses; code computes, checks and decides. No model output reaches a number, a
table name or SQL text without being checked against the data first. Read [CONTRIBUTING.md](../CONTRIBUTING.md)
before changing a method, a check or a threshold. Those need an ADR and an evaluation rerun.

## Map of `src/ceteris/`
| Area | Files | What it does |
|---|---|---|
| **The estimate** | `core.py`, `methods/`, `checks/` (thresholds in `checks/_thresholds.py`) | Picks the method from how people got the change, estimates, runs the checks. Any failed check vetoes the number |
| **The guided flow** | `orchestrator.py`, `agents/` (question, data, rollout, report), `readiness.py`, `refusal.py`, `readout.py`, `templates.py` | One prepared table → an answer, with checkpoints |
| **The staged agent** | `agent/loop.py` (stage machine), `agent/stages.py`, `agent/tools.py`, `agent/spec.py` | Find → rollout → table → analyse → explain. Each stage's tools are enforced in code |
| **Tables from a form** | `agent/table.py` | `TableRequest` → one parameterised `SELECT`, one row per unit by construction (property-tested) |
| **Other metrics** | `agent/guardrails.py` | The answer's table request with only the outcome swapped. No verdict |
| **Plan mode** | `plan.py` | Holdout size and answerability from past data. No model |
| **Launch log** | `launch_log.py` | `<workspace>/reviews/<id>.json`, plus the escaped HTML export |
| **Masking** | `redact.py` | Emails, phones and long digits masked before text leaves |
| **Models** | `llm/provider.py` (`complete_json`, `complete_step`, the size cap), `llm/gemini.py`, `llm/openai_compat.py` (Groq preset), `llm/groq.py` (fallback), `llm/fake.py` (tests) | One interface, native tool calling |
| **Data in** | `workspace.py` (CSV → SQLite workspace, dictionary, exposure-log mapping), `connectors/` (read-only SQL, GrowthBook flags, GitHub) | |
| **The page** | `web/app.py`, `web/workspace_api.py`, `web/static/` (no build step, no framework) | 127.0.0.1 only, Host check, write header |
| **Check one launch** (`/check`) | `web/check_api.py` (requests, queue, counts), `web/reading.py` (messy CSVs), `web/check.py` (some customers got it), `web/dated.py` + `methods/before_after.py` (everybody got it), `web/local_check.py` (the installed copy's page), `web/site/check.*` | One CSV and a few answers. No model, nothing saved |
| **The website** | `web/hosted.py`, `web/site/` (plain HTML; `scripts/site_shell.py` stamps the shared header, footer and share tags) | Limits, visitors' folders, security headers |
| **Where things live** | `paths.py`, `config.py`, `default_config.toml` | Checkout or installed copy |
| **The simulated company** | `demo_company/` | A database, flags, about 140 tickets, Slack, logs, with planted truths kept apart |
| **The CLI** | `cli.py` | serve, doctor, init, describe, example, company, agent, ask, tables, templates, version |

## Tests and evaluations
- **Tests:** `uv run pytest`. About 590 tests, offline, no model calls; the agent is tested with a scripted
  `FakeProvider`.
- **Core evaluation:** `uv run python -m evals.run --suite core`, on real experiment data. Compare it field by field
  after any change near the methods.
- **The agent's live evaluation:** `evals/agent/run.py`. It refuses to run on uncommitted code or over existing
  results. Scored runs need a committed pre-registration first.
- **A fresh install:** `scripts/fresh_machine.sh` (`ONLINE=1` allows downloads).

## Decisions
Design decisions are numbered (ADR-001 onwards) in code comments; the evaluation evidence is in `evals/` and
[evals.md](evals.md).
