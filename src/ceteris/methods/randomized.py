# ruff: noqa: E501
"""Difference in means for randomised rollouts, with a range that holds up when one group is small (ADR-062).

- Yes/no results: Newcombe's (1998) hybrid score interval. With no conversions in a small group the usual interval
  takes that group's spread to be zero and is far too sure.
- Amounts: the usual (Welch) t statistic, judged against `DRAWS` reshuffles of who got it instead of a normal curve.
  A few big spenders and a 5% group make the normal curve wrong in up to a fifth of no-effect launches.
"""

import numpy as np
import pandas as pd

from ceteris.methods._common import Z_95, binary_treatment, require_complete
from ceteris.schema import Estimate

DRAWS = 999
EVEN = 1.5  # groups this close in size, and
ENOUGH = (
    200  # this big: the skew cancels, so the normal curve is right and the reshuffles are skipped
)


def _wilson(k: int, n: int) -> tuple[float, float]:
    p, z2 = k / n, Z_95**2
    mid = (p + z2 / (2 * n)) / (1 + z2 / n)
    half = Z_95 * np.sqrt(p * (1 - p) / n + z2 / (4 * n * n)) / (1 + z2 / n)
    return mid - half, mid + half


def newcombe(k1: int, n1: int, k0: int, n0: int) -> tuple[float, float]:
    """95% range for the difference between two shares."""
    p1, p0 = k1 / n1, k0 / n0
    (l1, u1), (l0, u0) = _wilson(k1, n1), _wilson(k0, n0)
    d = p1 - p0
    return (
        float(d - np.sqrt((p1 - l1) ** 2 + (u0 - p0) ** 2)),
        float(d + np.sqrt((u1 - p1) ** 2 + (p0 - l0) ** 2)),
    )


def _critical(y: np.ndarray, n1: int, seed: int) -> tuple[float, float]:
    """The middle 95% of the t statistic when who got it is reshuffled."""
    n = len(y)
    s = min(n1, n - n1)
    sign = 1 if s == n1 else -1
    y = y - y.mean()
    y2 = y * y
    total, total2 = y.sum(), y2.sum()
    rng = np.random.default_rng(seed)
    t = np.empty(DRAWS)
    for i in range(DRAWS):
        pick = rng.choice(n, s, replace=False, shuffle=False)
        a, a2 = y[pick].sum(), y2[pick].sum()
        ma, mb = a / s, (total - a) / (n - s)
        va = max(0.0, a2 / s - ma * ma) / (s - 1)
        vb = max(0.0, (total2 - a2) / (n - s) - mb * mb) / (n - s - 1)
        se = np.sqrt(va + vb)
        t[i] = sign * (ma - mb) / se if se > 0 else 0.0
    lo, hi = np.quantile(t, [0.025, 0.975])
    return min(float(lo), 0.0), max(float(hi), 0.0)


def difference_in_means(df: pd.DataFrame, t: str, y: str, seed: int = 0) -> Estimate:
    require_complete(df, [t, y])
    tr = binary_treatment(df, t)
    yv = df[y].to_numpy(dtype=float)
    y1, y0 = yv[tr == 1], yv[tr == 0]
    n1, n0 = len(y1), len(y0)
    value = float(y1.mean() - y0.mean())
    if set(np.unique(yv)) <= {0.0, 1.0}:
        low, high = newcombe(int(y1.sum()), n1, int(y0.sum()), n0)
    else:
        se = np.sqrt(y1.var(ddof=1) / n1 + y0.var(ddof=1) / n0)
        lo, hi = -Z_95, Z_95
        if min(n1, n0) < ENOUGH or max(n1, n0) > EVEN * min(n1, n0):
            lo, hi = _critical(yv, n1, seed)
        low, high = value - hi * se, value - lo * se
    return Estimate(
        estimand="ATE",
        value=value,
        ci_low=min(float(low), value),
        ci_high=max(float(high), value),
        n_treated=n1,
        n_control=n0,
        method="difference_in_means",
    )
