"""Model agreement (ADR-015, ADR-010 D3): does a flexible model give a clearly different answer?

Warn-only. Linear AIPW can be badly wrong when confounding is nonlinear even though its other checks
pass; a gradient-boosted fit on the same folds and seed is a cheap second opinion.
"""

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
) -> CheckResult:
    # One thread: the histogram GBM oversubscribes cores (25 s -> 2.6 s on 21,000 rows).
    with threadpool_limits(limits=1):
        flex = aipw(
            df, t=t, y=y, covariates=covariates, estimand=estimand, seed=seed, learner="gbm"
        )
    f = flex.estimate
    overlap = f.ci_low <= linear.ci_high and linear.ci_low <= f.ci_high
    detail = (
        f"linear models give {linear.value:.4g} ({linear.ci_low:.4g} to {linear.ci_high:.4g}); "
        f"a gradient-boosted fit gives {f.value:.4g} ({f.ci_low:.4g} to {f.ci_high:.4g})"
    )
    return CheckResult(
        name="model_agreement",
        status="pass" if overlap else "warn",
        detail=detail,
        metric=float(f.value - linear.value),
    )
