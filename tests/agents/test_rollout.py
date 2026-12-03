"""T10: the rollout agent reads team text and proposes a RolloutStory whose quotes are verbatim,
whose drivers are mapped to columns where possible, and which prefers 'unknown' to guessing."""

import json

import pandas as pd
import pytest

from ceteris.agents.rollout import RolloutAgentError, draft_rollout
from ceteris.llm.fake import FakeProvider

DF = pd.DataFrame(
    {"plan": ["free", "pro"], "tenure_days": [3, 400], "got_feature": [0, 1], "retained": [0, 1]}
)
NOTES = (
    "Release 4.2 (March). We turned on Smart Inbox for all Pro customers first.\n"
    "Free users get it next quarter.   Rollout owner: Priya."
)


def reply(**kw):
    base = {
        "assignment_type": "targeted",
        "quotes": ["We turned on Smart Inbox for all Pro customers first."],
        "selection_on": ["plan"],
        "explanation": "e",
        "ambiguities": [],
    }
    base.update(kw)
    return json.dumps(base)


def test_drafts_a_cited_story():
    fake = FakeProvider([reply()])
    d = draft_rollout(fake, NOTES, DF, treatment="got_feature")
    assert d.story.assignment_type == "targeted"
    assert d.story.selection_on == ("plan",)
    assert d.story.evidence[0].quote == "We turned on Smart Inbox for all Pro customers first."
    assert "free" not in fake.calls[0]["prompt"].split("Columns")[1]  # no row values


def test_quote_matching_ignores_whitespace_differences():
    fake = FakeProvider([reply(quotes=["Free users get it next quarter. Rollout owner: Priya."])])
    d = draft_rollout(fake, NOTES, DF, treatment="got_feature")
    assert d.story.evidence[0].quote.startswith("Free users get it next quarter.")


def test_paraphrased_quote_is_retried_then_rejected():
    bad = reply(quotes=["Smart Inbox went to Pro customers first."])
    fake = FakeProvider([bad, bad])
    with pytest.raises(RolloutAgentError, match="not found"):
        draft_rollout(fake, NOTES, DF, treatment="got_feature")
    assert "not found in the text" in fake.calls[1]["prompt"]


def test_paraphrase_fixed_on_retry():
    fake = FakeProvider([reply(quotes=["Pro customers got it first."]), reply()])
    d = draft_rollout(fake, NOTES, DF, treatment="got_feature")
    assert d.attempts == 2


def test_driver_not_in_data_is_kept_and_flagged():
    fake = FakeProvider([reply(selection_on=["plan", "last_active_days"])])
    d = draft_rollout(fake, NOTES, DF, treatment="got_feature")
    assert d.story.selection_on == ("plan", "last_active_days")
    assert d.missing_drivers == ("last_active_days",)


def test_driver_name_matching_is_case_insensitive():
    fake = FakeProvider([reply(selection_on=["Plan"])])
    d = draft_rollout(fake, NOTES, DF, treatment="got_feature")
    assert d.story.selection_on == ("plan",)


def test_unknown_needs_no_quotes_and_drops_drivers():
    fake = FakeProvider([reply(assignment_type="unknown", quotes=[], selection_on=["plan"])])
    d = draft_rollout(fake, "We shipped it.", DF, treatment="got_feature")
    assert d.story.assignment_type == "unknown" and d.story.selection_on == ()


def test_randomized_has_no_drivers():
    text = "We ran an A/B test: 50% of users were randomly assigned to the new flow."
    fake = FakeProvider([reply(assignment_type="randomized", quotes=[text], selection_on=["plan"])])
    d = draft_rollout(fake, text, DF, treatment="got_feature")
    assert d.story.selection_on == ()


def test_treatment_and_outcome_are_never_drivers():
    fake = FakeProvider([reply(selection_on=["got_feature", "plan"])])
    d = draft_rollout(fake, NOTES, DF, treatment="got_feature", outcome="retained")
    assert d.story.selection_on == ("plan",)


def test_empty_text_is_refused_before_calling():
    fake = FakeProvider([])
    with pytest.raises(RolloutAgentError):
        draft_rollout(fake, "   ", DF, treatment="got_feature")
    assert fake.calls == []


def test_prompt_is_versioned():
    fake = FakeProvider([reply()])
    draft_rollout(fake, NOTES, DF, treatment="got_feature")
    assert "prompt: rollout | version: 1" in fake.calls[0]["system"]
