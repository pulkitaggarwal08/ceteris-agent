# Which AI model drives the agent

Ceteris computes every number in code. The model only reads documents, settles how people got a change, and fills
in the analysis-table form. Models still differ at that, so the default model was chosen by measurement.

**The default is `gemini-3.5-flash-lite`, with `openai/gpt-oss-120b` on Groq as the automatic fallback.**

## How to switch
In `config.toml`, under `[llm]`:
- `provider = "gemini"` and `model = "..."` for Google's models (key `GEMINI_API_KEY` in `.env`);
- `provider = "groq"` and `model = "..."` for open-weight models served by Groq (key `GROQ_API_KEY`);
- `fallback` and `fallback_model` name a second provider, tried when a call to the first fails.

Both providers use their own native tool calling (ADR-035). Running a model on your own computer is not supported
in this release.

## Measurement (15 Nov 2026)
- **Setup:** the `dev2` simulated company, enterprise sources on, one run per scenario: a random test, a launch to
  two markets on a date, an email sent on a hidden score, and a test with no effect. Each model ran alone, with no
  fallback.
- **These are development runs on simulated data**, not held-out evidence: four runs per model is a small sample,
  and the agent's prompts were developed on this company.
- **Fields right** is gate (a) from `evals/agent/reference.py`: whether the analysis was specified right, compared
  with a correct table on the data.

| Model (provider) | Outcomes right | Fields right | Confidently wrong | No analysis | Seconds per run | Notes |
|---|---|---|---|---|---|---|
| gemini-3.5-flash-lite (Gemini) | 4/4 | 20/21 | 0 | 0 | 49 | all steps native tool calls |
| openai/gpt-oss-120b (Groq) | 4/4 | 18/21 | 0 | 0 | 146 | after two fixes (below); missed the group column once, and a dashboard's 28-day window once |
| qwen/qwen3.8-27b (Groq) | 0/4 | 0/21 | 0 | 4 | 260 | inconclusive: three runs hit Groq's free-tier rate limit; one invented a tool name |
| llama-3.3-70b-versatile (Groq) | — | — | — | 4 | — | not available to this account ("does not exist or you do not have access") |

**Why the default:** most fields right, no failures, and the fastest of the models that completed. gpt-oss-120b
completed every scenario through native tool calls but was about three times slower on the free tier. It stays the
fallback.

**Earlier runs, kept in `evals/results/`:**
- The first pass of gpt-oss-120b (3/4, 15/21) and Qwen (1/4, 21/21 fields) found two bugs in Ceteris, since fixed:
  - a table with an earlier before-launch window but no before-launch window crashed the analysis; it is now
    refused with a plain message;
  - a tool call the server refused as "not offered" ended the run; it now uses up a step.
- `agent-dev2-ent-2026-11-15-p24-.jsonl` is **invalid**: a scripting mistake sent a non-existent model name, and
  every run ended on a 404.

**Costs:** prices are not listed here. They are read from each provider's pricing page on the day they are used
(`config.toml` holds the Gemini price used for the cost line in traces).
