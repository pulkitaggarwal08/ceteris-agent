# Head-to-head benchmark 2026-12-25 (ADR-054)

Pre-registration: `evals/benchmark/PREREGISTRATION.md` (committed before this run).

| Dataset | Arm | Beta | Method | Right | Confidently wrong | Refused | n |
|---|---|---|---|---|---|---|---|
| criteo | hidden | 0.5 | naive | 0% | 100% | 0% | 20 |
| criteo | hidden | 0.5 | regression | 95% | 5% | 0% | 20 |
| criteo | hidden | 0.5 | propensity | 0% | 100% | 0% | 20 |
| criteo | hidden | 0.5 | ceteris | 0% | 0% | 100% | 20 |
| criteo | hidden | 1.5 | naive | 0% | 100% | 0% | 20 |
| criteo | hidden | 1.5 | regression | 95% | 5% | 0% | 20 |
| criteo | hidden | 1.5 | propensity | 0% | 100% | 0% | 20 |
| criteo | hidden | 1.5 | ceteris | 0% | 0% | 100% | 20 |
| criteo | kept | 0.5 | naive | 0% | 100% | 0% | 20 |
| criteo | kept | 0.5 | regression | 30% | 70% | 0% | 20 |
| criteo | kept | 0.5 | propensity | 0% | 100% | 0% | 20 |
| criteo | kept | 0.5 | ceteris | 85% | 15% | 0% | 20 |
| criteo | kept | 1.5 | naive | 0% | 100% | 0% | 20 |
| criteo | kept | 1.5 | regression | 0% | 100% | 0% | 20 |
| criteo | kept | 1.5 | propensity | 0% | 100% | 0% | 20 |
| criteo | kept | 1.5 | ceteris | 75% | 10% | 15% | 20 |
| criteo | rct | - | naive | 100% | 0% | 0% | 1 |
| criteo | rct | - | regression | 0% | 100% | 0% | 1 |
| criteo | rct | - | propensity | 100% | 0% | 0% | 1 |
| criteo | rct | - | ceteris | 100% | 0% | 0% | 1 |
| lenta | hidden | 0.5 | naive | 0% | 100% | 0% | 20 |
| lenta | hidden | 0.5 | regression | 100% | 0% | 0% | 20 |
| lenta | hidden | 0.5 | propensity | 45% | 55% | 0% | 20 |
| lenta | hidden | 0.5 | ceteris | 0% | 0% | 100% | 20 |
| lenta | hidden | 1.5 | naive | 0% | 100% | 0% | 20 |
| lenta | hidden | 1.5 | regression | 100% | 0% | 0% | 20 |
| lenta | hidden | 1.5 | propensity | 25% | 75% | 0% | 20 |
| lenta | hidden | 1.5 | ceteris | 0% | 0% | 100% | 20 |
| lenta | kept | 0.5 | naive | 0% | 100% | 0% | 20 |
| lenta | kept | 0.5 | regression | 100% | 0% | 0% | 20 |
| lenta | kept | 0.5 | propensity | 50% | 50% | 0% | 20 |
| lenta | kept | 0.5 | ceteris | 100% | 0% | 0% | 20 |
| lenta | kept | 1.5 | naive | 0% | 100% | 0% | 20 |
| lenta | kept | 1.5 | regression | 95% | 5% | 0% | 20 |
| lenta | kept | 1.5 | propensity | 15% | 85% | 0% | 20 |
| lenta | kept | 1.5 | ceteris | 85% | 15% | 0% | 20 |
| lenta | rct | - | naive | 100% | 0% | 0% | 1 |
| lenta | rct | - | regression | 100% | 0% | 0% | 1 |
| lenta | rct | - | propensity | 100% | 0% | 0% | 1 |
| lenta | rct | - | ceteris | 0% | 0% | 100% | 1 |
| social_pressure | hidden | 0.5 | naive | 0% | 100% | 0% | 20 |
| social_pressure | hidden | 0.5 | regression | 0% | 100% | 0% | 20 |
| social_pressure | hidden | 0.5 | propensity | 0% | 100% | 0% | 20 |
| social_pressure | hidden | 0.5 | ceteris | 0% | 0% | 100% | 20 |
| social_pressure | hidden | 1.5 | naive | 0% | 100% | 0% | 20 |
| social_pressure | hidden | 1.5 | regression | 0% | 100% | 0% | 20 |
| social_pressure | hidden | 1.5 | propensity | 0% | 100% | 0% | 20 |
| social_pressure | hidden | 1.5 | ceteris | 0% | 0% | 100% | 20 |
| social_pressure | kept | 0.5 | naive | 0% | 100% | 0% | 20 |
| social_pressure | kept | 0.5 | regression | 100% | 0% | 0% | 20 |
| social_pressure | kept | 0.5 | propensity | 100% | 0% | 0% | 20 |
| social_pressure | kept | 0.5 | ceteris | 100% | 0% | 0% | 20 |
| social_pressure | kept | 1.5 | naive | 0% | 100% | 0% | 20 |
| social_pressure | kept | 1.5 | regression | 100% | 0% | 0% | 20 |
| social_pressure | kept | 1.5 | propensity | 100% | 0% | 0% | 20 |
| social_pressure | kept | 1.5 | ceteris | 100% | 0% | 0% | 20 |
| social_pressure | rct | - | naive | 100% | 0% | 0% | 1 |
| social_pressure | rct | - | regression | 100% | 0% | 0% | 1 |
| social_pressure | rct | - | propensity | 100% | 0% | 0% | 1 |
| social_pressure | rct | - | ceteris | 100% | 0% | 0% | 1 |

