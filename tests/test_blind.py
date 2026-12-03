"""Blind-test harness (ADR-018) on synthetic tables: no network, no real data."""

import numpy as np
import pandas as pd

from evals.blind import data, run


def _social(n=60_000, seed=1):
    rng = np.random.default_rng(seed)
    msgs = rng.choice(["Control", "Neighbors", "Civic Duty"], size=n)
    p04 = rng.binomial(1, 0.4, n)
    y = rng.binomial(1, 0.25 + 0.3 * p04 + 0.08 * (msgs == "Neighbors"))
    return pd.DataFrame(
        {
            "sex": rng.choice(["female", "male"], n),
            "yearofbirth": rng.integers(1920, 1985, n),
            "primary2004": p04,
            "messages": msgs,
            "primary2006": y,
            "hhsize": rng.integers(1, 5, n),
        }
    )


def test_seeded_draws_match_the_preregistration():
    assert data.seed_for("criteo") == 4077051029
    assert data.draw_driver("criteo", [f"f{i}" for i in range(12)]) == "f9"
    pool = ["hhsize", "primary2004", "sex", "yearofbirth"]
    assert data.draw_driver("social_pressure", pool) == "primary2004"


def test_prepare_social_filters_arms_and_balances_the_frame(monkeypatch):
    monkeypatch.setattr(data, "PER_ARM", 5_000)
    raw = _social()
    p = data.prepare("social_pressure", raw)
    sub = raw[raw.messages.isin(["Neighbors", "Control"])]
    assert p.n_full == len(sub)
    assert p.frame.treatment.value_counts().to_dict() == {1: 5_000, 0: 5_000}
    t = (sub.messages == "Neighbors").astype(int)
    truth = sub.primary2006[t == 1].mean() - sub.primary2006[t == 0].mean()
    assert abs(p.truth - truth) < 1e-12  # truth is on the full file, not the frame


def test_lenta_pool_rule_drops_sparse_and_constant_columns():
    rng = np.random.default_rng(0)
    n = 80_000
    monkeypatch_per_arm = data.PER_ARM
    assert monkeypatch_per_arm == 25_000
    raw = pd.DataFrame(
        {
            "group": rng.choice(["test", "control"], n),
            "response_att": rng.binomial(1, 0.1, n),
            "age": rng.integers(18, 80, n).astype(float),
            "constant": np.ones(n),
            "sparse": np.where(rng.random(n) < 0.2, np.nan, 1.0),
            "few_missing": np.where(rng.random(n) < 0.01, np.nan, rng.random(n)),
        }
    )
    p = data.prepare("lenta", raw)
    assert p.pool == ["age", "few_missing"]
    assert p.n_complete < p.n_full  # incomplete rows dropped before sampling
    assert not p.frame.isna().any().any()


def test_run_one_arms_on_synthetic_social(monkeypatch):
    monkeypatch.setattr(data, "PER_ARM", 2_000)
    p = data.prepare("social_pressure", _social(n=30_000))
    run._STATE["social_pressure"] = p
    named = run.run_one("social_pressure", "hidden_named", 1.5, 0)
    assert named["label"] == "refused"  # by construction
    kept = run.run_one("social_pressure", "kept", 1.5, 0)
    assert kept["driver"] == "primary2004"
    assert kept["confident_miss"] == (kept["label"] != "refused" and not kept["covers"])
    rct = run.run_one("social_pressure", "rct", 0.0, 0)
    assert rct["arm"] == "rct"
