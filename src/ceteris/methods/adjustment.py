# ruff: noqa: E501
"""AIPW (augmented inverse-propensity weighting, "doubly robust") with K-fold cross-fitting.

For opt-in or targeted rollouts where every confounder was measured BEFORE treatment. It is
consistent if either the propensity model or the outcome model is right. The CI comes from the
influence function, so no bootstrap is needed for the point CI.

    ATE:  psi_i = m1 - m0 + T(Y - m1)/e - (1 - T)(Y - m0)/(1 - e)
    ATT:  ATT   = sum[ T(Y - m0) - (1 - T) e/(1 - e) (Y - m0) ] / sum T
          phi_i = [ T(Y - m0) - (1 - T) e/(1 - e) (Y - m0) - T*ATT ] / mean(T)

References: Robins, Rotnitzky & Zhao (1994); Chernozhukov et al. (2018) for cross-fitting.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier, HistGradientBoostingRegressor
from sklearn.linear_model import LinearRegression, LogisticRegression
from sklearn.model_selection import StratifiedKFold
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.tree import DecisionTreeRegressor

from ceteris.methods._common import (
    Z_95,
    binary_treatment,
    design_matrix,
    flexible_design,
    require_complete,
)
from ceteris.schema import Estimate

Learner = Literal["linear", "gbm"]

DEFAULT_FOLDS = 5  # config.toml [aipw] folds
DEFAULT_CLIP = 0.01  # config.toml [aipw] propensity_clip; standard trimming bound


LEAVES = 12  # at most this many kinds of customer in the learned rule
LEAF_ROWS = 30  # each with at least this many customers
SURE = 12.0  # how clear a split has to be (chi-squared), high because every cut is tried


def _rule(raw: np.ndarray, target: np.ndarray, train: np.ndarray) -> np.ndarray:
    """People are picked by rules: "under 27 and on Android". A small tree finds such a rule in the training customers
    only, and says which part of it each customer falls in (ADR-063). One column for each part."""
    tree = DecisionTreeRegressor(
        max_leaf_nodes=LEAVES,
        min_samples_leaf=LEAF_ROWS,
        min_impurity_decrease=SURE * target[train].var() / len(train),
        random_state=0,
    ).fit(raw[train], target[train])
    leaf = tree.apply(raw)
    return (leaf[:, None] == np.unique(leaf)[1:]).astype(float)


@dataclass(frozen=True)
class AIPWResult:
    estimate: Estimate
    propensity: np.ndarray  # out-of-fold, after clipping; reused by the overlap/balance checks
    raw_propensity: np.ndarray  # out-of-fold, before clipping
    n_clipped: int
    residual: np.ndarray  # the outcome minus what people like them had without the launch


def _models(learner: Learner, seed: int):
    if learner == "linear":
        ps = make_pipeline(StandardScaler(), LogisticRegression(max_iter=2000))
        return ps, LinearRegression
    ps = HistGradientBoostingClassifier(random_state=seed)
    return ps, lambda: HistGradientBoostingRegressor(random_state=seed)


def aipw(
    df: pd.DataFrame,
    t: str,
    y: str,
    covariates: list[str],
    estimand: Literal["ATE", "ATT"],
    seed: int,
    folds: int = DEFAULT_FOLDS,
    clip: float = DEFAULT_CLIP,
    learner: Learner = "linear",
    flexible: bool = False,
    reasons: Sequence[str] = (),
) -> AIPWResult:
    """`flexible` adds the squared, logged and coded terms of `flexible_design` (ADR-062), and `reasons` the pairs of
    traits that decided who got it (ADR-063). Boosted trees don't need
    them, and the dated-launch method was validated without them."""
    if not covariates:
        raise ValueError("AIPW needs at least one pre-treatment covariate")
    require_complete(df, [t, y, *covariates])
    tr = binary_treatment(df, t)
    yv = df[y].to_numpy(dtype=float)
    x = (
        flexible_design(df, covariates, reasons).matrix()
        if flexible
        else design_matrix(df, covariates)
    )
    n = len(yv)

    e_raw = np.empty(n)
    m0 = np.empty(n)
    m1 = np.empty(n)
    raw = design_matrix(df, list(reasons)) if flexible and reasons else None
    base = x
    cv = StratifiedKFold(n_splits=folds, shuffle=True, random_state=seed)
    for train, test in cv.split(x, tr):
        ps, reg = _models(learner, seed)
        if raw is not None:
            # One rule for who got it, and one for the result without the launch.
            x = np.hstack([base, _rule(raw, tr, train), _rule(raw, yv, train[tr[train] == 0])])
        ps.fit(x[train], tr[train])
        e_raw[test] = ps.predict_proba(x[test])[:, 1]
        tr_train = tr[train]
        c_idx, t_idx = train[tr_train == 0], train[tr_train == 1]
        m0[test] = reg().fit(x[c_idx], yv[c_idx]).predict(x[test])
        if estimand == "ATE":
            m1[test] = reg().fit(x[t_idx], yv[t_idx]).predict(x[test])

    if estimand == "ATT":
        # ATT weights controls by e/(1-e): a control with tiny e should get ~0 weight, so only the
        # upper tail is clipped. Raising the lower tail would add weight to irrelevant controls.
        e = np.minimum(e_raw, 1 - clip)
        n_clipped = int((e_raw > 1 - clip).sum())
    else:
        e = np.clip(e_raw, clip, 1 - clip)
        n_clipped = int(((e_raw < clip) | (e_raw > 1 - clip)).sum())

    if estimand == "ATE":
        psi = m1 - m0 + tr * (yv - m1) / e - (1 - tr) * (yv - m0) / (1 - e)
        value = psi.mean()
        se = psi.std(ddof=1) / np.sqrt(n)
    else:
        p = tr.mean()
        core = tr * (yv - m0) - (1 - tr) * e / (1 - e) * (yv - m0)
        value = core.sum() / tr.sum()
        phi = (core - tr * value) / p
        se = np.sqrt(np.mean(phi**2) / n)

    est = Estimate(
        estimand=estimand,
        value=float(value),
        ci_low=float(value - Z_95 * se),
        ci_high=float(value + Z_95 * se),
        n_treated=int(tr.sum()),
        n_control=int(n - tr.sum()),
        method=f"aipw_{learner}",
    )
    return AIPWResult(
        estimate=est, propensity=e, raw_propensity=e_raw, n_clipped=n_clipped, residual=yv - m0
    )
