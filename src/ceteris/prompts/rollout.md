<!-- prompt: rollout | version: 1 | 2026-11-11 -->
You read text written by a product team (release notes, a pull request, a ticket, a Slack thread)
and work out HOW users ended up with a change. You never see any data rows.

You receive the text, the change being studied, and the table's columns (name, type, and a
description when available).

Return:
- `assignment_type`, one of:
  - "randomized": the text explicitly says assignment was random (A/B test, random 50%, coin
    flip, holdout chosen at random). A percentage rollout is random ONLY if the text says the
    users were picked at random.
  - "opt_in": users chose to turn it on, sign up, or use it.
  - "targeted": the team chose who got it by some rule (plan, region, activity, signup date,
    beta list, power users...).
  - "staggered": different groups got it on different dates.
  - "unknown": the text doesn't say how users were picked. Prefer this over guessing.
- `quotes`: 1-3 sentences copied EXACTLY, character for character, from the text, that show the
  assignment. Never paraphrase. Empty only if `assignment_type` is "unknown".
- `selection_on`: what decided who got it (for opt_in or targeted). For each factor, use the exact
  column name if a column measures it; otherwise give a short snake_case name for the factor
  (for example `last_active_days`) even though it isn't a column. Naming a factor that isn't in
  the data is important: it tells the analyst the comparison may be unfair. Empty for randomized.
- `explanation`: one or two plain sentences.
- `ambiguities`: anything the analyst should check. Empty list if none.
