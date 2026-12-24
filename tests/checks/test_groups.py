"""Handoff T2 (ADR-023): dated launches need an earlier measurement; the group placebo can veto."""

from ceteris.core import analyze
from evals.group_launch import STORY, Q, simulate


def test_pre_baseline_is_mandatory_for_a_dated_launch():
    q = Q.model_copy(update={"pre_baseline": ""})
    v = analyze(simulate(0, 0.1, 0.0), q, STORY, ["x"], None, 0)
    assert v.label == "refused" and "earlier measurement" in v.refusal.reason


def test_a_large_true_effect_stands_out_from_group_drift():
    v = analyze(simulate(0, 0.3, 3.0), Q, STORY, ["x"], None, 0)
    assert {c.name: c.status for c in v.checks}["group_placebo"] == "pass"


def test_no_effect_under_strong_drift_is_not_claimed():
    v = analyze(simulate(3, 0.5, 0.0), Q, STORY, ["x"], None, 3)
    status = {c.name: c.status for c in v.checks}["group_placebo"]
    assert v.label == "refused" or status == "fail" or v.estimate.ci_low <= 0 <= v.estimate.ci_high


def test_without_a_group_column_the_check_is_unavailable():
    q = Q.model_copy(update={"group": ""})
    v = analyze(simulate(0, 0.1, 0.3), q, STORY, ["x"], None, 0)
    assert {c.name: c.status for c in v.checks}["group_placebo"] == "unavailable"


def test_a_failed_group_placebo_never_reveals_the_vetoed_estimate():
    """Audit 15b, found again in the browser on 18 Nov 2026: the refusal quoted the estimate."""
    found = 0
    for seed in range(
        25
    ):  # a real effect, among groups that drift about as much (ADR-062 widened the range)
        v = analyze(simulate(seed, 0.5, 1.0), Q, STORY, ["x"], None, seed)
        c = {c.name: c for c in v.checks}["group_placebo"]
        if c.status != "fail":
            continue
        found += 1
        text = c.detail + (v.refusal.reason if v.refusal else "")
        assert f"{c.metric:.4g}" not in text and "middle 90% runs from" not in text
    assert found, "no seed produced a failing group placebo; the regression test needs another case"
