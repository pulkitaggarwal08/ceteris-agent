"""ADR-013: difference-in-differences estimator, its checks, and the product gate."""

import numpy as np
import pandas as pd
import pytest

from ceteris.agents.data import DataError, prepare
from ceteris.core import analyze
from ceteris.methods.did import difference_in_differences
from ceteris.methods.rules import DID_GATE_REASON
from ceteris.schema import CausalQuestion, Evidence, RolloutStory

EV = Evidence(source="text", url_or_path="t", quote="Launched in region A on 1 March.")
STORY = RolloutStory(assignment_type="staggered", evidence=[EV])


def panel(n=4000, effect=5.0, pre_drift=0.0, seed=0):
    """Group A starts 10 higher; both groups grow by 3 (plus drift for A before the launch)."""
    rng = np.random.default_rng(seed)
    a = rng.binomial(1, 0.5, n)
    y73 = 20 + 10 * a + rng.normal(0, 2, n)
    y74 = y73 + 3 + pre_drift * a + rng.normal(0, 2, n)
    y75 = y74 + 3 + effect * a + rng.normal(0, 2, n)
    return pd.DataFrame(
        {"got": a, "y_pre2": y73, "y_pre": y74, "y_post": y75, "age": rng.normal(size=n)}
    )


Q = CausalQuestion(
    treatment="got",
    outcome="y_post",
    unit="user",
    estimand="ATT",
    baseline="y_pre",
    pre_baseline="y_pre2",
)


def test_estimator_recovers_a_known_effect_despite_different_levels():
    e = difference_in_differences(panel(), "got", "y_post", "y_pre")
    assert e.estimand == "ATT" and e.ci_low < 5.0 < e.ci_high
    assert abs(e.value - 5.0) < 0.3


def test_parallel_trends_answer_is_capped_at_medium():
    v = analyze(panel(), Q, STORY, [], None, 0, experimental=True)
    assert v.label == "medium"
    assert {c.name: c.status for c in v.checks} == {
        "pre_trend": "pass",
        "group_placebo": "unavailable",  # no group column in this panel
        "parallel_after": "unavailable",
    }


def test_a_failing_pre_trend_vetoes_the_answer():
    v = analyze(panel(pre_drift=2.0), Q, STORY, [], None, 0, experimental=True)
    assert v.label == "refused" and "pre_trend" in v.refusal.reason


def test_without_a_baseline_the_refusal_names_what_is_missing():
    q = Q.model_copy(update={"baseline": "", "pre_baseline": ""})
    v = analyze(panel(), q, STORY, [], None, 0, experimental=True)
    assert v.label == "refused" and "baseline" in v.refusal.reason


def test_the_product_refuses_unadjusted_did_and_says_to_tick_a_trait():
    v = analyze(panel(), Q, STORY, [], None, 0)
    assert v.label == "refused" and v.refusal.reason == DID_GATE_REASON
    assert "at least one such trait" in v.refusal.reason


def test_prepare_keeps_baselines_as_numbers_and_never_adjusts_for_them():
    df = panel(n=200)
    p = prepare(df, "got", "y_post", covariates=["age", "y_pre"], baselines=["y_pre", "y_pre2"])
    assert p.covariates == ("age",)
    assert {"y_pre", "y_pre2"} <= set(p.df.columns)
    with pytest.raises(DataError, match="must be a number"):
        prepare(df.assign(y_pre="high"), "got", "y_post", baselines=["y_pre"])


def test_question_rejects_reused_columns():
    with pytest.raises(ValueError):
        CausalQuestion(
            treatment="got", outcome="y_post", unit="u", estimand="ATT", baseline="y_post"
        )


def test_adjusted_did_is_on_in_the_product_and_capped_at_medium():
    v = analyze(panel(), Q, STORY, ["age"], None, 0)
    assert v.method.method == "adjusted_difference_in_differences"
    assert v.label == "medium" and v.estimate.ci_low < 5.0 < v.estimate.ci_high
    names = [c.name for c in v.checks]
    assert names == [
        "overlap",
        "balance",
        "pre_trend",
        "sensitivity",
        "group_placebo",
        "parallel_after",
    ]


def test_web_dated_launch_with_before_columns_answers():
    from fastapi.testclient import TestClient

    from ceteris.llm.fake import FakeProvider
    from ceteris.web.app import create_app

    c = TestClient(
        create_app(provider_factory=lambda: FakeProvider([])), headers={"x-ceteris": "1"}
    )
    up = c.post(
        "/api/datasets/upload?filename=p.csv", content=panel(1000).to_csv(index=False).encode()
    )
    body = dict(
        dataset_id=up.json()["dataset_id"],
        treatment="got",
        outcome="y_post",
        estimand="ATT",
        assignment_type="staggered",
        evidence_quote="Launched in region A on 1 March.",
        covariates=["age"],
        covariates_confirmed=True,
        baseline="y_pre",
        pre_baseline="y_pre2",
    )
    r = c.post("/api/analyze", json=body)
    assert r.status_code == 200, r.text
    v = r.json()["verdict"]
    assert v["method"]["method"] == "adjusted_difference_in_differences" and v["label"] == "medium"
    no_base = c.post("/api/analyze", json={**body, "baseline": None, "pre_baseline": None})
    assert no_base.json()["verdict"]["label"] == "refused"
