# ruff: noqa: E501
"""Group placebo for launches to whole groups on a date (handoff T2, ADR-023).

When a launch went to whole groups (markets, platforms), there are only as many independent comparisons as groups.
This check pretends each untreated group was launched, compares it with the remaining untreated groups using the
same adjusted before/after estimator (point estimate only), and asks whether the real estimate stands out from those
placebo estimates. If it sits inside their middle 90%, ordinary group-to-group drift could explain it: fail.
"""

import numpy as np
import pandas as pd

from ceteris.methods.adjustment import aipw
from ceteris.schema import CheckResult

MIN_PLACEBO_GROUPS = 5
MAX_PLACEBO_GROUPS = 30
CHANGE = "\x00change"


def _estimate(df: pd.DataFrame, t: str, y: str, base: str, covs: list[str], seed: int) -> float:
    work = df.assign(**{CHANGE: df[y] - df[base]})
    if covs:
        return float(
            aipw(work, t=t, y=CHANGE, covariates=covs, estimand="ATT", seed=seed).estimate.value
        )
    d = work[CHANGE].to_numpy(dtype=float)
    tr = work[t].to_numpy(dtype=float)
    return float(d[tr == 1].mean() - d[tr == 0].mean())


def group_placebo(
    df: pd.DataFrame,
    treatment: str,
    outcome: str,
    baseline: str,
    group: str,
    covariates: list[str],
    real_estimate: float,
    seed: int,
) -> CheckResult:
    if not group or group not in df.columns:
        return CheckResult(
            name="group_placebo",
            status="unavailable",
            detail="no column names the launch groups, so group-to-group drift wasn't measured",
        )
    untreated = df[df[treatment] == 0]
    groups = sorted(untreated[group].dropna().unique(), key=str)
    if len(groups) < MIN_PLACEBO_GROUPS:
        return CheckResult(
            name="group_placebo",
            status="unavailable",
            detail=f"only {len(groups)} groups didn't get it; at least {MIN_PLACEBO_GROUPS} are needed",
        )
    rng = np.random.default_rng(seed)
    if len(groups) > MAX_PLACEBO_GROUPS:
        groups = list(rng.choice(np.array(groups, dtype=object), MAX_PLACEBO_GROUPS, replace=False))
    fake = []
    for g in groups:
        sub = untreated.assign(**{treatment: (untreated[group] == g).astype(int)})
        if sub[treatment].nunique() < 2:
            continue
        try:
            fake.append(_estimate(sub, treatment, outcome, baseline, covariates, seed))
        except ValueError:
            continue
    if len(fake) < MIN_PLACEBO_GROUPS:
        return CheckResult(
            name="group_placebo",
            status="unavailable",
            detail="too few placebo estimates could be computed",
        )
    lo, hi = np.quantile(fake, [0.05, 0.95])
    inside = lo <= real_estimate <= hi
    return CheckResult(
        name="group_placebo",
        status="fail" if inside else "pass",
        # A failed check vetoes the estimate, so its text must not reveal it, nor a range that holds it
        # (audit 15b). Found in the browser on 18 Nov 2026: the refusal headline quoted it.
        detail=(
            f"the real estimate doesn't stand out: it falls within the middle 90% of {len(fake)} pretend "
            "launches in groups that didn't get the change"
            if inside
            else f"pretending each of {len(fake)} untreated groups launched gives estimates whose middle "
            f"90% runs from {lo:.4g} to {hi:.4g}; the real estimate falls outside that band"
        ),
        metric=float(real_estimate),
    )
