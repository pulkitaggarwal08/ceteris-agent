# ruff: noqa: E501
"""Two-period difference-in-differences on a wide table (ADR-013).

ATT = mean change (outcome - baseline) among units that got the launch, minus the mean change among
units that didn't, with a Welch (unequal-variance) 95% range. Deterministic.
"""

import numpy as np
import pandas as pd
from scipy.stats import t as student_t

from ceteris.methods._common import Z_95, binary_treatment, require_complete
from ceteris.schema import Estimate


def difference_in_differences(df: pd.DataFrame, t: str, y: str, baseline: str) -> Estimate:
    require_complete(df, [t, y, baseline])
    tr = binary_treatment(df, t)
    d = df[y].to_numpy(dtype=float) - df[baseline].to_numpy(dtype=float)
    d1, d0 = d[tr == 1], d[tr == 0]
    value = d1.mean() - d0.mean()
    se = np.sqrt(d1.var(ddof=1) / len(d1) + d0.var(ddof=1) / len(d0))
    return Estimate(
        estimand="ATT",
        value=float(value),
        ci_low=float(value - Z_95 * se),
        ci_high=float(value + Z_95 * se),
        n_treated=len(d1),
        n_control=len(d0),
        method="difference_in_differences",
    )


def whole_groups(df: pd.DataFrame, t: str, group: str) -> bool:
    """Whether each group got the launch as a whole or not at all, with enough groups to measure their drift."""
    if not group or group not in df.columns:
        return False
    got = df.groupby(group)[t].agg(["min", "max"])
    return bool((got["min"] == got["max"]).all()) and len(got) >= 6


def group_half_width(change: np.ndarray, df: pd.DataFrame, t: str, group: str) -> float:
    """Half of a 95% range that treats each group, not each customer, as one piece of evidence (ADR-062): a t interval
    on the groups' average changes. `change` is already adjusted for the customers' traits."""
    g = pd.DataFrame({"d": change, "t": df[t].to_numpy(), "g": df[group].to_numpy()})
    means = g.groupby("g").agg(d=("d", "mean"), t=("t", "first"))
    a, b = means.d[means.t == 1], means.d[means.t == 0]
    dof = len(means) - 2
    pooled = (((a - a.mean()) ** 2).sum() + ((b - b.mean()) ** 2).sum()) / dof
    return float(student_t.ppf(0.975, dof) * np.sqrt(pooled * (1 / len(a) + 1 / len(b))))


def widen(e: Estimate, half: float) -> Estimate:
    """The same estimate with a range at least `half` wide on each side."""
    return e.model_copy(
        update={"ci_low": min(e.ci_low, e.value - half), "ci_high": max(e.ci_high, e.value + half)}
    )
