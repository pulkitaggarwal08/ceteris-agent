# ruff: noqa: E501
"""Launch roadmap P3 done-when: a workspace built through the page's API from files with unusual names, with the
exposure log mapped without renaming, and the staged agent answers a question on it (scripted model)."""

import io
import json

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from ceteris.agent.loop import AgentStep, run_agent
from ceteris.agent.tools import Company
from ceteris.llm.fake import FakeProvider
from ceteris.web.app import create_app


def csv(df: pd.DataFrame) -> bytes:
    b = io.StringIO()
    df.to_csv(b, index=False)
    return b.getvalue().encode()


@pytest.fixture()
def files():
    rng = np.random.default_rng(3)
    n = 2000
    accounts = pd.DataFrame({"Account No": [f"A{i}" for i in range(n)], "Tier": rng.choice(["free", "pro"], n),
                             "Opened On": "2026-01-05"})  # fmt: skip
    arm = rng.random(n) < 0.5
    rollout = pd.DataFrame({"account_no": accounts["Account No"], "flag_name": "new_checkout",
                            "arm": np.where(arm, "test", "holdout"), "seen_on": "2026-03-02"})  # fmt: skip
    rate = np.where(arm, 0.5, 0.35)
    buyers = accounts["Account No"][rng.random(n) < rate]
    purchases = pd.DataFrame({"account_no": buyers, "bought_on": "2026-03-10", "value": 20.0})
    note = b"# New checkout: test plan\n\nWe test the new checkout as a 50/50 experiment, random per account, from 2 March 2026. Metric: purchases in the 4 weeks after.\n"
    return {"Account List (export).csv": csv(accounts), "rollout events.csv": csv(rollout),
            "Purchases 2026.csv": csv(purchases), "launch plan.md": note}  # fmt: skip


def step(tool, **args):
    return AgentStep(reason="r", tool=tool, args_json=json.dumps(args)).model_dump_json()


def test_from_files_to_an_answer_without_the_terminal(files, tmp_path):
    fake = FakeProvider(
        [
            json.dumps(
                {"meanings": {"account_list_export.tier": "Subscription tier", "nope.x": "ignored"}}
            )
        ]
    )
    c = TestClient(
        create_app(provider_factory=lambda: fake, home=tmp_path / "home"),
        headers={"x-ceteris": "1"},
    )
    slug = c.post("/api/workspace", json={"name": "Shop data"}).json()["slug"]
    for name, body in files.items():
        kind = "note" if name.endswith(".md") else "csv"
        r = c.post(
            f"/api/workspace/{slug}/file", params={"kind": kind, "filename": name}, content=body
        )
        assert r.status_code == 200, r.text
    built = c.post(f"/api/workspace/{slug}/build")
    assert built.status_code == 200, built.text
    assert set(built.json()["tables"]) == {
        "account_list_export",
        "rollout_events",
        "purchases_2026",
    }
    # No exposure log under the default names: the person says which columns mean what.
    assert c.get("/api/workspace/exposure-log").json()["log"] is None
    r = c.put(
        "/api/workspace/exposure-log",
        json={
            "table": "rollout_events",
            "unit": "account_no",
            "feature": "flag_name",
            "variation": "arm",
            "date": "seen_on",
            "control_values": ["holdout"],
        },
    )
    assert r.status_code == 200, r.text
    sugg = c.post("/api/workspace/dictionary/draft").json()["suggestions"]
    assert sugg == {"account_list_export.tier": "Subscription tier"}
    sent = fake.calls[0]["prompt"]
    assert (
        "account_list_export.tier" in sent and "A17" not in sent and "pro" not in sent
    )  # names and types only
    assert c.put("/api/workspace/dictionary", json={"meanings": sugg}).json()["saved"] == 1
    ready = c.get("/api/workspace/ready").json()
    assert ready["exposure_log"]["table"] == "rollout_events" and all(
        x["available"] for x in ready["checks"][:3]
    )
    assert "new checkout" in ready["examples"][0]

    # The staged agent answers on it (scripted model; exposure log read from workspace.json).
    folder = tmp_path / "home" / "workspaces" / slug
    request = {"unit_table": "account_list_export", "unit_column": "account_no",
               "exposure": {"source": "exposure_table", "table": "rollout_events", "unit_column": "account_no",
                            "feature_column": "flag_name", "feature": "new_checkout", "value_column": "arm",
                            "treated_values": ["test"], "control_values": ["holdout"]},
               "outcome": {"name": "bought", "table": "purchases_2026", "unit_column": "account_no",
                           "date_column": "bought_on", "kind": "any", "window": {"start": "2026-03-02", "end": "2026-03-30"}},
               "traits": ["tier"], "launch_date": "2026-03-02"}  # fmt: skip
    script = [
        step("read_doc", doc_id="launch-plan"),
        step("found_launch", feature="new_checkout", launch_date="2026-03-02", source="launch-plan"),
        step("propose_rollout", rollout_type="randomized", evidence_source="launch-plan",
             evidence_quote="We test the new checkout as a 50/50 experiment, random per account, from 2 March 2026."),
        json.dumps({"agree": True, "reason": "A random 50/50 split."}),
        step("propose_table", name="t", request=request),
        json.dumps({"plain_words": "Words."}),
        step("finish", summary="A random test; the new checkout was compared with the holdout."),
    ]  # fmt: skip
    res = run_agent(
        "Did the new checkout increase purchases?", Company(folder), FakeProvider(script)
    )
    assert res.workspace.result is not None, [
        x.observation[:400] for x in res.steps if x.tool == "propose_table"
    ]
    v = res.workspace.result.verdict
    assert (
        v is not None and v.label != "refused" and v.estimate.ci_low <= 0.15 <= v.estimate.ci_high
    )
    assert "Code: taken from the exposure log itself" in res.markdown  # the mapped log was used
    assert any(
        "purchases_2026.bought_on" in p.message for p in res.workspace.problems
    )  # undescribed column listed


def test_file_names_cannot_escape_and_writes_need_the_header(tmp_path):
    c = TestClient(
        create_app(provider_factory=lambda: FakeProvider([]), home=tmp_path / "h"),
        headers={"x-ceteris": "1"},
    )
    slug = c.post("/api/workspace", json={"name": "x"}).json()["slug"]
    r = c.post(
        f"/api/workspace/{slug}/file",
        params={"kind": "csv", "filename": "../../evil.csv"},
        content=b"a,b\n1,2\n",
    )
    assert r.status_code == 200 and r.json()["saved"] == "evil.csv"
    assert (tmp_path / "h" / "drafts" / slug / "csv" / "evil.csv").exists() and not (
        tmp_path / "evil.csv"
    ).exists()
    assert (
        c.post(
            f"/api/workspace/{slug}/file", params={"kind": "csv", "filename": "x.exe"}, content=b""
        ).status_code
        == 400
    )
    bare = TestClient(create_app(provider_factory=lambda: FakeProvider([]), home=tmp_path / "h"))
    assert bare.put("/api/workspace/dictionary", json={"meanings": {}}).status_code == 403
    assert c.post("/api/workspaces/select", json={"slug": "../etc"}).status_code == 404
