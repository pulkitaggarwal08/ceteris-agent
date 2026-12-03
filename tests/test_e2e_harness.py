"""T15 harness: scoring logic, the approval guard, and one fake-provider run (not a scored run)."""

import json
from types import SimpleNamespace

import pytest

from ceteris.datasets.fetch import CACHE
from ceteris.llm.fake import FakeProvider
from evals.e2e import run as e2e
from evals.e2e.cases import CASES, Source

BY_ID = {c.id: c for c in CASES}


def test_scored_run_is_blocked_until_the_owner_approves(tmp_path):
    p = tmp_path / "PREDICTIONS.md"
    p.write_text("**Status:** DRAFT, awaiting the owner's approval.\n")
    assert not e2e.approved(p)
    p.write_text("**Status:** APPROVED by the owner on 2026-11-11\n")
    assert e2e.approved(p)
    assert e2e.approved()  # the committed pre-registration was approved (4670d58)


def test_every_case_has_notes_and_known_columns():
    assert len(CASES) == 7 and len({c.id for c in CASES}) == 7
    for c in CASES:
        assert c.notes and c.notes_source in ("real", "draft", "real + draft")
        for n in c.notes:
            assert isinstance(n, Source) or (e2e.NOTES / n).exists()


def test_draft_scoring_counts_corrections():
    case = BY_ID["arm_a"]
    q = SimpleNamespace(treatment="treatment", outcome="visit", estimand="ATE")
    good = SimpleNamespace(assignment_type="targeted", selection_on=("recency",))
    s = e2e.score_draft(case, q, good, ["recency", "history"], ["recency", "treatment", "visit"])
    assert s["corrections"] == 0
    bad = SimpleNamespace(assignment_type="opt_in", selection_on=("lapsed_customers",))
    s = e2e.score_draft(case, q, bad, ["spend"], ["recency", "treatment", "visit", "spend"])
    assert s["corrections"] == 3  # type, driver, post-treatment
    named = BY_ID["arm_b_named"]
    s = e2e.score_draft(named, q, bad, [], ["treatment", "visit"])
    assert s["ok"]["driver"]  # a driver that isn't a column is what arm B named expects


@pytest.mark.skipif(not (CACHE / "hillstrom.csv").exists(), reason="Hillstrom not downloaded")
def test_fake_run_on_arm_a_scores_every_draw(monkeypatch, tmp_path):
    monkeypatch.setattr(e2e, "TRACES", tmp_path)
    replies = [
        json.dumps(
            {
                "treatment": "treatment",
                "outcome": "visit",
                "estimand": "ATE",
                "unit": "customer",
                "explanation": "e",
                "ambiguities": [],
            }
        ),
        json.dumps(
            {
                "assignment_type": "targeted",
                "quotes": ["This is a win-back send"],
                "selection_on": ["recency"],
                "explanation": "e",
                "ambiguities": [],
            }
        ),
        json.dumps(
            {
                "columns": [
                    {
                        "name": c,
                        "role": "after" if c in ("conversion", "spend") else "before",
                        "reason": "r",
                    }
                    for c in [
                        "recency",
                        "history_segment",
                        "history",
                        "mens",
                        "womens",
                        "zip_code",
                        "newbie",
                        "channel",
                        "conversion",
                        "spend",
                    ]
                ]
            }
        ),
        json.dumps({"plain_words": "Plain words."}),
    ]
    rows = e2e.run_case(BY_ID["arm_a"], FakeProvider(replies), rep=0, draws=2)
    assert [r["draw"] for r in rows] == [0, 1]
    assert rows[0]["corrections"] == 0
    assert "conversion" not in rows[0]["derived"]["covariates"]
    assert all(r["outcome"] in ("covers", "refused", "confident_miss") for r in rows)
    assert "cost_usd" in rows[0] and "cost_usd" not in rows[1]
    assert "| arm_a |" in e2e.summarize(rows)
    assert len(list(tmp_path.glob("*.json"))) == 1  # the run's trace was written
