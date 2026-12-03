"""ADR-022: enterprise-scale sources for the simulated company, and the tools that read them."""

import dataclasses
import json
import re

import pytest

from ceteris.agent.tools import Company, Workspace, call
from ceteris.demo_company.enterprise import add_enterprise_sources
from ceteris.demo_company.generate import DEV, build
from ceteris.llm.fake import FakeProvider

SMALL = dataclasses.replace(DEV, n_users=3000)


@pytest.fixture(scope="module")
def ent(tmp_path_factory):
    folder = tmp_path_factory.mktemp("ent")
    built = build(SMALL, folder)
    counts = add_enterprise_sources(SMALL, folder)
    return Company(folder), built.truths, counts


def test_sources_are_large_and_loaded_as_items(ent):
    co, _, counts = ent
    assert counts["tickets"] > 100 and counts["log_lines"] > 10_000
    assert any(k.startswith("ENG-") for k in co.docs)
    assert any(k.startswith("slack-") for k in co.docs)
    assert "dashboard-growth-kpis" in co.docs


def test_the_outdated_draft_and_the_final_plan_both_exist(ent):
    co, _, _ = ent
    ws = Workspace(company=co, provider=FakeProvider([]), question="q")
    hits = call(ws, "search_docs", json.dumps({"query": "smart search A/B test rollout"}))
    assert "superseded" in hits.lower() or "draft" in hits.lower()
    assert "rollout" in hits.lower()


def test_logs_are_counted_and_ids_masked(ent):
    co, _, _ = ent
    ws = Workspace(company=co, provider=FakeProvider([]), question="q")
    obs = call(
        ws,
        "search_logs",
        json.dumps({"pattern": "error", "start": "2026-01-01", "end": "2026-12-31"}),
    )
    assert "matching lines" in obs and "[masked]" in obs
    assert not re.search(r"user_id=\d", obs)


def test_no_planted_truth_in_any_source(ent):
    co, truths, _ = ent
    blob = " ".join(co.docs.values()) + co.flags_text
    for s in truths["scenarios"].values():
        assert f"{s['truth']:.4f}" not in blob and f"{s['truth']:.3f}" not in blob
