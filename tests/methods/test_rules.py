"""T6: method choice by rule table, and a confidence label that is a pure function of checks."""

import itertools

import pytest
from pydantic import ValidationError

from ceteris.methods.rules import choose_method, confidence_label
from ceteris.schema import (
    CausalQuestion,
    CheckResult,
    Estimate,
    Evidence,
    MethodChoice,
    Refusal,
    RolloutStory,
    Verdict,
)

EV = Evidence(source="text", url_or_path="notes.md", quote="quote")
Q = CausalQuestion(treatment="t", outcome="y", unit="user", estimand="ATT")


def story(kind, drivers=()):
    return RolloutStory(
        assignment_type=kind, evidence=[EV] if kind != "unknown" else [], selection_on=drivers
    )


def test_randomized_uses_difference_in_means():
    m = choose_method(Q, story("randomized"), ["x"])
    assert isinstance(m, MethodChoice) and m.method == "difference_in_means" and m.estimand == "ATE"


@pytest.mark.parametrize("kind", ["opt_in", "targeted"])
def test_opt_in_uses_aipw_with_question_estimand(kind):
    m = choose_method(Q, story(kind, ["x"]), ["x", "z"])
    assert isinstance(m, MethodChoice) and m.method == "aipw" and m.estimand == "ATT"
    assert m.covariates == ("x", "z")


def test_refuses_when_a_named_selection_driver_is_not_in_the_data():
    r = choose_method(Q, story("targeted", ["recency"]), ["history", "channel"])
    assert isinstance(r, Refusal) and "recency" in r.reason and r.proposed_experiment


def test_refuses_opt_in_with_no_covariates():
    assert isinstance(choose_method(Q, story("opt_in"), []), Refusal)


@pytest.mark.parametrize("kind", ["staggered", "unknown"])
def test_refuses_outside_the_v1_menu(kind):
    assert isinstance(choose_method(Q, story(kind), ["x"]), Refusal)


def chk(status):
    return CheckResult(name="c", status=status, detail="")


@pytest.mark.parametrize(
    "statuses", list(itertools.product(["pass", "warn", "fail", "unavailable"], repeat=3))
)
def test_confidence_label_enumerated(statuses):
    label = confidence_label([chk(s) for s in statuses])
    if "fail" in statuses:
        assert label == "refused"
    elif set(statuses) == {"pass"}:
        assert label == "high"
    else:
        assert label == "medium"


def test_confidence_with_no_checks_is_not_high():
    assert confidence_label([]) == "medium"


EST = Estimate(estimand="ATE", value=1, ci_low=0, ci_high=2, n_treated=1, n_control=1, method="m")


def test_verdict_cannot_be_high_after_a_failed_check():
    with pytest.raises(ValidationError):
        Verdict(label="high", estimate=EST, checks=[chk("fail")])
    with pytest.raises(ValidationError):
        Verdict(label="medium", estimate=EST, checks=[chk("fail")])
    with pytest.raises(ValidationError):
        Verdict(label="high", estimate=EST, checks=[chk("warn")])


def test_refused_verdict_needs_reason():
    with pytest.raises(ValidationError):
        Verdict(label="refused")


def test_adr053_opt_in_or_targeted_with_no_stated_reason_asks_for_it():
    from ceteris.schema import CausalQuestion, Evidence, Refusal, RolloutStory

    q = CausalQuestion(treatment="t", outcome="y", unit="user", estimand="ATE")
    ev = [Evidence(source="text", url_or_path="notes", quote="Users opted in.")]
    for kind in ("opt_in", "targeted"):
        r = choose_method(q, RolloutStory(assignment_type=kind, evidence=ev), ["x"])
        assert isinstance(r, Refusal) and "Say what decided who got it" in r.reason
    named = RolloutStory(assignment_type="opt_in", evidence=ev, selection_on=["x"])
    assert choose_method(q, named, ["x"]).method == "aipw"
