# ruff: noqa: E501
"""Model agreement (ADR-015, ADR-062): does a flexible model give a clearly different answer?

Linear AIPW can be badly wrong when confounding is nonlinear even though its other checks pass; a
gradient-boosted fit on the same folds and seed is a cheap second opinion. A clear disagreement is a
veto: in simulation it meant the first answer was wrong, and it never fired on well-behaved data.
"""

import numpy as np
import pandas as pd
from threadpoolctl import threadpool_limits

from ceteris.methods.adjustment import aipw
from ceteris.schema import CheckResult, Estimand, Estimate


def model_agreement_check(
    df: pd.DataFrame,
    t: str,
    y: str,
    covariates: list[str],
    estimand: Estimand,
    seed: int,
    linear: Estimate,
) -> tuple[CheckResult, np.ndarray]:
    """The check, and the flexible model's chance of getting it for each person (for the overlap check)."""
    # One thread: the histogram GBM oversubscribes cores (25 s -> 2.6 s on 21,000 rows).
    with threadpool_limits(limits=1):
        flex = aipw(
            df, t=t, y=y, covariates=covariates, estimand=estimand, seed=seed, learner="gbm"
        )
    f = flex.estimate
    # Two good answers on the same people should differ by less than the less certain one's own uncertainty.
    half = max(f.ci_high - f.ci_low, linear.ci_high - linear.ci_low) / 2
    overlap = abs(f.value - linear.value) <= half
    if not overlap:  # a veto must not reveal the number it holds back (audit 15b)
        return CheckResult(
            name="model_agreement",
            status="fail",
            detail="a gradient-boosted fit gives a clearly different answer: further away than either range allows",
        ), flex.raw_propensity
    detail = (
        f"linear models give {linear.value:.4g} ({linear.ci_low:.4g} to {linear.ci_high:.4g}); "
        f"a gradient-boosted fit gives {f.value:.4g} ({f.ci_low:.4g} to {f.ci_high:.4g})"
    )
    return CheckResult(
        name="model_agreement",
        status="pass",
        detail=detail,
        metric=float(f.value - linear.value),
    ), flex.raw_propensity
