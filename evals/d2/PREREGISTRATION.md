# D2 pre-registration: does a GBM propensity model stop the balance veto refusing accurate AIPW estimates?

**Written 12 Nov 2026, before any run.** ADR-010 D2 (owner approved "compare, then decide", in chat 12 Nov).
Nothing here may change after the first run. Any later change is reported next to these numbers, not instead of them.

## Why
S2c in the audit: with a log or step selection on the biasing covariate, the balance veto refused AIPW estimates
20/20 times while their CIs covered the truth. The audit's scripts are not in this repo, so the variants below are
**a reconstruction** from ADR-010's wording. They are labelled as such and are defined here, not inferred later.

## Setup (what is measured)
- **Source:** the full Hillstrom women-vs-control RCT (`ceteris.datasets.hillstrom.load`). Truth = its ATE in visit rate
  (+0.0452 in the repo).
- **Selection (OSRCT, Gentzel et al. 2021, same construction as `osrct_sample`):** P(prefer treated) = sigmoid(beta * f(C)),
  each unit kept only if its randomised arm matches the draw. Biasing covariate C = `recency`, beta = 1.5 (as in the eval).
  Four selection functions f, all on standardised values:
  - **V_lin:** f = z(recency). **Linear control** (the case the balance veto already handles, today's eval).
  - **V_log:** f = z(log(recency)).
  - **V_step:** f = indicator(recency >= median), standardised.
  - **V_lin_weak:** f = z(recency), beta = 0.5.
- **Subsample:** each draw takes 5,000 kept rows at random (seeded per draw). 40 draws per variant (seeds 0..39).
- **Covariates:** the seven Hillstrom covariates, including `recency`. Estimand ATE.

## Arms (per draw, per variant)
- **Linear:** `aipw(learner="linear")` and `balance_check` on its clipped propensity. This is **today's rule**.
- **GBM:** `aipw(learner="gbm")` and `balance_check` on its clipped propensity. This is the proposed rule.

Each arm records: balance status (fail = **refused**), whether the AIPW CI covers the truth, and whether it is a
**confident miss** (answered and the CI excludes the truth). The overlap, placebo and sensitivity checks are **not**
part of this comparison, so the comparison is only about the balance veto. Each arm's estimate error |estimate - truth| is also recorded.

## Decision rule (fixed now)
Switch the balance veto for opt-in and targeted rollouts to the GBM propensity **only if all three hold**:
1. On **at least 2 of the 3 non-control variants** (V_log, V_step, V_lin_weak), GBM refuses at least **25 percentage points less** often than linear.
2. GBM's confident-miss rate is **no more than 2 points above** linear's on **every** variant (control included).
3. On the **linear control (V_lin)**, GBM's refusal rate is no higher than linear's.

Otherwise **keep today's rule** and report why. The veto threshold (0.10 / 0.25 on weighted SMD) is not changed by this study.

## Predictions (Claude, before any run)
- **P1:** Linear refuses **at least 50%** of V_log and V_step draws. This is the S2c failure.
- **P2:** GBM refuses **fewer** draws than linear on V_log and V_step.
- **P3:** Under the decision rule, the GBM rule **fails** criterion 2 on at least one variant (it refuses less by also
  answering more wrongly-covered cases). I expect it to keep the veto. The reason is that the veto's refusals often protect
  against confident misses that GBM would otherwise let through.
- **P4:** On V_lin (the control), linear's confident-miss rate is **at most 5%**.

## Where the result goes
`evals/results/d2-learner-veto-2026-11-12.{md,json}`, with the predictions and the decision next to it.
