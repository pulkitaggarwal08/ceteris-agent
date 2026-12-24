# ruff: noqa: E501
"""Overlap (positivity): are there comparable units on both sides?

ATE needs overlap for everyone. ATT only needs comparable controls for the treated, so controls
with near-zero propensity are harmless there; treated units with propensity near 1 are not.
"""

import numpy as np

from ceteris.checks._thresholds import OVERLAP_HIGH, OVERLAP_LOW, OVERLAP_MAX_SHARE
from ceteris.schema import CheckResult, Estimand


def overlap_check(
    propensity: np.ndarray,
    treatment: np.ndarray,
    estimand: Estimand,
    low: float = OVERLAP_LOW,
    high: float = OVERLAP_HIGH,
    max_share: float = OVERLAP_MAX_SHARE,
) -> CheckResult:
    e = np.asarray(propensity, dtype=float)
    t = np.asarray(treatment, dtype=float)
    if estimand == "ATE":
        share = float(((e < low) | (e > high)).mean())
        what = f"{share:.1%} of all units have propensity outside [{low}, {high}]"
    else:
        # When most people got it, a high chance of getting it is ordinary. Judge it against the split (ADR-062).
        odds = high / (1 - high) * max(1.0, t.sum() / max(1.0, (1 - t).sum()))
        high = float(odds / (1 + odds))
        share = float((e[t == 1] > high).mean())
        w = e[t == 0] / (1 - np.minimum(e[t == 0], high))
        ess = float(w.sum() ** 2 / (w**2).sum()) if w.sum() > 0 else 0.0
        what = (
            f"{share:.1%} of treated units have propensity > {high:.3g}; "
            f"effective number of comparison controls is {ess:.0f}"
        )
    status = "fail" if share > max_share else "pass"
    return CheckResult(name="overlap", status=status, detail=what, metric=share)
