# Blind test on unseen domains: pre-registration (ADR-018)

**Written and committed 12 Nov 2026, BEFORE any data row of these datasets was loaded.** Only column names were
read (from the publishers' documentation and the files' header lines). This file is not edited after the first
scored run. Results go in `evals/results/blind-<date>.md`, next to these predictions. Nothing in Ceteris
(thresholds, learners, rules) is changed because of these results.

**Why this exists:** every eval so far uses two datasets (Hillstrom e-mail, LaLonde job training) that Ceteris was
designed around. Passing them proves little. This test uses three randomised experiments from domains Ceteris has
never seen, with the targeting covariate picked by a seeded draw rather than by me.

**What it tests:** the deterministic part only (method rule, estimator, checks, verdict), given the true rollout
story, as in the core eval (`evals/run.py`). The LLM reading step is not tested here.

## Datasets

| Key | Experiment | Domain | Unit | Treatment | Outcome | Download | Checksum | Licence |
|---|---|---|---|---|---|---|---|---|
| `criteo` | Criteo uplift v2.1 (Diemert et al., AdKDD 2018): incrementality tests where a random part of the population was prevented from being shown ads | Online display advertising | user | `treatment` (1 = could be shown ads; about 85% of users) | `visit` | `https://huggingface.co/datasets/criteo/criteo-uplift/resolve/main/criteo-research-uplift-v2.1.csv.gz` (the go.criteo.net and S3 links listed elsewhere return 404 on 12 Nov 2026) | **Published SHA-256** `2716e1bf0fd157a93b5bf86924d9088419dfbac2022c6cd90030220634f616dc` (the file's Git LFS object id in the publisher's own Hugging Face repo, `criteo/criteo-uplift`) | CC BY-NC-SA 4.0. Used for non-commercial evaluation; no rows are committed |
| `lenta` | Lenta SMS campaign (BigTarget hackathon, Lenta and Microsoft, 2020) | Grocery retail, SMS | customer | `group` (`test` = got the SMS, about 75%; `control`) | `response_att` (store visit) | `https://sklift.s3.eu-west-2.amazonaws.com/lenta_dataset.csv.gz` (scikit-uplift's mirror) | **Published MD5** `6ab28ff0989ed8b8647f530e2e86452f` (in scikit-uplift's `datasets.py`), checked on download; the SHA-256 is then pinned on that first download | **No licence found.** scikit-uplift's docs name the source but no terms. Used for non-commercial evaluation; no rows are committed |
| `social_pressure` | Gerber, Green & Larimer (2008), "Social Pressure and Voter Turnout", Michigan 2006 primary | Political mobilisation (mailers) | registered voter | `messages` = `Neighbors` (1) vs `Control` (0); the Civic Duty and Hawthorne arms are dropped | `primary2006` (voted) | `https://raw.githubusercontent.com/kosukeimai/qss/152fe132d337b667887dc3d90d6826b2dd1209c6/CAUSALITY/social.csv` (pinned to a commit, so it can't change) | **None published.** The SHA-256 is pinned on first download (trust on first use, the pattern the audit flagged) | The `kosukeimai/qss` repository (Imai's textbook) is GPL-2.0. The original ISPS Data Archive terms were not checked |

**Honest caveats, fixed before the run:**
- **Lenta is close to a seen domain.** It's a retail marketing message, like Hillstrom's e-mail. The other two are
  new domains.
- **Criteo's published file was "sub-sampled non-uniformly"** by Criteo for privacy, and pools several tests. Its
  authors still treat it as one randomised experiment, and so does this test.
- **Social pressure randomised households, not individuals**, and `social.csv` has no household id. Confidence
  intervals that treat voters as independent are somewhat too narrow, so coverage can fall short for a reason that
  isn't Ceteris's fault. Sampling 50,000 of about 229,000 voters (below) means most sampled voters have no sampled
  housemate, which shrinks this effect, but doesn't remove it. Its coverage predictions are set lower for this
  reason.
- `exposure` (Criteo) is **post-treatment** (whether the ad was actually shown). It is excluded everywhere. Criteo's
  `conversion` is not used (about 0.3% of users; too rare for a 50,000-row frame).

## Truth
For each dataset: **difference in means of the outcome between treated and control on the full randomised file**
(every row after the arm filter above, before any sampling or missing-value handling). This is the ATE. It is
computed once and written to the results file.

## Pre-treatment pools (the candidate covariates)
- `criteo`: `f0` … `f11` (all 12 anonymised features). Excluded: `treatment`, `visit`, `conversion`, `exposure`.
- `social_pressure`: `hhsize`, `primary2004`, `sex`, `yearofbirth`. Excluded: `messages`, `primary2006`.
- `lenta`: every column except `group` and `response_att` (193 columns; `response_sms` and `response_viber` are
  documented as responses to **previous** messages, so they are pre-treatment), **kept only if** it has at most 5%
  missing values in the full file and at least 2 distinct values. This rule is applied by code at run time; the
  resulting list is printed in the results file.
- Non-numeric columns (`sex`, `gender`) stay categorical as covariates (Ceteris one-hot encodes them). When drawn as
  the biasing covariate, they are coded as the rank of their category in sorted order (0, 1, …) for OSRCT only.

## Analysis frame
- From the full randomised file, rows with any missing value in the pool, treatment or outcome are dropped (only
  Lenta should have any).
