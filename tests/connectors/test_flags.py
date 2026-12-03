"""U3 / ADR-017: GrowthBook flag rules read deterministically into a rollout story."""

import json

import pytest

from ceteris.connectors.flags import FlagError, read_growthbook

TARGETED = {
    "features": {
        "new-onboarding": {
            "defaultValue": False,
            "rules": [
                {"condition": {"country": {"$in": ["IN", "BR"]}, "plan": "free"}, "force": True},
            ],
        }
    }
}
EXPERIMENT = {
    "features": {
        "new-onboarding": {
            "defaultValue": False,
            "rules": [
                {
                    "key": "onb-test",
                    "variations": [False, True],
                    "weights": [0.5, 0.5],
                    "coverage": 1,
                },
            ],
        }
    }
}
PERCENT = {"new-onboarding": {"defaultValue": False, "rules": [{"force": True, "coverage": 0.2}]}}


def test_targeting_conditions_become_drivers_with_a_verbatim_quote():
    r = read_growthbook(json.dumps(TARGETED), "new-onboarding", ["Country", "churned"])
    s = r.draft.story
    assert s.assignment_type == "targeted" and s.selection_on == ("country", "plan")
    assert r.draft.missing_drivers == ("plan",)  # 'country' matches 'Country'
    assert all(e.quote in r.doc.text for e in s.evidence)  # verbatim, like every other source
    assert r.draft.input_tokens == 0  # no LLM


def test_experiments_and_percentage_rollouts_are_random():
    for payload in (EXPERIMENT, PERCENT):
        s = read_growthbook(json.dumps(payload), "new-onboarding").draft.story
        assert s.assignment_type == "randomized" and s.selection_on == ()


def test_a_flag_on_for_everyone_says_nothing_about_who_got_it():
    p = {"f": {"defaultValue": False, "rules": [{"force": True}]}}
    r = read_growthbook(json.dumps(p), "f")
    assert r.draft.story.assignment_type == "unknown" and r.draft.ambiguities


def test_nested_conditions_and_errors():
    p = {
        "f": {
            "rules": [
                {
                    "condition": {"$or": [{"tier": "pro"}, {"$not": {"age": {"$lt": 30}}}]},
                    "force": 1,
                }
            ]
        }
    }
    assert read_growthbook(json.dumps(p), "f").draft.story.selection_on == ("tier", "age")
    with pytest.raises(FlagError, match="Features found: f"):
        read_growthbook(json.dumps(p), "missing")
    with pytest.raises(FlagError, match="valid JSON"):
        read_growthbook("{", "f")


def test_cli_uses_the_flag_instead_of_the_llm(tmp_path, monkeypatch):
    from typer.testing import CliRunner

    from ceteris import cli
    from ceteris.llm.fake import FakeProvider
    from tests.test_orchestrator import q_reply, report_reply, roles_reply, table

    csv = tmp_path / "d.csv"
    table().to_csv(csv, index=False)
    flag = tmp_path / "features.json"
    flag.write_text(json.dumps({"features": {"spring-email": {"defaultValue": False, "rules": [
        {"condition": {"recency": {"$gt": 6}}, "force": True}]}}}))  # fmt: skip
    # No rollout reply scripted: if the rollout LLM were called, the fake would run out.
    fake = FakeProvider([q_reply(), roles_reply(), report_reply("Plain words.")])
    monkeypatch.setattr("ceteris.llm.settings.make_provider", lambda *a, **k: fake)
    out = tmp_path / "r.md"
    args = ["ask", "Did the email increase visits?", "--data", str(csv), "--flags", str(flag)]
    args += ["--feature", "spring-email", "--yes", "--out", str(out), "--trace-dir", str(tmp_path)]
    r = CliRunner().invoke(cli.app, args)
    assert r.exit_code == 0, r.output
    md = out.read_text()
    assert "read from the flag's rules" in md and "Targeted on: recency" in r.output
    assert "Rollout evidence from the feature flag" in md
    assert "feature-flag tool" not in md.split("Not connected")[-1]
