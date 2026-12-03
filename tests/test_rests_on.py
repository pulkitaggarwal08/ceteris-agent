# ruff: noqa: E501
"""Handoff T3: reports say what the answer rests on; no confidence label is rendered."""

import numpy as np
import pandas as pd

from ceteris.agents.report import render_markdown, template_paragraph
from ceteris.core import analyze
from ceteris.readout import build_readout
from ceteris.schema import CausalQuestion, Evidence, RolloutStory
from evals.group_launch import STORY as SG
from evals.group_launch import Q as QG
from evals.group_launch import simulate

EV = (Evidence(source="text", url_or_path="n", quote="q"),)


def render(v, q, binary=False):
    ro = build_readout(v, q, binary)
    return ro, render_markdown(ro, template_paragraph(ro), [], [], v.label, [])


def test_every_kind_of_answer_states_what_it_rests_on():
    rng = np.random.default_rng(0)
    n = 3000
    x = rng.normal(size=n)
    t = rng.binomial(1, 1 / (1 + np.exp(-x)))
    df = pd.DataFrame({"x": x, "t": t, "y": 1.0 * t + x + rng.normal(size=n)})
    q = CausalQuestion(treatment="t", outcome="y", unit="user", estimand="ATE")
    cases = [
        (analyze(df.assign(t=rng.binomial(1, 0.5, n)), q,
                 RolloutStory(assignment_type="randomized", evidence=EV), [], None, 0), q, "at random"),
        (analyze(df, q, RolloutStory(assignment_type="targeted", evidence=EV, selection_on=("x",)),
                 ["x"], None, 0), q, "only things"),
        (analyze(simulate(0, 0.1, 1.0), QG, SG, ["x"], None, 0), QG, "moved alike"),
    ]  # fmt: skip
    for v, qq, phrase in cases:
        ro, md = render(v, qq)
        if v.label != "refused":
            assert phrase in ro["rests_on"] and ro["rests_on"] in md
        assert "Medium confidence" not in md and "confidence:" not in md.lower()
        assert "High confidence" not in md