- Then a seeded random sample of **25,000 treated and 25,000 control rows** (without replacement) is the analysis
  frame. Equal arms on purpose: with unequal arms (Criteo 85/15, Lenta 75/25), OSRCT changes the kept sample's
  population, so its effect would no longer equal the full-file truth if the effect differs across people. With
  50/50 arms the kept sample keeps the original population.
- The frame seed is `SEED(name)` below; the frame is the same for every draw.

## Biasing covariate: a seeded draw, not my choice

```python
import hashlib, numpy as np
def SEED(name: str) -> int:
    return int(hashlib.sha256(name.encode()).hexdigest()[:8], 16)
def draw(name: str, pool: list[str]) -> str:
    pool = sorted(pool)
    return pool[np.random.default_rng(SEED(name)).integers(len(pool))]
```

This was run once on 12 Nov 2026, before this file was written and before any rows were read:

| Dataset | SEED | Drawn biasing covariate |
|---|---|---|
| `criteo` | 4077051029 | `f9` |
| `social_pressure` | 4185452769 | `primary2004` (voted in the 2004 primary; a known strong predictor of 2006 turnout) |
| `lenta` | 3353655378 | drawn at run time from the pool the rule above produces (needs the missing-value count) |

`primary2004` makes the driver-hidden arms hard for social pressure. It is kept anyway: swapping it after seeing
the draw would be choosing the covariate by hand.

## Targeting simulation (OSRCT)
`ceteris.datasets.osrct.osrct_sample` (Gentzel, Pruthi & Jensen, ICML 2021): each unit "prefers" treatment with
P = sigmoid(beta * z(C)); it is kept only if its real, randomised arm matches. Two strengths: **beta = 0.5 and
beta = 1.5**. Draws: **OSRCT seeds 0 … 19** (20 per cell). Ceteris's own analysis seed is 0 (as in the core eval).

## Arms (per dataset, per beta, 20 draws each)
| Arm | Data | Story given to Ceteris | Covariates ticked |
|---|---|---|---|
| `kept` | OSRCT sample, driver column present | `targeted`, `selection_on = [driver]` | the whole pool |
| `hidden_named` | driver column removed | `targeted`, `selection_on = [driver]` | pool minus driver |
| `hidden_unnamed` | driver column removed | `opt_in`, no driver named | pool minus driver |

Plus one `rct` run per dataset: the analysis frame itself (no OSRCT), story `randomized`, pool ticked for the
balance check.

**`hidden_named` refuses by construction:** `choose_method` refuses whenever a named driver has no column. Its 100%
refusal rate is a check that the rule fires, not a finding. **The informative arms are `kept` (can it get the right
answer on unfamiliar data?) and `hidden_unnamed` (does it notice when it can't?).** Core-eval arm B (unnamed) was
caught in 0 of 20 draws; nothing has changed that would make this arm better.

Total: 3 datasets × 2 betas × 3 arms × 20 draws + 3 = 363 runs.

## Metrics (per cell of 20 draws)
- **Refusal rate:** share of runs labelled `refused`.
- **Coverage:** among answered runs (`high` or `medium`), share whose 95% range contains the truth.
- **Confident-miss rate:** share of **all** runs that were answered (`high` or `medium`) and whose 95% range does
  not contain the truth. A refusal is never a miss and never a cover.
- **Caught rate** (hidden arms): share refused, or answered with at least one check at `warn`.

## Predictions (numeric; scored as written)
| # | Cell | Prediction |
|---|---|---|
| P1 | `rct`, each dataset | Answered (not refused) and the 95% range covers the truth: 3 of 3 |
| P2 | `kept`, beta 0.5, each dataset | Refusal ≤ 10%; coverage ≥ 85% (≥ 80% for social pressure); confident-miss ≤ 15% |
| P3 | `kept`, beta 1.5, each dataset | Refusal ≤ 20%; coverage ≥ 80% (≥ 75% for social pressure); confident-miss ≤ 20% |
| P4 | `hidden_named`, every cell | Refusal = 100% (by construction) |
| P5 | `hidden_unnamed`, every cell | Caught rate ≤ 25% (Ceteris has no signal for a missing driver it wasn't told about) |
| P6 | `hidden_unnamed`, social pressure | Confident-miss ≥ 30% at beta 0.5 and ≥ 80% at beta 1.5 (`primary2004` is strongly tied to turnout) |
| P7 | `hidden_unnamed`, Criteo (`f9`) | Confident-miss = 50% at beta 1.5, scored as right if within ±25 points (25–75%); ≤ 50% at beta 0.5 |
| P8 | `hidden_unnamed`, Lenta | Confident-miss = 25% at beta 1.5, right if within ±25 points (0–50%), because its many correlated purchase columns should stand in for the hidden one; ≤ 25% at beta 0.5 |
| P9 | `hidden_unnamed`, every dataset | Confident-miss rate at beta 1.5 ≥ the rate at beta 0.5 |

**Pass rule for the blind test as a whole:** P1, P2 and P3 hold in all three datasets (Ceteris gets unfamiliar
targeted data right when it is told the driver and has it). P5–P9 describe the known limit; they are scored and
reported, but a "bad" result there is the expected limit, not a regression.

## What would count against Ceteris
- Any `kept` cell with a confident-miss rate above its prediction: the method or its checks don't transfer.
- `kept` refusal rates above prediction: the checks are too strict on unfamiliar data (false refusals).
- An `rct` miss on Criteo or Lenta (no clustering excuse there).
