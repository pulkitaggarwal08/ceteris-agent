"""T4: estimators recover known answers on simulated data.

These tests check that the CODE is correct. They are never evidence of real-world accuracy; that
comes only from the T7 eval on real RCT data (spec, Testing strategy).
"""

import numpy as np
import pandas as pd
import pytest

from ceteris.methods.adjustment import aipw
from ceteris.methods.randomized import difference_in_means


def sig(x):
    return 1 / (1 + np.exp(-x))


def randomized(n=4000, seed=0, effect=2.0):
    rng = np.random.default_rng(seed)
    t = rng.binomial(1, 0.5, n)
    y = effect * t + rng.normal(size=n)
    return pd.DataFrame({"t": t, "y": y})


def confounded(n=4000, seed=0):
    """Effect varies with x1, and treatment depends on x1, so ATT > ATE."""
    rng = np.random.default_rng(seed)
    x1, x2 = rng.normal(size=(2, n))
    plan = rng.choice(["free", "pro"], n)
    pro = (plan == "pro").astype(float)
    t = rng.binomial(1, sig(0.8 * x1 + 0.5 * x2 + 0.7 * pro - 0.3))
    tau = 1.0 + 1.0 * x1  # heterogeneous effect
    y = tau * t + 2.0 * x1 + 1.0 * x2 + 1.5 * pro + rng.normal(size=n)
    df = pd.DataFrame({"x1": x1, "x2": x2, "plan": plan, "t": t, "y": y})
    true_ate = 1.0  # E[1 + x1]
    true_att = float((tau[t == 1]).mean())
    return df, true_ate, true_att


def test_difference_in_means_covers_truth():
    est = difference_in_means(randomized(), t="t", y="y")
    assert est.estimand == "ATE" and est.method == "difference_in_means"
    assert est.ci_low < 2.0 < est.ci_high
    assert est.ci_high - est.ci_low < 0.2


def test_difference_in_means_rejects_non_binary_treatment():
    df = randomized().assign(t=lambda d: d.t * 2)
    with pytest.raises(ValueError):
        difference_in_means(df, t="t", y="y")


def test_aipw_ate_recovers_truth_where_naive_fails():
    df, ate, _ = confounded()
    naive = df.y[df.t == 1].mean() - df.y[df.t == 0].mean()
    assert abs(naive - ate) > 1.0
    res = aipw(df, t="t", y="y", covariates=["x1", "x2", "plan"], estimand="ATE", seed=0)
    assert res.estimate.ci_low < ate < res.estimate.ci_high


def test_aipw_att_targets_att_not_ate():
    df, ate, att = confounded()
    assert att - ate > 0.2  # premise: the simulation makes ATT and ATE differ
    res = aipw(df, t="t", y="y", covariates=["x1", "x2", "plan"], estimand="ATT", seed=0)
    assert res.estimate.estimand == "ATT"
    assert res.estimate.ci_low < att < res.estimate.ci_high
    assert abs(res.estimate.value - att) < abs(res.estimate.value - ate)


def test_aipw_returns_out_of_fold_propensities_for_checks():
    df, _, _ = confounded(n=1000)
    res = aipw(df, t="t", y="y", covariates=["x1", "x2", "plan"], estimand="ATE", seed=0)
    assert res.propensity.shape == (1000,)
    assert (res.propensity <= 0.99).all()


def test_att_ignores_lower_clip():
    """For ATT, controls with near-zero propensity must keep near-zero weight."""
    rng = np.random.default_rng(4)
    n = 6000
    x = rng.normal(size=n)
    t = rng.binomial(1, sig(3 * x - 3))
    df = pd.DataFrame({"x": x, "t": t, "y": 2 * t + x + rng.normal(size=n)})
    res = aipw(df, t="t", y="y", covariates=["x"], estimand="ATT", seed=0, clip=0.01)
    assert (res.raw_propensity < 0.01).sum() > 100  # premise: many tiny propensities
    assert (res.propensity < 0.01).sum() > 100  # they are NOT raised to the clip bound
    assert res.estimate.ci_low < 2.0 < res.estimate.ci_high


def test_aipw_counts_clipped_propensities():
    rng = np.random.default_rng(3)
    x = rng.normal(size=3000)
    t = rng.binomial(1, sig(4 * x))  # extreme selection
    df = pd.DataFrame({"x": x, "t": t, "y": t + x + rng.normal(size=3000)})
    res = aipw(df, t="t", y="y", covariates=["x"], estimand="ATE", seed=0)
    assert res.n_clipped > 0


def test_aipw_is_deterministic_by_seed():
    df, _, _ = confounded(n=1500)
    a = aipw(df, t="t", y="y", covariates=["x1", "x2", "plan"], estimand="ATT", seed=5)
    b = aipw(df, t="t", y="y", covariates=["x1", "x2", "plan"], estimand="ATT", seed=5)
    assert a.estimate == b.estimate


def test_aipw_rejects_missing_values():
    df, _, _ = confounded(n=500)
    df.loc[0, "x1"] = np.nan
    with pytest.raises(ValueError, match="missing"):
        aipw(df, t="t", y="y", covariates=["x1", "x2", "plan"], estimand="ATE", seed=0)


@pytest.mark.parametrize("estimand", ["ATE", "ATT"])
def test_aipw_ci_coverage_is_near_nominal(estimand):
    hits = 0
    sims = 40
    for s in range(sims):
        df, ate, att = confounded(n=1500, seed=100 + s)
        truth = ate if estimand == "ATE" else att
        e = aipw(df, t="t", y="y", covariates=["x1", "x2", "plan"], estimand=estimand, seed=s)
        hits += e.estimate.ci_low < truth < e.estimate.ci_high
    assert hits / sims >= 0.85
