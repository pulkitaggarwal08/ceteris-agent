"""ADR-019: data-readiness report, and refusals that say what can be said and what settles it."""

import json

import numpy as np
import pandas as pd
import pytest

from ceteris.core import analyze
from ceteris.llm.fake import FakeProvider
from ceteris.readiness import (
    POWER_MULT,
    build_readiness,
    minimum_detectable_effect,
    n_per_group_for,
)
from ceteris.readout import build_readout
from ceteris.refusal import explain_refusal
from ceteris.schema import CausalQuestion, Evidence, RolloutStory
from ceteris.trace import Trace
from tests.test_orchestrator import Scripted, inputs, q_reply, r_reply, report_reply, table
from tests.web.test_api import base, client, csv, upload

EV = Evidence(source="text", url_or_path="plan.md", quote="We sent it to recent buyers.")
Q = CausalQuestion(treatment="t", outcome="y", unit="customer", estimand="ATE")


def frame(n=4000, seed=0, strength=0.8, binary=True):
    rng = np.random.default_rng(seed)
    x = rng.normal(size=n)
    t = rng.binomial(1, 1 / (1 + np.exp(-strength * x)))
    y = (rng.random(n) < 0.3 + 0.05 * t).astype(int) if binary else x + t + rng.normal(size=n)
    return pd.DataFrame({"x": x, "t": t, "y": y})


def items(r):
    return {i.name: i for i in r.items}


def test_minimum_detectable_effect_matches_the_textbook_formula():
    # Binary outcome at 50%, 1,000 per group: 2.80 * 0.5 * sqrt(2/1000) = 0.0626.
    assert minimum_detectable_effect(0.5, 1000, 1000) == pytest.approx(0.06265, abs=1e-4)
    assert pytest.approx(2.8016, abs=1e-4) == POWER_MULT
    # Inverse: the n per group needed to detect that effect is back at about 1,000.
    assert n_per_group_for(0.06265, 0.5) == pytest.approx(1000, abs=2)


def test_readiness_reports_sizes_mde_and_named_drivers():
    df = frame()
    r = build_readiness(df, "t", "y", "targeted", ["x"], ["x"], df)
    it = items(r)
    assert r.n_treated + r.n_control == 4000
    assert r.binary_outcome and r.mde > 0
    size = it["Group sizes and smallest detectable effect"]
    assert size.status == "ok" and "percentage points" in size.text
    assert it["What decided who got it"].status == "ok"
    assert it["Before-launch measurement"].status == "n/a"
    assert it["Missing values"].status == "ok"
    assert it["Overlap risk"].status == "ok"


def test_missing_driver_and_no_baseline_are_problems():
    df = frame()
    r = build_readiness(df, "t", "y", "targeted", ["recency"], ["x"], df)
    assert items(r)["What decided who got it"].status == "problem"
    assert "recency" in items(r)["What decided who got it"].text
    r = build_readiness(df, "t", "y", "staggered", [], ["x"], df)
    assert items(r)["Before-launch measurement"].status == "problem"
    df2 = df.assign(y0=df.y)
    r = build_readiness(df2, "t", "y", "staggered", [], ["x"], df2, baseline="y0")
    assert items(r)["Before-launch measurement"].status == "warn"  # no pre-baseline


def test_missing_values_and_small_groups_are_flagged():
    df = frame(n=150)
    raw = df.copy()
    raw.loc[:9, "x"] = np.nan
    r = build_readiness(raw, "t", "y", "targeted", [], ["x"], df.iloc[10:])
    it = items(r)
    assert it["Missing values"].status == "warn" and "'x' 6.7%" in it["Missing values"].text
    assert it["Group sizes and smallest detectable effect"].status == "warn"
    assert it["What decided who got it"].status == "warn"  # nobody named a driver


def test_overlap_risk_flags_near_deterministic_targeting():
    df = frame(strength=8)
    r = build_readiness(df, "t", "y", "targeted", ["x"], ["x"], df)
    assert items(r)["Overlap risk"].status == "problem"


def test_overlap_risk_uses_the_estimands_rule():
    # Few treated, many controls who look nothing like them: fine for ATT (only treated need a
    # match), a problem for ATE. Same rule as checks.overlap.
    rng = np.random.default_rng(3)
    n = 6000
    x = rng.normal(size=n)
    t = rng.binomial(1, 1 / (1 + np.exp(-(-6 + 1.5 * x))))
    df = pd.DataFrame({"x": x, "t": t, "y": rng.binomial(1, 0.3, n)})
    att = build_readiness(df, "t", "y", "targeted", ["x"], ["x"], df, estimand="ATT")
    ate = build_readiness(df, "t", "y", "targeted", ["x"], ["x"], df, estimand="ATE")
    assert items(att)["Overlap risk"].status == "ok"
    assert items(ate)["Overlap risk"].status == "problem"


