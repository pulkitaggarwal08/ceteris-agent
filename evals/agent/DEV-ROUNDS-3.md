# Agent development rounds for held-out eval 3 (launch roadmap P1.5)

World: `dev2` with enterprise sources, one run per scenario, at most 3 rounds. **Development, not evidence:** the
prompts may change between rounds. Scored by `evals/agent/run.py` (outcome) and `evals/agent/reference.py`
(gate (a): fields specified right, compared on the data).

## Round 1 (15 Nov, commit a762bfd, `agent-dev2-ent-2026-11-15-p15-round1.jsonl`)
- Outcomes right: **4 of 4** (A/B covers; dated launch refused by the group check; hidden driver refused by the
  pipeline; zero effect's range includes 0). Fields right: **20 of 21**. All four reached the explain stage.
  30–39 s and under $0.01 per run.
- Miss: dated launch, `treated`. The agent copied the table prompt's worked example, `before = 2026-05-04` (the
  outcome window's end), so the market added two weeks after the launch (ID) counted as treated. **The worked
  example was wrong, not the agent:** it now says `before` = the day after the launch (prompt `agent_table` v2).

## Round 2 (15 Nov, commit a0cfb78, `agent-dev2-ent-2026-11-15-p15-round2.jsonl`, 2 runs per scenario)
- Outcomes right: **8 of 8**. Fields right: **39 of 42 (93%)**. All eight reached the explain stage; 29–42 s,
  under $0.011 per run. The round-1 fix held (the later market left out in both dated-launch runs).
- Misses:
  1. Dated launch, run 1: **no group column**, so the group check couldn't run and the run answered. Code now
     refuses a table for a launch to groups without `group_column` (`stages.define_table`); a code rule, not a
     prompt nudge. The gate-(a) reference has always required a group column; the reference request now
     carries one too, as the new rule needs.
  2. Zero effect, both runs: outcome over **14 days** where the company's dashboard defines conversion over 28.
     The table prompt now says to use a company metric's definition, window included (`agent_table` v3).

## Round 3 (15 Nov, commit 24d52dc, `agent-dev2-ent-2026-11-15-p15-round3.jsonl`, 2 runs per scenario)
- Outcomes right: **8 of 8**. Fields right: **42 of 42**. No false result claims; all reached the explain stage;
  27–63 s, under $0.011 per run. **Prompts and code frozen here** for held-out eval 3.