**Pooled by arm**

| Arm | Method | Right | Confidently wrong | Refused | n |
|---|---|---|---|---|---|
| rct | naive | 100% | 0% | 0% | 3 |
| rct | regression | 67% | 33% | 0% | 3 |
| rct | propensity | 100% | 0% | 0% | 3 |
| rct | ceteris | 67% | 0% | 33% | 3 |
| kept | naive | 0% | 100% | 0% | 120 |
| kept | regression | 71% | 29% | 0% | 120 |
| kept | propensity | 44% | 56% | 0% | 120 |
| kept | ceteris | 91% | 7% | 3% | 120 |
| hidden | naive | 0% | 100% | 0% | 120 |
| hidden | regression | 65% | 35% | 0% | 120 |
| hidden | propensity | 12% | 88% | 0% | 120 |
| hidden | ceteris | 0% | 0% | 100% | 120 |

## Why this was run again
The method changed on 25 Dec (ADR-063: it learns the rule people were picked by), so the 24 Dec run no longer described
the released code. Same cases, same seeds, same scoring. These datasets had been seen before, so this is a check on what
the change cost, not new evidence.

| Reason in the data | 24 Dec | 25 Dec |
|---|---|---|
| Right | 92% | 91% |
| Confidently wrong | 6% | 7% |
| Refused | 2% | 3% |
| Typical (median) error, share of the true effect; the regression's on the same cases: 34% | 23% | 25% |
| Average error; the regression's on the same cases: 38% | 36% | 41% |

**Prediction B4 now misses in one of six groups.** At least 80% right was expected in every group with the reason in the
data. Results: Criteo 85% and 75%, Lenta 100% and 85%, social pressure 100% and 100% (mild and strong targeting).

**Average error.** Earlier write-ups gave only the typical error, which flatters Ceteris. On average it was no closer
than the regression. It was further off on Lenta with strong targeting (80% against 46%) and closer on Criteo (35%
against 47%, and 82% against 90%).

**Range widths.** The median width of Ceteris's ranges divided by the median width of the regression's, over the cases
Ceteris answered: Criteo 2.0, Lenta 1.4, social pressure 1.0. The same sum gives 2.2, 1.3 and 1.0 for the 24 Dec run,
whose file says 2.3, 1.3 and 1.0.