def test_data_step_failure_still_produces_a_report():
    df = frame()
    r = build_readiness(df, "t", "y", "targeted", [], ["x"], None, "Only 2 rows got the change.")
    assert items(r)["Group sizes"].status == "problem"
    assert "Only 2 rows" in items(r)["Group sizes"].text


# ---------- refusals ----------


def _refused_with_estimate():
    """Near-deterministic targeting: the overlap check vetoes, but an estimate exists."""
    df = frame(strength=8, binary=False)
    story = RolloutStory(assignment_type="targeted", evidence=[EV], selection_on=["x"])
    v = analyze(df, Q, story, ["x"], None, 0)
    assert v.label == "refused" and v.estimate is not None
    return df, story, v


def test_refusal_says_what_can_be_said_without_the_vetoed_number():
    df, story, v = _refused_with_estimate()
    ready = build_readiness(df, "t", "y", "targeted", ["x"], ["x"], df)
    ex = explain_refusal(v, Q, story, ready, list(df.columns), ["x"])
    assert any("hidden factor would need to be" in s for s in ex["can_say"])
    assert any("overlap check failed" in s for s in ex["likely"])
    assert any("50/50" in s for s in ex["settle"])
    ro = build_readout(v, Q, False, explanation=ex)
    blob = json.dumps(ro)
    e = v.estimate
    for x in (e.value, e.ci_low, e.ci_high):  # audit 15b: never shown, at 2-4 decimals or 4 sig.
        for shown in (f"{x:.2f}", f"{x:.3f}", f"{x:.4f}", f"{x:.4g}"):
            assert shown not in blob
    assert ro["effect"] is None and ro["range"] == ""


def test_missing_driver_refusal_names_it_and_says_what_to_export():
    df = frame()
    story = RolloutStory(assignment_type="targeted", evidence=[EV], selection_on=["recency"])
    v = analyze(df, Q, story, ["x"], None, 0)
    ready = build_readiness(df, "t", "y", "targeted", ["recency"], ["x"], df)
    ex = explain_refusal(v, Q, story, ready, list(df.columns), ["recency"])
    assert any("'recency' decided who got the change" in s for s in ex["likely"])
    assert any("We sent it to recent buyers." in s for s in ex["likely"])
    assert ex["settle"][0].startswith("Export 'recency'")
    assert any("would have been detectable" in s for s in ex["can_say"])
    ro = build_readout(v, Q, True, explanation=ex)
    assert "Export 'recency'" in ro["summary_text"] and ro["likely"]


def test_unknown_rollout_says_to_link_the_source():
    df = frame()
    v = analyze(df, Q, RolloutStory(assignment_type="unknown"), ["x"], None, 0)
    ex = explain_refusal(v, Q, RolloutStory(assignment_type="unknown"), None, list(df.columns))
    assert any("Link the launch PR" in s for s in ex["settle"])


def test_cli_report_and_trace_carry_readiness_and_the_better_refusal():
    df = table().drop(columns=["recency"])  # the named driver isn't in the data
    fake = FakeProvider([q_reply(), r_reply(), report_reply("No answer.")])
    tr = Trace()
    res = ask_run(inputs(df=df), fake, tr)
    assert res.verdict.label == "refused"
    assert "## Is the data ready?" in res.markdown
    assert "## What would settle it" in res.markdown and "Export 'recency'" in res.markdown
    assert "## Most likely explanations" in res.markdown
    steps = [s["step"] for s in tr.to_dict()["steps"]]
    assert "readiness" in steps and "refusal_explanation" in steps
    assert steps.index("readiness") < steps.index("analyze")


def test_answered_cli_run_also_shows_readiness():
    fake = FakeProvider([q_reply(), r_reply(), json.dumps({"columns": []}), report_reply("Words.")])
    res = ask_run(inputs(), fake, Trace(), covariates=["recency"])
    assert res.verdict.label != "refused"
    assert "## Is the data ready?" in res.markdown and "## What would settle it" not in res.markdown


def ask_run(inp, fake, tr, covariates=None):
    from ceteris.orchestrator import ask

    return ask(inp, fake, Scripted(covariates=covariates), tr)


def test_web_answer_carries_readiness_and_the_better_refusal():
    c, _ = client()
    s = upload(c, csv())
    out = c.post(
        "/api/analyze",
        json=base(s["dataset_id"], assignment_type="targeted", selection_on=["last_active_days"]),
    ).json()
    assert out["verdict"]["label"] == "refused"
    names = {i["name"]: i["status"] for i in out["readiness"]["items"]}
    assert names["What decided who got it"] == "problem"
    assert out["readout"]["settle"][0].startswith("Export 'last_active_days'")
