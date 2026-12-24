"""Placebo outcome: estimate the 'effect' on something measured BEFORE treatment.

The true effect on a pre-treatment outcome is zero. If the adjusted estimate's 95% CI excludes
zero, the adjustment is missing something. Without a pre-treatment outcome the check is
'unavailable', which never counts as a pass.
"""

from collections.abc import Sequence

import pandas as pd

from ceteris.methods.adjustment import aipw
from ceteris.schema import CheckResult, Estimand


def placebo_check(
    df: pd.DataFrame,
    t: str,
    placebo_outcome: str | None,
    covariates: list[str],
    estimand: Estimand,
    seed: int,
    reasons: Sequence[str] = (),
) -> CheckResult:
    if placebo_outcome is None:
        return CheckResult(
            name="placebo", status="unavailable", detail="no pre-treatment outcome chosen"
        )
    cov = [c for c in covariates if c != placebo_outcome]
    est = aipw(
        df,
        t=t,
        y=placebo_outcome,
        covariates=cov,
        estimand=estimand,
        seed=seed,
        flexible=True,
        reasons=reasons,
    ).estimate
    ok = est.ci_low <= 0 <= est.ci_high
    detail = (
        f"effect on pre-treatment '{placebo_outcome}' is {est.value:.4g} "
        f"[{est.ci_low:.4g}, {est.ci_high:.4g}]; should be 0"
    )
    return CheckResult(
        name="placebo", status="pass" if ok else "fail", detail=detail, metric=est.value
    )
