"""The second kind of model (ADR-015, ADR-062): it stops what the straight-line model gets wrong."""

import re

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
    return lin, model_agreement_check(df, "t", "y", ["x"], "ATE", 0, lin)[0]


def test_a_disagreement_vetoes_and_never_leaks_the_other_answer():
    lin, r = check(data("quadratic"))
    assert not (lin.ci_low <= 1.0 <= lin.ci_high)  # the linear answer misses the truth
    assert r.status == "fail" and "gradient-boosted" in r.detail
    assert not re.search(r"\d\.\d", r.detail)


def test_linear_confounding_passes():
    _, r = check(data("linear"))
    assert r.status == "pass"
