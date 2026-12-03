"""Covariate balance after weighting: the largest absolute standardised mean difference (SMD)."""

import numpy as np
import pandas as pd

from ceteris.checks._thresholds import (
    PERM_DRAWS,
    PERM_P_FAIL,
    PERM_P_WARN,
    SMD_FAIL,
    SMD_WARN,
)
from ceteris.methods._common import design_matrix
from ceteris.schema import CheckResult, Estimand


def _weights(e: np.ndarray | None, t: np.ndarray, estimand: Estimand) -> np.ndarray:
    if e is None:
        return np.ones_like(t, dtype=float)
    if estimand == "ATE":
        return np.where(t == 1, 1 / e, 1 / (1 - e))
    return np.where(t == 1, 1.0, e / (1 - e))


def balance_check(
    df: pd.DataFrame,
    treatment: np.ndarray,
    covariates: list[str],
    propensity: np.ndarray | None,
    estimand: Estimand,
    permutation_seed: int | None = None,
) -> CheckResult:
    """propensity=None means unweighted (used for randomised rollouts).

    With `permutation_seed` (randomised rollouts, ADR-012) the imbalance is judged against
    re-randomising the same people, not against a fixed cut-off."""
    x = pd.get_dummies(df[covariates], drop_first=True, dtype=float)
    names = list(x.columns)
    xm = design_matrix(df, covariates)
    t = np.asarray(treatment, dtype=float)
    w = _weights(propensity, t, estimand)
    worst, worst_name = 0.0, ""
    for j, name in enumerate(names):
        col = xm[:, j]
        sd = np.sqrt((col[t == 1].var() + col[t == 0].var()) / 2)
        if sd == 0:
            continue
        m1 = np.average(col[t == 1], weights=w[t == 1])
        m0 = np.average(col[t == 0], weights=w[t == 0])
        smd = abs(m1 - m0) / sd
        if smd > worst:
            worst, worst_name = smd, name
    if permutation_seed is not None and propensity is None:
        p = _permutation_p(xm[:, : len(names)], t, worst, permutation_seed)
        status = "fail" if p < PERM_P_FAIL else "warn" if p < PERM_P_WARN else "pass"
        detail = (
            f"largest |SMD| is {worst:.3f} ({worst_name or 'none'}); {p:.0%} of "
            f"{PERM_DRAWS} re-randomisations of the same people are at least this uneven"
        )
        return CheckResult(name="balance", status=status, detail=detail, metric=float(worst))
    status = "fail" if worst > SMD_FAIL else "warn" if worst > SMD_WARN else "pass"
    detail = f"largest weighted |SMD| is {worst:.3f} ({worst_name or 'none'})"
    return CheckResult(name="balance", status=status, detail=detail, metric=float(worst))


def _max_smd(x: np.ndarray, tm: np.ndarray) -> np.ndarray:
    """Largest unweighted |SMD| for each row of `tm` (a batch of 0/1 assignments), vectorised.
    Same formula as the loop above: pooled population variance, constant columns skipped."""
    n1 = tm.sum(axis=1, keepdims=True)
    n0 = x.shape[0] - n1
    s1, ss1 = tm @ x, tm @ (x * x)
    s0, ss0 = x.sum(axis=0) - s1, (x * x).sum(axis=0) - ss1
    m1, m0 = s1 / n1, s0 / n0
    v1, v0 = ss1 / n1 - m1**2, ss0 / n0 - m0**2
    sd = np.sqrt(np.clip((v1 + v0) / 2, 0, None))
    with np.errstate(divide="ignore", invalid="ignore"):
        smd = np.where(sd > 1e-12, np.abs(m1 - m0) / sd, 0.0)
    return smd.max(axis=1)


def _permutation_p(x: np.ndarray, t: np.ndarray, observed: float, seed: int) -> float:
    """Share of label shuffles at least as imbalanced as the real split (+1 smoothing)."""
    rng = np.random.default_rng(seed)
    hits, done = 0, 0
    while done < PERM_DRAWS:
        b = min(50, PERM_DRAWS - done)
        tm = np.stack([rng.permutation(t) for _ in range(b)])
        hits += int((_max_smd(x, tm) >= observed - 1e-12).sum())
        done += b
    return (hits + 1) / (PERM_DRAWS + 1)
