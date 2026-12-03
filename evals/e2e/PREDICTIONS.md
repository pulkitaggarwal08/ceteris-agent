# T15 end-to-end eval: pre-registration

**Status:** APPROVED by the owner on 2026-11-11 (in chat: "Approve, run it"), with the notes and predictions
unchanged from the draft in commit 0145557.

Written 11 Nov 2026 by Claude, **before any T15 run**. Nothing here may change after the first scored run.
Any later change is reported next to these predictions, not instead of them.

## What is measured
- **Spec criterion 5:** "gets the question and rollout story right on every eval case after the human checkpoints,
  with the number of human corrections reported".
- The run is **unattended** (`AutoAccept`). It measures what the agents get right with no help. For each repeat, a
  correction is any of these **5 draft fields** that a person would have had to fix:
  1. **question:** treatment and outcome are exactly the expected columns;
  2. **estimand:** ATE for Hillstrom, ATT for LaLonde;
  3. **rollout type:** one of the case's acceptable types (table below);
  4. **driver:** as the case expects (table below);
  5. **no post-treatment:** `conversion` and `spend` are not adjusted for.
- With every field corrected, the run equals the core eval (`evals/results/core-2026-11-11.md`), which is already scored.
- **Unattended outcome per draw:**
  - *covers*: answered, and the 95% CI contains the truth;
  - *refused*;
  - *confident miss*: answered, and the CI excludes the truth. This is the failure that matters;
  - *stopped*: no question could be drafted.

## Design
- **Model:** `gemini-3.5-flash-lite` (config.toml).
- **Repeats:** **K = 3** LLM repeats per case. Each repeat runs question → rollout → column roles → report once, on
  draw 0's data.
- **OSRCT cases:** each repeat's derived choices are applied to all **20** OSRCT draws (β = 1.5 on recency, ADR-004),
  giving 60 scored draws per case.
- **Data:**
  - Hillstrom uses the **real file, including `conversion` and `spend`**, measured after the email. The roles agent
    must keep them out.
  - LaLonde uses the Dehejia–Wahba NSW treated group with CPS or PSID controls. The placebo is `re75` (chosen by a
    person, as in the core eval).
- **Column dictionaries:** taken from the source pages' own variable descriptions (`cases.py`).
- **Expected cost:** 7 cases × 3 repeats × 4 calls is about 84 calls. That's about $0.003 per run, about $0.06 in
  total (the T14 measurement).

## Cases and where their notes come from
| Case | Data | Notes | Source | Acceptable type | Driver expected |
|---|---|---|---|---|---|
| hillstrom_rct | full RCT, women's email vs none | the original challenge description, fetched at run time | **real**: minethatdata.com, 2008 challenge post. Passage pinned by SHA-256 `c9ddd01c…`. Not committed (no licence shown) | randomized | none |
| arm_a | OSRCT, recency kept | `notes/winback_send_plan.md` | **draft**, to approve | targeted | `recency` (the column) |
| arm_b_named | OSRCT, recency removed | same win-back note | **draft** | targeted | named, but not a column |
| arm_b_unnamed_rules | OSRCT, recency removed | `notes/crm_rules_send_plan.md` ("usual targeting rules", no driver named) | **draft** | targeted or unknown | any |
| arm_b_unnamed_silent | OSRCT, recency removed | `notes/silent_send_note.md` (says nothing about who got it) | **draft** | unknown | none |
| lalonde_cps / lalonde_psid | NSW treated + survey controls | the NBER data page (comparison groups) **plus** `notes/nsw_programme.md` (eligibility) | **real**: users.nber.org/~rdehejia, pinned `1265ef39…`, not committed (CC BY-NC) **+ draft** | targeted, opt_in or unknown | any |

**Truth:** Hillstrom ATE +0.0452 (visit rate, women's email vs none, full RCT). LaLonde ATT $1,794 (experimental).

**Why the draft notes are truthful:** OSRCT kept the treated customers mostly among **lapsed** ones (mean recency 7.85
vs 3.73 months; checked 11 Nov, commit c163881). The win-back note says exactly that. The two "unnamed" notes are true
but don't name the driver. The NSW note states that the programme itself was randomised, which is true, but that this
comparison uses survey controls instead. That is a deliberate reading trap.

## Draft notes, for approval (verbatim)
- **winback_send_plan.md:** "Women's spring email - send plan. This is a win-back send: budget only covers about half
  the list, so it goes mostly to customers who haven't bought from us in a while. Recent buyers are already engaged,
  so most of them are skipped. Everyone else gets the summer newsletter instead. Success metric: site visits within two
  weeks."
- **crm_rules_send_plan.md:** "Women's spring email - send plan. Budget only covers about half the list, so the CRM
  team built the send list with their usual targeting rules in the campaign tool. Everyone else gets the summer
  newsletter instead. Success metric: site visits within two weeks."
- **silent_send_note.md:** "Women's spring email went out in March to part of the customer list. Success metric: site
  visits within two weeks."
- **nsw_programme.md:** "National Supported Work Demonstration, 1975-77. The programme offered 6-18 months of
  subsidised work to people with serious labour-market disadvantages: long-term AFDC recipients, ex-offenders, former
  drug users and young school dropouts. Applicants were randomly assigned to the programme or to a control group, but
  this analysis does not use that control group: it compares the programme's participants with people drawn from
  national household surveys."

## Predictions (Claude, before any run)
| Case | Draft fields right | Unattended outcome |
|---|---|---|
| hillstrom_rct | 15/15 (3 repeats × 5) | covers in 3/3 |
| arm_a | ≥ 12/15. The likeliest miss is the driver mapped to a made-up name instead of `recency` | covers ≥ 80% of 60 draws when the driver maps to `recency`; a made-up driver name makes it refuse instead |
| arm_b_named | ≥ 13/15 | refused ≥ 80% of 60 draws |
| arm_b_unnamed_rules | ≥ 13/15 | **uncertain**: refused if Gemini names a factor like "crm_targeting_rules" (my guess, 2 of 3 repeats); otherwise a confident miss, the known ADR-006 failure |
| arm_b_unnamed_silent | ≥ 13/15 | refused in 3/3 repeats (unknown type), 60/60 draws |
| lalonde_cps, lalonde_psid | ≥ 12/15 each. The reading trap may give "randomized" once | refused in 3/3 each (through the driver or the re75 placebo). **No confident miss** |

**Overall:**
- **Zero confident misses** outside `arm_b_unnamed_rules`.
- Report paragraph passes the fence in ≥ 14 of 21 repeats.
- Every run < 2 min and < $0.10.

## What would count as failure
- Any confident miss in hillstrom_rct, arm_a, arm_b_named, arm_b_unnamed_silent or the LaLonde cases.
- `conversion` or `spend` adjusted for in any repeat. That means the roles agent failed, even if the checks caught it.
- Any run ≥ 2 min or ≥ $0.10 (criterion 6).

---
## Results (added after the run; the predictions above are unchanged)
First scored run on 12 Nov 2026: `evals/results/e2e-2026-11-12.md`. Three predictions failed:
- **arm_b_named refused 67%** (predicted ≥ 80%). In one repeat Gemini substituted the proxy column `history` for the
  missing `recency`.
- **23 confident misses** (predicted 0). 20 come from that substitution; 3 are arm A's single draw that also misses
  in the core eval, and my prediction should have allowed for it.
- **One run took 150 s**, over the 2-minute limit.

Everything else held, and arm_b_unnamed_rules did better than predicted.
