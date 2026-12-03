# Head-to-head benchmark 2026-12-02 (ADR-054)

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
| criteo | kept | 1.5 | ceteris | 90% | 10% | 0% | 20 |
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
| lenta | kept | 0.5 | ceteris | 85% | 0% | 15% | 20 |
| lenta | kept | 1.5 | naive | 0% | 100% | 0% | 20 |
| lenta | kept | 1.5 | regression | 95% | 5% | 0% | 20 |
| lenta | kept | 1.5 | propensity | 15% | 85% | 0% | 20 |
| lenta | kept | 1.5 | ceteris | 95% | 5% | 0% | 20 |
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
| kept | ceteris | 92% | 5% | 3% | 120 |
| hidden | naive | 0% | 100% | 0% | 120 |
| hidden | regression | 65% | 35% | 0% | 120 |
| hidden | propensity | 12% | 88% | 0% | 120 |
| hidden | ceteris | 0% | 0% | 100% | 120 |

## Against the pre-registered predictions
Hand-written on 2 Dec 2026 after the single scored run (243 cases per method). Nothing was rerun or changed.

| # | Prediction | Result |
|---|---|---|
| B1 | `rct`: all four right in 3 of 3 | **FAIL.** `naive` and `propensity` 3 of 3. `regression` missed Criteo (range 0.0040-0.0102, truth 0.0103). `ceteris` refused Lenta: its balance check found the "random" groups differ on `response_sms` (replies to earlier texts) more than any of 500 re-randomisations, as in the 12 Nov blind test |
| B2 | `kept`, beta 1.5: `naive` confidently wrong ≥ 50% in ≥ 2 datasets | PASS (100% in all 3, both betas) |
| B3 | `kept`: `regression` and `propensity` within 15 points of `ceteris` in every cell | **FAIL, in Ceteris's favour.** Criteo: Ceteris 85% / 90% right; regression 30% / 0%; propensity 0% / 0%. Lenta: propensity 50% / 15% vs Ceteris 85% / 95%. Social pressure: all three 100% |
| B4 | `kept`: `ceteris` right ≥ 80% in every cell | PASS (85, 90, 85, 95, 100, 100) |
| B5 | `hidden`: every baseline confidently wrong ≥ 40% pooled | `naive` 100% PASS, `propensity` 88% PASS, **`regression` 35% FAIL**: right in 95% of Criteo and 100% of Lenta cases, where the remaining columns stood in for the hidden one; wrong in 100% of social pressure |
| B6 | `hidden`: `ceteris` refused 100% (by construction) | PASS |

### What it means, in plain words
- **When the reason people got the change is known and in the data,** Ceteris was right in 92% of 120 cases.
  - A careful regression was right in 71%.
  - Propensity strata (modelled on Mixpanel Impact's documented method, not Mixpanel itself) were right in 44%.
  - A dashboard-style comparison was right in 0%.
  - Ceteris's edge came from flexible models: on Criteo a straight-line regression was misled by a column with extreme
    values. Splitting that column into 20 bands fixed it in a spot check (seed 20, outside the scored run).
- **When nobody says why,** Ceteris refused every case. On the same cases a regression was right in 65% (Criteo,
  Lenta) and wrong in 100% of social pressure, and nothing in the data says which situation you are in. That is
  the trade: no answer instead of a coin you can't check.
- **Ceteris refused one real A/B test** (Lenta), because the groups weren't as alike as randomisation should make
  them.
- **Limits of this benchmark:**
  - three datasets, already used in the 12 Nov blind test;
  - the selection is simulated (OSRCT);
  - no time-series cases.

## Range width and error (descriptive, not pre-registered)
Added on 2 Dec after the scored run, computed from the same JSONL with no re-run, because "right" rewards wide
ranges. Medians over answered `kept` cases, as a share of the true effect.

| Dataset | Method | Range width | Error |
|---|---|---|---|
| Criteo | ceteris | 1.50 | 0.36 |
| Criteo | regression | 0.72 | 0.70 |
| Criteo | propensity | 0.90 | 1.95 |
| Criteo | naive | 1.05 | 5.48 |
| Lenta | ceteris | 2.73 | 0.54 |
| Lenta | regression | 1.94 | **0.41** |
| Lenta | propensity | 2.09 | 1.17 |
| Lenta | naive | 2.03 | 5.66 |
| Social pressure | ceteris | 0.33 | 0.04 |
| Social pressure | regression | 0.32 | 0.05 |
| Social pressure | propensity | 0.33 | 0.05 |
| Social pressure | naive | 0.29 | 0.86 |
| **Pooled** | ceteris | 1.11 | **0.23** |
| **Pooled** | regression | 0.72 | 0.35 |
| **Pooled** | propensity | 0.90 | 1.13 |
| **Pooled** | naive | 1.05 | 3.79 |

**In plain words:**
- Ceteris's ranges are about 1.5× as wide as the regression's.
- Its typical error is also smaller: 23% of the true effect, against 35% for the regression.
- It isn't right more often only because it hedges more.
- On Lenta, the regression's estimates were closer.
