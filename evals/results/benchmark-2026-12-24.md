# Head-to-head benchmark 2026-12-24 (ADR-054)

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
| criteo | kept | 1.5 | ceteris | 80% | 10% | 10% | 20 |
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
| lenta | kept | 1.5 | ceteris | 90% | 10% | 0% | 20 |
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
| kept | ceteris | 92% | 6% | 2% | 120 |
| hidden | naive | 0% | 100% | 0% | 120 |
| hidden | regression | 65% | 35% | 0% | 120 |
| hidden | propensity | 12% | 88% | 0% | 120 |
| hidden | ceteris | 0% | 0% | 100% | 120 |

## Why this was run again
The methods changed on 24 Dec (ADR-062), so the 2 Dec run no longer described the released code. Same cases, same
seeds, same scoring. These datasets had been seen before, so this is a check that nothing broke, not new evidence.

| | 2 Dec | 24 Dec |
|---|---|---|
| Reason in the data: right | 92% | 92% |
| Reason in the data: confidently wrong | 5% | 6% |
| Reason in the data: refused | 3% | 2% |
| Nobody says why: refused | 100% | 100% |
| Typical error, share of the true effect (regression: 35%) | 23% | 23% |
| Range width against the regression's: Criteo, Lenta, social pressure | 2.1x, 1.4x, 1.0x | 2.3x, 1.3x, 1.0x |

Prediction B4 (at least 80% right in every cell with the reason in the data) still holds: 85, 80, 100, 90, 100, 100.
