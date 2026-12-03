# ruff: noqa: E501
"""Masking before text leaves (launch roadmap P5.2, ADR-040)."""

import json

import pandas as pd
import pytest

from ceteris import redact
from ceteris.agents.rollout import draft_rollout
from ceteris.llm.fake import FakeProvider
from ceteris.llm.provider import complete_json
from tests.web.test_launch_log import _ask, _script, _workspace
from tests.web.test_workspace_api import files as _files  # noqa: F401  (fixture used below)


@pytest.mark.parametrize(
    ("text", "masked", "kept"),
    [
        ("Write to jane.doe@acme.com", ["jane.doe@acme.com"], ["[email]"]),
        ("Call +49 30 1234567 or (555) 123 4567", ["1234567", "123 4567"], ["[phone]"]),
        (
            "UK office 020 7946 0958; US 555-123-4567; 555.123.4567",
            ["7946", "555-123", "555.123"],
            ["[phone]"],
        ),
        (
            "card 4111111111111111, account 123456789",
            ["4111111111111111", "123456789"],
            ["[number]"],
        ),
        # left alone: dates, short ids, counts, versions, series of counts, names
        (
            "From 2026-04-06 to 2026-05-04, 20,000 users, 171,437 orders, user 4521, A17, v1.2.3, 10.0.0.1",
            [],
            ["2026-04-06", "2026-05-04", "20,000", "171,437", "4521", "A17", "1.2.3", "10.0.0.1"],
        ),
        (
            "Weekly orders 4120 4380 4510; ticket-118; Priya Shah approved",
            [],
            ["4120 4380 4510", "ticket-118", "Priya Shah"],
        ),
    ],
)
def test_what_is_and_isnt_masked(text, masked, kept):
    out = redact.mask(text)
    for m in masked:
        assert m not in out.text
    for k in kept:
        assert k in out.text
    assert out.count == (
        0
        if not masked
        else out.text.count("[email]") + out.text.count("[phone]") + out.text.count("[number]")
    )


def test_switch_off_and_config(tmp_path, monkeypatch):
    monkeypatch.setattr(redact, "ENABLED", False)
    assert redact.mask("a@b.co").text == "a@b.co"
    cfg = tmp_path / "config.toml"
    cfg.write_text("[privacy]\nredact = false\n")
    redact.configure(cfg)
    assert redact.ENABLED is False
    redact.configure(tmp_path / "missing.toml")  # unreadable: masking stays on
    assert redact.ENABLED is True


def test_every_prompt_is_masked_as_a_backstop():
    from pydantic import BaseModel

    class A(BaseModel):
        x: int

    fake = FakeProvider([json.dumps({"x": 1})])
    complete_json(fake, "system", "contact ops@corp.io, +1 (555) 010 9999", A)
    assert "ops@corp.io" not in fake.calls[0]["prompt"] and "[email]" in fake.calls[0]["prompt"]


def test_guided_flow_notes_are_masked_and_quotes_still_check():
    df = pd.DataFrame({"got": [0, 1] * 10, "y": range(20)})
    reply = {"assignment_type": "randomized", "quotes": ["A 50/50 random test; questions to [email]."], "selection_on": [],
             "explanation": "Random.", "ambiguities": []}  # fmt: skip
    fake = FakeProvider([json.dumps(reply)])
    d = draft_rollout(
        fake, "A 50/50 random test; questions to pm.lead@shop.example.", df, "got", "y"
    )
    assert "pm.lead@shop.example" not in fake.calls[0]["prompt"]
    assert d.masked == 1 and d.story.evidence[0].quote.endswith("[email].")


@pytest.fixture()
def files_with_contacts(_files):  # noqa: F811
    out = dict(_files)
    out["launch plan.md"] += b"\nQuestions: maria.lopez@shop.example or +44 20 7946 0958.\n"
    return out


def test_agent_never_sends_the_contact_details(files_with_contacts, tmp_path):
    fakes = []

    def factory():
        fakes.append(FakeProvider(_script()))
        return fakes[-1]

    c = _workspace(files_with_contacts, tmp_path, factory)
    co = c.get("/api/agent/company").json()
    assert co["masked"] == 2 and co["masking"] is True
    _, s = _ask(c)
    assert not s["error"] and s["view"]["masked"] == 2
    sent = " ".join(call["prompt"] + call["system"] for f in fakes for call in f.calls)
    assert "maria.lopez" not in sent and "7946" not in sent and "[email]" in sent
