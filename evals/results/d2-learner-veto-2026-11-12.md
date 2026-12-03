# D2 result: GBM vs linear propensity for the balance veto (scored 12 Nov 2026)

Pre-registered in `evals/d2/PREREGISTRATION.md` (commit 3f5aceb). Runner `evals/d2/run_d2.py`. Raw numbers in
`d2-learner-veto-2026-11-12.json`. 40 draws per variant, 5,000 rows per draw, truth = Hillstrom RCT ATE (+0.0452).
The variants are a reconstruction of the audit's S2c, not the audit's own scripts.

| Variant | Linear: refused | Linear: confident miss | GBM: refused | GBM: confident miss | GBM: refused but covered |
|---|---|---|---|---|---|
| V_lin (control) | 0% | 2.5% | **100%** | 0% | 97.5% |
| V_log | 0% | 5% | **100%** | 0% | 97.5% |
| V_step | 0% | 0% | **100%** | 0% | 97.5% |
| V_lin_weak | 0% | 5% | 0% | 10% | 0% |

## Predictions
- **P1 FAILED.** Linear refused 0% of V_log and V_step draws (predicted at least 50%). The veto did not reproduce S2c
  under these reconstructed variants.
- **P2 FAILED.** GBM refused more, not fewer (100% vs 0%).
- **P3 held.** Criterion 2 failed, so the rule did not switch.
- **P4 held.** Linear's confident-miss rate on the control is 2.5%, under 5%.

## Decision (pre-registered rule): keep today's linear rule
All three criteria failed: GBM refuses 100% on three variants, not 25 points less; GBM's confident-miss rate is above
linear's on V_lin_weak (10% vs 5%); and on the control GBM refuses everything.

Why GBM refuses everything: a tree propensity model gives near-0/1 scores for many units, so the inverse-propensity
weights blow up and the weighted SMDs exceed 0.25. Balance is a poor test for a tree-based propensity.

## Limits
- The veto did not refuse the linear AIPW in any variant, so this study cannot confirm or refute the audit's S2c failure.
  The audit's own scripts would be needed to test that claim.
- The rule under study is only the balance veto, not overlap, placebo or sensitivity.
- The runner writes the JSON only; this file was written by hand from that JSON.
