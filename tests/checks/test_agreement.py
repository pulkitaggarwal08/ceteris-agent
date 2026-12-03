"""ADR-015 prediction 1: the model-agreement check warns on nonlinear confounding only."""

import numpy as np
import pandas as pd

from ceteris.checks.agreement import model_agreement_check
from ceteris.methods.adjustment import aipw


def data(kind: str, n=2000, seed=0):
    rng = np.random.default_rng(seed)
    x = rng.normal(size=n)
    f = x**2 - 1 if kind == "quadratic" else x  # who got it depends on x (squared or linear)
    t = rng.binomial(1, 1 / (1 + np.exp(-1.5 * f)))
    y = 1.0 * t + 2 * f + rng.normal(size=n)  # true effect 1.0
    return pd.DataFrame({"x": x, "t": t, "y": y})


def check(df):
    lin = aipw(df, t="t", y="y", covariates=["x"], estimand="ATE", seed=0).estimate
    return lin, model_agreement_check(df, "t", "y", ["x"], "ATE", 0, lin)


def test_quadratic_confounding_warns():
    lin, r = check(data("quadratic"))
    assert not (lin.ci_low <= 1.0 <= lin.ci_high)  # the linear answer misses the truth
    assert r.status == "warn" and "gradient-boosted" in r.detail


def test_linear_confounding_passes():
    _, r = check(data("linear"))
    assert r.status == "pass"
