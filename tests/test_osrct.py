"""T3: OSRCT biased sampling turns an RCT into an observational dataset with a known answer."""

import numpy as np
import pandas as pd

from ceteris.datasets.osrct import osrct_sample


def fake_rct(n=20000, seed=0):
    rng = np.random.default_rng(seed)
    c = rng.normal(size=n)
    t = rng.binomial(1, 0.5, size=n)
    y = 1.0 * t + 2.0 * c + rng.normal(size=n)  # true ATE = 1
    return pd.DataFrame({"c": c, "x": rng.normal(size=n), "t": t, "y": y})


def naive(df):
    return df.loc[df.t == 1, "y"].mean() - df.loc[df.t == 0, "y"].mean()


def test_keeps_about_half_the_units():
    out = osrct_sample(fake_rct(), t="t", biasing_covariate="c", beta=1.5, seed=1)
    assert 0.4 < len(out) / 20000 < 0.6


def test_sample_is_biased_where_rct_is_not():
    rct = fake_rct()
    assert abs(naive(rct) - 1.0) < 0.1
    out = osrct_sample(rct, t="t", biasing_covariate="c", beta=1.5, seed=1)
    assert naive(out) - 1.0 > 1.0  # selecting on c (which raises y) inflates the naive gap


def test_deterministic_by_seed():
    rct = fake_rct()
    a = osrct_sample(rct, t="t", biasing_covariate="c", beta=1.5, seed=7)
    b = osrct_sample(rct, t="t", biasing_covariate="c", beta=1.5, seed=7)
    pd.testing.assert_frame_equal(a, b)


def test_hide_drops_the_biasing_covariate():
    out = osrct_sample(fake_rct(), t="t", biasing_covariate="c", beta=1.5, seed=1, hide=True)
    assert "c" not in out.columns and "x" in out.columns


def test_beta_zero_is_unbiased():
    out = osrct_sample(fake_rct(), t="t", biasing_covariate="c", beta=0.0, seed=1)
    assert abs(naive(out) - 1.0) < 0.15
