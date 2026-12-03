# Head-to-head benchmark: pre-registration (ADR-054)

**Written and committed 2 Dec 2026, before the benchmark script was run.** Not edited after the first scored run.
Results go in `evals/results/benchmark-<date>.md`.

## Question
On the same cases, how does Ceteris compare with what people use today when a launch wasn't a clean A/B test?

## Methods compared
| Key | Stands for | What it does |
|---|---|---|
| `naive` | A dashboard: "users who got it vs users who didn't" | Difference in means, Welch 95% range |
| `regression` | An analyst's notebook | Linear regression of the outcome on the change and every available column (one-hot categories), robust (HC1) 95% range |
| `propensity` | Mixpanel's Impact report, as its docs describe it (propensity score stratification) | Logistic regression (L2, standardised columns) for P(got the change); 5 equal-size strata; strata with fewer than 3 in either group dropped; ATE = size-weighted mean of within-stratum differences; range from the stratified variance |
| `ceteris` | Ceteris as released on 2 Dec (after ADR-053) | `analyze` with the rollout story below |

The three baselines never refuse and don't read the rollout story; they use every column present.

**Not compared, and why:**
- **A chatbot given the file:** Ceteris's own rule is that raw data rows never go to an LLM; the benchmark keeps it.
- **CausalImpact:** it needs a time series with one launched unit. These cases have no time axis, so running it
  here would be unfair to it.
- **Loops:** no public version.

## Cases
The three blind-test datasets (`evals/blind/PREREGISTRATION.md`): Criteo, Lenta and social pressure. These are the
same frames, truths and biasing columns, with **fresh OSRCT draws: seeds 20-39** (the blind test used 0-19).
Betas are 0.5 and 1.5.

| Arm | Data | Story given to Ceteris |
|---|---|---|
| `rct` | The randomised frame (1 run per dataset) | randomised |
| `kept` | Targeted on the biasing column, which is in the data | targeted, `selection_on = [driver]` |
| `hidden` | Same targeting, biasing column removed | opt-in, no reason given |

Total: 3 + 3 × 2 × 2 × 20 = 243 cases per method.

**Caveat, fixed in advance:** these datasets were used for the 12 Nov blind test. ADR-053 was motivated by that
test's `hidden_unnamed` results. Ceteris's `hidden` refusals are therefore **by construction**, not a measured skill.
The benchmark's value is showing what the *other* methods do on the same cases.

## Metrics, per method and cell
- **Answered:** share not refused (always 100% for the baselines).
- **Right:** share of all cases answered with a 95% range that contains the truth.
- **Confidently wrong:** share of all cases answered with a range that misses the truth.
- **Refused:** share refused.

## Predictions
| # | Prediction |
|---|---|
| B1 | `rct`: all four methods right in 3 of 3 datasets (social pressure may miss for the household-clustering reason in the blind pre-registration; a miss there is noted, not counted against) |
| B2 | `kept`, beta 1.5: `naive` confidently wrong in ≥ 50% of cases in at least 2 of 3 datasets |
| B3 | `kept`: `regression` and `propensity` right within 15 points of `ceteris` in every cell. **Ceteris is not expected to beat a regression when the driver is known and measured.** |
| B4 | `kept`: `ceteris` right ≥ 80% in every cell |
| B5 | `hidden`: every baseline confidently wrong ≥ 40% pooled over the 120 cases |
| B6 | `hidden`: `ceteris` refused 100%, confidently wrong 0%, right 0% (by construction) |

## How the result will be described
- Ceteris's edge, if any, is refusing when nobody can say why people got the change.
- Its cost is giving no answer in those cases, including the ones a baseline happened to get right. Both numbers
  go in the results file and in anything published.
