"""ADR-031: a workspace built from your own CSV exports works with the agent's tools unchanged."""

import json

import pandas as pd
import pytest
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from ceteris import cli
from ceteris.agent.tools import Company, Workspace, call
from ceteris.llm.fake import FakeProvider
from ceteris.web.app import create_app
from ceteris.workspace import WorkspaceError, info, init_workspace, set_dictionary


@pytest.fixture
def exports(tmp_path):
    src = tmp_path / "exports"
    (src / "csv").mkdir(parents=True)
    (src / "notes").mkdir()
    users = pd.DataFrame({"User ID": range(1, 201), "Plan": ["free", "pro"] * 100})
    users.to_csv(src / "csv" / "Users Export.csv", index=False)
    pd.DataFrame({"user_id": [1, 1, 2], "order_date": ["2026-01-02"] * 3}).to_csv(
        src / "csv" / "orders.csv", index=False
    )
    (src / "notes" / "Launch plan.txt").write_text("# New paywall\n\nWent to pro users first.\n")
    return src


def test_init_builds_tables_docs_and_metadata(exports, tmp_path):
    out = tmp_path / "ws"
    meta = init_workspace(out, exports / "csv", exports / "notes")
    assert set(meta["tables"]) == {"users_export", "orders"} and meta["simulated"] is False
    assert meta["tables"]["users_export"]["columns"] == ["user_id", "plan"]  # names normalised
    assert meta["columns_without_a_description"] == 4 and meta["documents"] == 1
    assert set_dictionary(out, {"users_export.plan": "Subscription plan"}) == 1
    ws = Workspace(company=Company(out), provider=FakeProvider([]), question="q")
    assert "users_export (200 rows)" in call(ws, "list_tables", "{}")
    text = call(ws, "describe_table", json.dumps({"table": "users_export"}))
    assert "Subscription plan" in text and "labels: pro, free" in text
    assert "user_id: (no description)" in text
    assert "New paywall" in call(ws, "read_doc", json.dumps({"doc_id": "launch-plan"}))
    assert info(out)["name"] == "ws"


def test_init_refuses_bad_input(exports, tmp_path):
    out = tmp_path / "ws"
    init_workspace(out, exports / "csv")
    with pytest.raises(WorkspaceError, match="already holds"):
        init_workspace(out, exports / "csv")
    with pytest.raises(WorkspaceError, match="No .csv"):
        init_workspace(tmp_path / "x", exports / "notes")


def test_cli_example_then_init_round_trips(tmp_path):
    ex, ws = tmp_path / "ex", tmp_path / "ws"
    r = CliRunner().invoke(cli.app, ["example", str(ex)])
    assert r.exit_code == 0, r.output
    args = ["init", str(ws), "--csv", str(ex / "csv"), "--docs", str(ex / "notes")]
    args += ["--flags", str(ex / "flags.json"), "--dictionary", str(ex / "dictionary.json")]
    r = CliRunner().invoke(cli.app, args)
    assert r.exit_code == 0, r.output
    assert "users: 20,000 rows" in r.output and "no description" not in r.output
    co = Company(ws)
    assert co.flags_text and len(co.docs) > 100


def test_web_serves_a_workspace_and_says_it_is_yours(exports, tmp_path):
    out = tmp_path / "ws"
    init_workspace(out, exports / "csv", exports / "notes", name="Acme")
    c = TestClient(
        create_app(provider_factory=lambda: FakeProvider([]), company_dir=out),
        headers={"x-ceteris": "1"},
    )
    d = c.get("/api/agent/company").json()
    assert d["simulated"] is False and d["name"] == "Acme"
    # P4.5 (ADR-039): a workspace's questions come from its own schema, not the simulated company's.
    from ceteris.web.app import AGENT_QUESTIONS

    assert d["examples"] and not set(d["examples"]) & set(AGENT_QUESTIONS)
    assert not d["example_notes"]
    assert "orders" in d["tables"]
