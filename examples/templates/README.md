# Template example tables (ADR-020)

Each has a known true effect, so you can check whether Ceteris gets it right. Rebuild any of them with
`uv run ceteris templates <key> --example-out <file>.csv`; the builders are seeded, so the files are identical.

| Template | File | Source | True effect | Rollout to give Ceteris |
|---|---|---|---|---|
| `onboarding` | `onboarding.csv` (6,000 signups) | **Synthetic** (`ceteris.templates.synthetic_onboarding`) | +3.37 percentage points on `retained_d30` (exact average of the two retention probabilities, not an estimate) | Targeted on `platform` and `acquisition_channel`; adjust for those plus `pre_signup_visits`, `signup_week` |
| `pricing` | `pricing.csv` (6,000 visitors) | **Synthetic** (`ceteris.templates.synthetic_pricing`) | +5.22 points on `converted_paid` (exact) | Targeted on `country`; adjust for `country`, `device`, `sessions_before_paywall` |
| `campaign` | not committed; build it with `ceteris templates campaign --example-out campaign.csv` | **Real randomised experiment**: Hillstrom (2008), women's e-mail vs none, 42,693 customers | +4.52 points on `visit` (the full experiment's difference in means) | Randomised |

The campaign table isn't committed because the Hillstrom source shows no licence (same rule as the evals).
Its rows come from the cached download, checked against its pinned SHA-256.

Each synthetic table has one column that the change itself affects: `completed_onboarding` and
`started_checkout`. They exist to show the template's "do not adjust for" rule. Ticking them pulls the estimate
toward zero, while Ceteris still labels the answer `medium`. The template check in the readiness report is what
catches it.
