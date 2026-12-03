# ruff: noqa: E501
"""ADR-050: the practice shop can be looked at, a number comes with its two groups, and each step shows what it opened."""

import json
from types import SimpleNamespace

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from ceteris.agent.tools import Company
from ceteris.coverage import build_coverage
from ceteris.llm.fake import FakeProvider
from ceteris.web import shop
from ceteris.web.app import create_app


@pytest.fixture(scope="module")
def folder(tmp_path_factory):
    from ceteris.demo_company.enterprise import add_enterprise_sources
    from ceteris.demo_company.generate import DEV, build

    f = tmp_path_factory.mktemp("shop") / "co"
    build(DEV, f)
    add_enterprise_sources(DEV, f)
    return f


@pytest.fixture()
def client(folder, tmp_path):
    return TestClient(create_app(provider_factory=lambda: FakeProvider([]), home=tmp_path, demo_dir=folder),
                      headers={"x-ceteris": "1"})  # fmt: skip


def test_the_shop_can_be_looked_at(client):
    o = client.get("/api/shop").json()
    assert {t["name"]: t["rows"] for t in o["tables"]}["users"] == 20_000
    assert any(m["name"] == "conversion" for m in o["metrics"])
    p = client.get("/api/shop/table/orders?user=5").json()
    assert p["total"] and all(5 in r for r in p["rows"])
    assert client.get("/api/shop/table/users?offset=25").json()["rows"][0][0] == 26
    assert client.get("/api/shop/table/_columns").status_code == 404
    assert client.get("/api/shop/table/x%22;drop").status_code == 404


def test_every_listed_item_opens_and_nothing_else(client):
    items = client.get("/api/shop").json()["items"]
    assert {"Tickets", "Slack messages", "Dashboards", "Feature flags"} <= {
        x["source"] for x in items
    }
    assert (
        client.get("/api/item", params={"id": "ticket-140"}).json()["text"].startswith("# Win-back")
    )
    assert (
        "random" in client.get("/api/item", params={"id": "flag:checkout_redesign"}).json()["text"]
    )
    for bad in ("../company.db", "nope", "flag:nope", ""):
        assert client.get("/api/item", params={"id": bad}).status_code == 404


def test_your_own_rows_are_not_served_as_the_shop(client, monkeypatch):
    monkeypatch.setattr("ceteris.workspace.info", lambda f: {"simulated": False, "name": "Mine"})
    assert client.get("/api/shop").status_code == 404
    assert client.get("/api/shop/table/users").status_code == 404


def test_the_claims_match_the_shops_own_dashboard(folder):
    t = {x["key"]: x for x in shop.traps(Company(folder))}
    assert "+22%" in t["smart_search"]["claim"]
    assert "orders up 22%" in Company(folder).docs["dashboard-growth-kpis"]
    assert "India +71%" in t["smart_search"]["why"]


def _spec(kind="any", rollout="randomized", baseline=""):
    return SimpleNamespace(
        treatment="treated", outcome="y", baseline=baseline, rollout_type=rollout,
        table_request={"unit_column": "user_id", "outcome": {"table": "orders", "kind": kind, "window": {"start": "2026-05-04", "end": "2026-06-01"}}},
    )  # fmt: skip


def _ws(y_on, y_off):
    df = pd.DataFrame({"treated": [1] * len(y_on) + [0] * len(y_off), "y": y_on + y_off})
    return SimpleNamespace(tables={"t": df}, spec_table="t", read_texts={})


def test_a_number_comes_with_its_two_groups_and_its_meaning():
    e = SimpleNamespace(value=0.25, ci_low=0.1, ci_high=0.4)
    g = shop.groups(_ws([1, 1, 1, 0], [1, 0, 1, 0]), _spec(), e)
    assert (g["got"]["mean"], g["not"]["mean"], g["got"]["n"]) == (0.75, 0.5, 4)
    assert g["extra"] == 1.0
    assert (
        shop.plain_headline(g, "checkout redesign", 28)
        == "Checkout redesign: about 25 more of every 100 customers ordered within 28 days."
    )
    assert (
        shop.definition(_spec())
        == "The share of customers with at least one order, from 4 May 2026 to 31 May 2026 (28 days)."
    )


def test_a_range_over_zero_is_never_announced_as_a_change():
    e = SimpleNamespace(value=0.02, ci_low=-0.1, ci_high=0.14)
    g = shop.groups(_ws([1, 0], [1, 0]), _spec(), e)
    assert "No clear change" in shop.plain_headline(g, "x", 28)


def test_the_companys_meaning_is_shown_only_if_the_run_opened_it(folder):
    co = Company(folder)
    ws = SimpleNamespace(read_texts={})
    assert shop.company_definition(ws, _spec()) is None
    ws.read_texts["dashboard-growth-kpis"] = co.docs["dashboard-growth-kpis"]
    assert shop.company_definition(ws, _spec())["text"].startswith("Share of customers")
    assert shop.company_definition(ws, _spec("count"))["text"].startswith("Number of orders")


def _step(tool, obs="", **a):
    return SimpleNamespace(tool=tool, args_json=json.dumps(a), observation=obs)


def test_steps_show_what_was_really_opened(folder):
    co = Company(folder)
    d = shop.step_detail(
        _step(
            "search_docs",
            "Matching documents:\n- ticket-140: Win-back email (x)\n- madeup-1: Nope",
            query="win-back",
        ),
        co,
    )
    assert [x["id"] for x in d["hits"]] == ["ticket-140"] and d["searched"] == len(co.docs)
    q = "Campaign `winback_may` was sent"
    d = shop.step_detail(
        _step(
            "propose_rollout",
            "Recorded rollout: targeted; decided by: x.",
            rollout_type="targeted",
            evidence_source="ticket-140",
            evidence_quote=q,
            drivers=["x"],
        ),
        co,
    )
    assert (
        d["quote"] == q
        and d["item"]["id"] == "ticket-140"
        and d["kind"] == shop.ROLLOUT_WORDS["targeted"]
    )
    assert shop.step_detail(_step("propose_table", "Error: no"), co)["failed"]
    assert (
        shop.step_detail(
            SimpleNamespace(tool="read_doc", args_json="not json", observation=""), co
        )["item"]
        is None
    )


def test_the_report_no_longer_contradicts_itself():
    cov = build_coverage(
        ["a"], 1, ["random"], "randomized", [("text", "slack-launches-1", "slack-launches-1")]
    )
    assert not cov.missing
    assert not any("Slack" in x for x in cov.not_connected)
    assert any("Tickets" in x for x in cov.not_connected)
