"""Handoff T1 (ADR-023): constant columns and wrong splits are refused before any estimate."""

import numpy as np
import pandas as pd

from ceteris.core import analyze
from ceteris.schema import CausalQuestion, Evidence, RolloutStory

EV = (Evidence(source="text", url_or_path="n", quote="Random 50/50 per customer."),)
Q = CausalQuestion(treatment="t", outcome="y", unit="customer", estimand="ATE")


def frame(n=20_000, share=0.5, constant_y=False, seed=0):
    rng = np.random.default_rng(seed)
    t = (rng.random(n) < share).astype(int)
    y = np.zeros(n) if constant_y else rng.binomial(1, 0.2 + 0.02 * t)
    return pd.DataFrame({"t": t, "y": y, "x": rng.normal(size=n)})


def story(split=None):
    return RolloutStory(assignment_type="randomized", evidence=EV, stated_split=split)


def test_constant_outcome_is_refused_not_answered_as_zero():
    v = analyze(frame(constant_y=True), Q, story(), ["x"], None, 0)
    assert v.label == "refused" and v.estimate is None
    assert v.checks[0].name == "outcome_varies" and "same value" in v.refusal.reason


def test_constant_change_column_is_refused():
    df = frame().assign(t=1)
    assert analyze(df, Q, story(), [], None, 0).label == "refused"


def test_sixty_forty_under_a_stated_fifty_fifty_is_refused():
    v = analyze(frame(share=0.6), Q, story(0.5), [], None, 0)
    assert v.label == "refused"
    assert {c.name: c.status for c in v.checks}["split_ratio"] == "fail"


def test_a_matching_split_passes_and_no_stated_split_is_not_run():
    ok = analyze(frame(share=0.5), Q, story(0.5), [], None, 0)
    assert {c.name: c.status for c in ok.checks}["split_ratio"] == "pass"
    none = analyze(frame(share=0.5), Q, story(None), [], None, 0)
    assert "split_ratio" not in {c.name for c in none.checks}  # not stated: not run, no penalty
