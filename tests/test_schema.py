"""T2: the contracts between pipeline steps reject bad data instead of passing it on silently."""

import pytest
from pydantic import ValidationError

from ceteris.schema import (
    CausalQuestion,
    CheckResult,
    Estimate,
    Evidence,
    MethodChoice,
    Refusal,
    RolloutStory,
)

EV = Evidence(source="text", url_or_path="notes.md", quote="Rolled out to 50% of users at random.")


def make_estimate(**kw):
    base = dict(
        estimand="ATT",
        value=1.0,
        ci_low=0.5,
        ci_high=1.5,
        n_treated=100,
        n_control=200,
        method="aipw",
    )
    base.update(kw)
    return Estimate(**base)


def test_estimate_valid():
    assert make_estimate().value == 1.0


def test_estimate_ci_must_contain_value():
    with pytest.raises(ValidationError):
        make_estimate(ci_low=1.2)


def test_estimate_needs_both_groups():
    with pytest.raises(ValidationError):
        make_estimate(n_control=0)


def test_estimate_rejects_nan():
    with pytest.raises(ValidationError):
        make_estimate(value=float("nan"))


def test_models_are_strict_about_unknown_fields():
    with pytest.raises(ValidationError):
        make_estimate(confidence=9)


def test_models_are_immutable():
    est = make_estimate()
    with pytest.raises(ValidationError):
        est.value = 2.0


def test_evidence_needs_a_quote():
    with pytest.raises(ValidationError):
        Evidence(source="text", url_or_path="notes.md", quote="   ")


def test_rollout_claim_without_evidence_is_rejected():
    with pytest.raises(ValidationError):
        RolloutStory(assignment_type="randomized", evidence=[])


def test_unknown_rollout_may_have_no_evidence():
    assert RolloutStory(assignment_type="unknown", evidence=[]).assignment_type == "unknown"


def test_rollout_rejects_unlisted_assignment_type():
    with pytest.raises(ValidationError):
        RolloutStory(assignment_type="vibes", evidence=[EV])


def test_question_treatment_and_outcome_differ():
    with pytest.raises(ValidationError):
        CausalQuestion(treatment="x", outcome="x", unit="user", estimand="ATE")


def test_check_result_status_values():
    CheckResult(name="overlap", status="pass", detail="2% outside [0.05, 0.95]")
    CheckResult(name="sensitivity", status="warn", detail="fragile")
    with pytest.raises(ValidationError):
        CheckResult(name="overlap", status="ok", detail="")


def test_rollout_records_selection_drivers():
    r = RolloutStory(assignment_type="targeted", evidence=[EV], selection_on=["recency"])
    assert r.selection_on == ("recency",)


def test_method_choice_and_refusal():
    m = MethodChoice(method="aipw", estimand="ATT", covariates=["age"], reason="opt-in rollout")
    assert m.covariates == ("age",)
    r = Refusal(reason="no evidence of how users were assigned", proposed_experiment="50/50 A/B")
    assert r.reason
