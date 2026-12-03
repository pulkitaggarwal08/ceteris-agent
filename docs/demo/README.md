# Recorded runs (simulated data)

**These are recorded runs on simulated data, not evaluation evidence.** The company, its planted answers and the
agent were all built by the same author, and the agent was developed on this company. The evaluation results are
in the main README.

Recorded on 14 Nov 2026 at commit `5ca3284`, with `gemini-3.5-flash-lite`, on the default company
(`uv run ceteris company --out demo_co`, tickets, Slack, wiki, dashboards and logs included). Each of the three
example questions was run **once** and kept as it came out. Nothing was re-recorded.

| Run | Question | Outcome | Planted truth | Time, cost |
|---|---|---|---|---|
| [1](run-1.md) | Did smart search increase orders per customer? | **No answer**: the group check failed (ordinary differences between markets are as large as the estimate) | +0.138 orders | 66 s, $0.016 |
| [2](run-2.md) | Did the checkout redesign increase the share of customers who order within 4 weeks? | **+2.8 points** (95% range +1.4 to +4.1) | +3.5 points (covered) | 60 s, $0.014 |
| [3](run-3.md) | Did the win-back email bring customers back? | **No answer**: the churn-risk score that decided who got it isn't in the data | +0.198 orders | 33 s, $0.006 |

Each run has its report (`run-N.md`) and its JSON trace (`run-N.trace.json`). The trace holds every step, the
agent's reasons, each tool's short observation, tokens and cost. The AI never saw data rows; the traces hold none.

**What these runs show:**
- **Run 1 is a refusal on a launch that worked.** The true effect is +0.138, but with markets drifting apart the
  group check can't tell it from noise. This is the expected cost of the stricter dated-launch rule (ADR-023).
- **Run 2's AI-written paragraph says "we have moderate confidence".** The confidence label was removed in T3,
  and this wording should not have got through. It was fixed after this recording: the report prompt no longer
  asks "how sure we are", and the fence rejects any stated confidence level. The recording is kept as it was.
- **Run 3** names the missing driver and says what would settle it: export the score, or run a 50/50 holdout.
