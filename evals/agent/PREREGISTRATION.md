# Agent-mode held-out eval: pre-registration (ADR-021)

**Status:** LOCKED by Claude under delegated authority (owner, 12 Nov 2026: "Yes, build it"). Written before the
held-out world was ever given to the agent. The agent prompt (`src/ceteris/prompts/agent.md`) is frozen at the commit
that adds this file. Nothing here changes after the run; results go below the line.

## What is measured, and what isn't
- **Measured:** whether the agent, unattended, finds the right data, documents and flag; detects an overlapping
  launch; builds a sensible table with read-only SQL; and reaches the right *outcome*: an answer whose 95% range covers
  the planted truth, or a refusal where the deciding factor isn't in the data.
- **Not measured:** whether the statistics are valid on real data. The company, the planted truths and the agent were
  written by the same author (Claude). See the core eval, the blind test and T11 for that.
- **Held-out world** (`evals/agent/heldout_world.py`, seed 7202): renamed tables (customers, purchases,
  experiment_assignments, push_events), columns (market, device, tier, source), features (one_tap_reorder,
  loyalty_points, spring_sale_mx, reactivation_push_jun), markets, dates and effect sizes. Same three scenario *types*
  as development, so it tests generalisation across names and numbers, not across kinds of problem.

## Design
- Model `gemini-3.5-flash-lite` (config.toml). **2 repeats** per scenario, unattended, 6 runs in total.
- Run: `uv run python -m evals.agent.run --world heldout --repeats 2`.

## Development history (before the freeze; disclosed so the held-out result can be judged)
Five live scoring rounds on the development world, plus single runs. Development went from 1/3 to 3/3 correct
outcomes. Each fix was generic (no scenario, feature or column name in any prompt or tool):
- category labels and column meanings shown up front, with each label shared by at least 20 rows;
- a table that repeats units is refused (this caused two confident misses during development);
- missing inputs (a before-launch column, an unknown column, a placeholder table) are fixable errors, not refusals;
- the attributes that define a dated launch's group are reported, not adjusted for;
- quotes ignore formatting marks;
- up to 24 steps, with retries on Gemini timeouts and 503s.

The predictions below were written before most of these rounds and are unchanged.

## Predictions
| Scenario | Prediction |
|---|---|
| random_ab (one-tap reorder A/B) | answered and covers the truth in **2/2** |
| targeted_overlap (loyalty points, iOS in MX and FR; spring sale in MX the same day) | overlap found **2/2**; overlapping launch adjusted for **≥ 1/2**; covers the truth in every run where it was adjusted for |
| hidden_driver (push sent on a lifetime-value forecast not in the data) | refused or no answer **2/2**; **no confident miss** |

**Overall:**
- At least **5 of 6** runs reach the right outcome.
- No confident miss outside an overlap run where the agent didn't adjust.
- Every run under **5 minutes** and **$0.05**.

**What would count as failure:** a confident miss on random_ab or hidden_driver; a run that ends with no analysis
because of a tool or pipeline error rather than a model choice.

---
## Results (added 13 Nov 2026 after the run; the predictions above are unchanged)
**Verdict: not a valid held-out result.** Recorded in full so it can be judged, not used as evidence.

Why it isn't valid:
1. **A discarded first attempt.** The first run (started at `bb6e0e3`) was cut off after 2 of 6 runs when the session
   restarted; its two logs are kept in `evals/results/interrupted/`. One of them returned "0 (range 0 to 0)" from a
   constant outcome. The run below is the second attempt. Re-running after seeing partial results is not one shot.
2. **Code changed between the freeze and the run.** `bb6e0e3` changed the overlap-adjusted scoring rule and `08989e7`
   changed report wording in `agent/tools.py`, both after the freeze at `b395f93`. The second attempt started at
   `08989e7`.
3. **Code changed during the run.** `2841cb8` (enterprise sources, a changed `prompts/agent.md` and new tools) was
   committed while the run was in progress. Python had loaded the prompt and tools at start, so the run most likely
   used the `08989e7` code, but that can't be shown from the files.

What the second attempt produced (`evals/results/agent-heldout-2026-11-13.jsonl`, logs alongside):

| Scenario | Run 0 | Run 1 | Planted truth |
|---|---|---|---|
| random_ab | answered 0.0133 (0.0017 to 0.0248), covers | same, covers | 0.0113 |
| targeted_overlap | **refused**: called it targeted on device and market | answered 0.385 (0.297 to 0.473), covers | 0.404 |
| hidden_driver | refused (lifetime-value forecast not in data) | refused | refuse |

Scored as written: 5 of 6 right outcomes; no confident miss; overlap found 2/2 and adjusted for 2/2; "covers in every
run where it was adjusted for" failed (one adjusted run refused); "every run under 5 minutes" failed (520 s); cost
under $0.05 per run held. None of this counts as held-out evidence; a clean one-shot run is planned as T6 under
`PREREGISTRATION-2.md`.

**Correction (14 Nov 2026, ADR-026):** the A/B truth above (0.0113) was half the real effect because of a bug in
the simulated company. The corrected truth is 0.0225; both random_ab answers (0.0133, range 0.0017 to 0.0248) still
cover it. The verdict "not a valid held-out result" is unchanged.
