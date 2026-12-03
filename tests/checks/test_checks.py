"""T5: each critic check passes on clean data and fires on the failure it exists to catch."""

import numpy as np
import pandas as pd

from ceteris.checks.balance import balance_check
from ceteris.checks.overlap import overlap_check
from ceteris.checks.placebo import placebo_check
from ceteris.checks.sensitivity import robustness_value, sensitivity_check


def sig(x):
    return 1 / (1 + np.exp(-x))


def data(n=4000, strength=0.8, seed=0):
    rng = np.random.default_rng(seed)
    x1, x2 = rng.normal(size=(2, n))
    e = sig(strength * x1 + 0.3 * x2)
    t = rng.binomial(1, e)
    pre = x1 + rng.normal(size=n)  # a pre-treatment outcome: the true effect on it is 0
    y = 1.0 * t + 2 * x1 + x2 + rng.normal(size=n)
    return pd.DataFrame({"x1": x1, "x2": x2, "pre": pre, "t": t, "y": y}), e


# overlap
def test_overlap_passes_with_mild_selection():
    df, e = data()
    assert overlap_check(e, df.t.to_numpy(), "ATE").status == "pass"


def test_overlap_fails_ate_under_extreme_selection():
    df, e = data(strength=5)
    assert overlap_check(e, df.t.to_numpy(), "ATE").status == "fail"


def test_overlap_att_ignores_controls_near_zero():
    t = np.array([1] * 100 + [0] * 900)
    e = np.concatenate([np.full(100, 0.5), np.full(900, 0.001)])
    assert overlap_check(e, t, "ATE").status == "fail"
    assert overlap_check(e, t, "ATT").status == "pass"


def test_overlap_att_fails_when_treated_have_no_comparable_controls():
    t = np.array([1] * 100 + [0] * 900)
    e = np.concatenate([np.full(100, 0.99), np.full(900, 0.3)])
    assert overlap_check(e, t, "ATT").status == "fail"


# balance
def test_balance_passes_with_true_weights():
    df, e = data(n=20000)
    r = balance_check(df, df.t.to_numpy(), ["x1", "x2"], e, "ATE")
    assert r.status == "pass"


def test_balance_fails_with_no_weighting():
    df, _ = data(n=20000, strength=1.5)
    r = balance_check(df, df.t.to_numpy(), ["x1", "x2"], None, "ATE")
    assert r.status == "fail" and r.metric > 0.25


# placebo
def test_placebo_unavailable_without_a_pre_treatment_outcome():
    df, _ = data()
    r = placebo_check(df, "t", None, ["x1", "x2"], "ATE", seed=0)
    assert r.status == "unavailable"


def test_placebo_passes_when_adjustment_is_sufficient():
    df, _ = data()
    assert placebo_check(df, "t", "pre", ["x1", "x2"], "ATE", seed=0).status == "pass"


def test_placebo_fails_when_a_confounder_is_missing():
    df, _ = data()
    assert placebo_check(df, "t", "pre", ["x2"], "ATE", seed=0).status == "fail"


# sensitivity
def test_robustness_value_formula():
    # Cinelli & Hazlett (2020): RV = (sqrt(f^4 + 4 f^2) - f^2) / 2, f = |t| / sqrt(dof)
    f = 0.2
    assert (
        abs(robustness_value(t_stat=0.2 * 10, dof=100) - (np.sqrt(f**4 + 4 * f**2) - f**2) / 2)
        < 1e-12
    )


def test_sensitivity_warns_when_an_observed_covariate_could_explain_it_away():
    rng = np.random.default_rng(1)
    n = 3000
    x = rng.normal(size=n)
    t = rng.binomial(1, sig(2 * x))
    y = 0.05 * t + 2 * x + rng.normal(size=n)  # tiny effect, strong covariate
    df = pd.DataFrame({"x": x, "t": t, "y": y})
    assert sensitivity_check(df, "t", "y", ["x"]).status == "warn"


def test_sensitivity_passes_for_a_large_effect():
    rng = np.random.default_rng(2)
    n = 3000
    x = rng.normal(size=n)
    t = rng.binomial(1, sig(0.3 * x))
    df = pd.DataFrame({"x": x, "t": t, "y": 3 * t + 0.3 * x + rng.normal(size=n)})
    r = sensitivity_check(df, "t", "y", ["x"])
    assert r.status == "pass" and r.metric > 0.3
