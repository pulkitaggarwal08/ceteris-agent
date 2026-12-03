"""T6: the deterministic core (method -> estimate -> checks -> verdict) end to end."""

import numpy as np
import pandas as pd

from ceteris.core import analyze
from ceteris.schema import CausalQuestion, Evidence, RolloutStory

EV = Evidence(source="text", url_or_path="notes.md", quote="quote")


def sig(x):
    return 1 / (1 + np.exp(-x))


def sim(n=4000, seed=0, randomized=False):
    rng = np.random.default_rng(seed)
    x1, x2 = rng.normal(size=(2, n))
    t = rng.binomial(1, np.full(n, 0.5) if randomized else sig(0.8 * x1 + 0.3 * x2))
    pre = x1 + rng.normal(size=n)
    y = 1.0 * t + 0.5 * x1 + 0.3 * x2 + rng.normal(size=n)
    return pd.DataFrame({"x1": x1, "x2": x2, "pre": pre, "t": t, "y": y})


Q = CausalQuestion(treatment="t", outcome="y", unit="user", estimand="ATE")


def test_randomized_answer():
    v = analyze(
        sim(randomized=True),
        Q,
        RolloutStory(assignment_type="randomized", evidence=[EV]),
        covariates=["x1", "x2"],
        placebo_outcome="pre",
        seed=0,
    )
    assert v.label == "high" and v.estimate.ci_low < 1.0 < v.estimate.ci_high


def test_opt_in_answer_with_all_drivers_measured():
    rs = RolloutStory(assignment_type="opt_in", evidence=[EV], selection_on=["x1"])
    v = analyze(sim(), Q, rs, covariates=["x1", "x2"], placebo_outcome="pre", seed=0)
    assert v.label in {"high", "medium"} and v.estimate.ci_low < 1.0 < v.estimate.ci_high


def test_refuses_when_driver_missing():
    rs = RolloutStory(assignment_type="targeted", evidence=[EV], selection_on=["x1"])
    v = analyze(sim(), Q, rs, covariates=["x2"], placebo_outcome=None, seed=0)
    assert v.label == "refused" and "x1" in v.refusal.reason and v.estimate is None


def test_failed_placebo_vetoes_the_answer():
    # The stated driver x2 is in the data, so the placebo is what refuses (ADR-053 refuses earlier
    # when no driver is named at all).
    rs = RolloutStory(assignment_type="opt_in", evidence=[EV], selection_on=["x2"])
    v = analyze(sim(), Q, rs, covariates=["x2"], placebo_outcome="pre", seed=0)
    assert v.label == "refused" and "placebo" in v.refusal.reason
    assert any(c.name == "placebo" and c.status == "fail" for c in v.checks)
