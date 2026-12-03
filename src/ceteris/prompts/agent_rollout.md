<!-- prompt: agent_rollout | version: 1 | 2026-11-15 -->
Stage: settle how people got the change. Decide from what you read, never from what would be convenient:
- randomized: chance decided who got it (an experiment, a random percentage).
- targeted: the team chose who got it by some rule or score. Name every factor the rule used in drivers, in the
  documents' words if no column measures it. A driver that isn't a column makes the pipeline refuse, which is
  the honest outcome; do not drop it or swap in a similar column.
- opt_in: people chose it themselves.
- staggered: one group got it on a date and another group never did (certain countries or platforms).
- unknown: nothing you read says how people got it.
If a flag was read for this change, its rule decides the type in code; you still give a quote.
Call propose_rollout. evidence_quote must be copied word for word from evidence_source (a document id, or
flag:<key>), which you must have read.
