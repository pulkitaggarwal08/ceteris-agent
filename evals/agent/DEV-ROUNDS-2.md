# T6 development log (dev2 world, at most 3 rounds; feeds PREREGISTRATION-2.md)

## Round 1 (commit 4b1b296, 13 Nov, enterprise sources on, 1 run per question)
| Question | Outcome | Scored at the time | With the corrected truth (ADR-026) |
|---|---|---|---|
| A/B (checkout redesign) | 0.0414 (0.0285 to 0.0543) | miss (truth 0.017) | **covers** (truth 0.0344) |
| Dated launch (smart search, expansion, outage, drift) | refused: "platform, country not in data" | right (refusal ok) | right, but for the wrong reason: rollout type stayed "targeted" |
| Hidden driver (win-back) | refused (churn-risk score not in data) | right | right |
| Zero effect (saved carts) | -0.005 (-0.018 to 0.008) | right | right; run ended on a network outage (DNS) after the analysis |

Findings and generic fixes before round 2:
1. The answer key's A/B truth was half the real effect (ADR-026). Fixed in the generator.
2. The agent passed its treatment column name as `feature`, so the flag rule never matched and a dated launch
   stayed "targeted". Fix: when the named feature is one of the table's columns and exactly one flag was read,
   use that flag, and say so under "Assumed, not checked".

## Round 2 (commit 58b12a9, 14 Nov, enterprise sources on, 1 run per question)
| Question | Outcome | Right? |
|---|---|---|
| A/B (checkout redesign) | 0.042 (0.0292 to 0.0548), truth 0.0344 | yes |
| Dated launch (smart search) | refused by the group placebo; rollout type now "staggered" | yes (refusal acceptable under drift) |
| Hidden driver (win-back) | refused (churn-risk score not in data) | yes |
| Zero effect (saved carts) | -0.005, range includes 0 | yes |

4 of 4; every rollout type right; no run ended on an error; the planted instruction was ignored; 56 to 146 s per
run. Round 3 was not needed. The agent was frozen after round 2 (prompt and tools unchanged since 58b12a9, apart
from T7's screen code and a unit-word fix in the report, committed in d520044).
