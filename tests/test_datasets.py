"""T3: dataset builders compute the truth from the data, never from a hardcoded number."""

import pandas as pd

from ceteris.datasets.hillstrom import prepare_hillstrom, rct_ate
from ceteris.datasets.lalonde import build_observational, experimental_att


def tiny_nsw():
    return pd.DataFrame(
        {
            "treat": [1, 1, 0, 0],
            "age": [20, 30, 25, 35],
            "education": [10, 12, 11, 9],
            "black": 1,
            "hispanic": 0,
            "married": 0,
            "nodegree": 1,
            "re74": 0.0,
            "re75": 0.0,
            "re78": [5000.0, 7000.0, 4000.0, 4000.0],
            "data_id": "Dehejia-Wahba Sample",
        }
    )


def test_experimental_att_is_difference_in_means():
    assert experimental_att(tiny_nsw()) == 2000.0


def test_observational_uses_nsw_treated_and_external_controls():
    controls = tiny_nsw().assign(treat=0, re78=[1.0, 2.0, 3.0, 4.0])
    obs = build_observational(tiny_nsw(), controls)
    assert obs.treat.sum() == 2 and (obs.treat == 0).sum() == 4
    assert set(obs.re78[obs.treat == 0]) == {1.0, 2.0, 3.0, 4.0}


def test_hillstrom_prepare_and_truth():
    raw = pd.DataFrame(
        {
            "recency": [1, 2, 3, 4, 5, 6],
            "history_segment": "x",
            "history": [10.0] * 6,
            "mens": 1,
            "womens": 0,
            "zip_code": ["Urban", "Rural", "Surburban"] * 2,
            "newbie": 0,
            "channel": ["Web", "Phone"] * 3,
            "segment": ["Womens E-Mail", "No E-Mail", "Mens E-Mail"] * 2,
            "visit": [1, 0, 1, 1, 0, 0],
            "conversion": 0,
            "spend": 0.0,
        }
    )
    df = prepare_hillstrom(raw)
    assert set(df.treatment) == {0, 1} and len(df) == 4  # men's arm dropped
    assert "segment" not in df.columns and "history_segment" not in df.columns
    assert rct_ate(df) == 1.0 - 0.0
