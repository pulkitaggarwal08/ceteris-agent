"""T9: the question agent maps text + column schema to a CausalQuestion, never sees rows,
and rejects columns that do not exist."""

import json

import pandas as pd
import pytest

from ceteris.agents.question import QuestionAgentError, column_schema, draft_question
from ceteris.llm.fake import FakeProvider

DF = pd.DataFrame(
    {
        "user_id": [1, 2, 3],
        "got_email": [0, 1, 1],
        "visit": [0, 1, 0],
        "plan": ["free", "pro", "free"],
    }
)


def reply(**kw):
    base = {
        "treatment": "got_email",
        "outcome": "visit",
        "estimand": "ATE",
        "unit": "user",
        "explanation": "e",
        "ambiguities": [],
    }
    base.update(kw)
    return json.dumps(base)


def test_schema_has_no_row_values():
    schema = column_schema(DF)
    text = json.dumps(schema)
    assert "pro" not in text and "free" not in text
    assert {"name": "got_email", "type": "integer", "distinct": 2} in schema


def test_drafts_a_question_from_text():
    fake = FakeProvider([reply()])
    d = draft_question(fake, "Did the email increase visits?", DF)
    assert d.question.treatment == "got_email" and d.question.outcome == "visit"
    assert "got_email" in fake.calls[0]["prompt"]
    assert "pro" not in fake.calls[0]["prompt"]  # no row values reach the LLM


def test_unknown_column_is_retried_then_rejected():
    fake = FakeProvider([reply(treatment="sent_email"), reply(treatment="sent_email")])
    with pytest.raises(QuestionAgentError, match="sent_email"):
        draft_question(fake, "Did the email increase visits?", DF)


def test_unknown_column_fixed_on_retry():
    fake = FakeProvider([reply(outcome="visits"), reply()])
    d = draft_question(fake, "Did the email increase visits?", DF)
    assert d.question.outcome == "visit" and d.attempts == 2


def test_prompt_is_versioned():
    fake = FakeProvider([reply()])
    draft_question(fake, "q", DF)
    assert "version: 2" in fake.calls[0]["system"]


def test_descriptions_are_passed_as_metadata():
    schema = column_schema(DF, {"got_email": "was sent the promo email (1/0)"})
    assert schema[1]["description"] == "was sent the promo email (1/0)"
    assert "description" not in schema[0]
