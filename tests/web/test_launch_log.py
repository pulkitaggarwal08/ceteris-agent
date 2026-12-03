# ruff: noqa: E501
"""Launch log (launch roadmap P4.2, ADR-037): every review and plan saved; list, open, export as a safe page."""

import json
import time

import pytest
from fastapi.testclient import TestClient

from ceteris import launch_log
from ceteris.llm.fake import FakeProvider
from ceteris.web.app import create_app
from tests.test_plan import folder  # noqa: F401  (fixture)
from tests.web.test_workspace_api import files, step  # noqa: F401  (fixture)


def test_save_get_list_and_bad_ids(tmp_path):
    rid = launch_log.save(tmp_path, "review", question="Q?", verdict_label="answer", headline="H")
    assert launch_log.get(tmp_path, rid)["question"] == "Q?"
    assert [r["id"] for r in launch_log.list_all(tmp_path)] == [rid]
    for bad in ("../../etc/passwd", "x", rid + "/..", ""):
        assert launch_log.get(tmp_path, bad) is None
    launch_log.update(
        tmp_path, rid, edited_by_person=True, created="hacked"
    )  # only known fields change
    rec = launch_log.get(tmp_path, rid)
    assert rec["edited_by_person"] is True and rec["created"] != "hacked"


def test_export_is_escaped_and_has_no_scripts(tmp_path):
    rid = launch_log.save(tmp_path, "review", question="<script>alert(1)</script>", headline="a & b",
                          markdown="<img src=x onerror=alert(1)>", view={"checks": [{"question": "<b>", "words": "ok", "plain": ""}]})  # fmt: skip
    page = launch_log.export_html(launch_log.get(tmp_path, rid))
    assert (
        "<script" not in page
        and "<img" not in page
        and "&lt;script&gt;" in page
        and "&lt;b&gt;" in page
    )


def test_plan_is_saved_and_exported(folder, tmp_path):  # noqa: F811
    c = TestClient(create_app(provider_factory=lambda: FakeProvider([]), company_dir=folder[0], home=tmp_path / "h"),
                   headers={"x-ceteris": "1"})  # fmt: skip
    opts = c.get("/api/plan/options").json()
    body = {
        "metric": opts["metrics"][0]["metric"],
        "rollout": "everyone",
        "effect": 0.2,
        "weeks": 4,
    }
    r = c.post("/api/plan", json={"request": body, "title": "Plan for the new checkout"})
    assert r.status_code == 200, r.text
    assert r.json()["answerable"] == "no"
    listed = c.get("/api/reviews").json()["reviews"]
    assert listed[0]["kind"] == "plan" and listed[0]["question"] == "Plan for the new checkout"
    rec = c.get(f"/api/reviews/{listed[0]['id']}").json()
    assert rec["request"]["rollout"] == "everyone"  # enough to re-run it
    ex = c.get(f"/api/reviews/{listed[0]['id']}/export")
    assert ex.status_code == 200 and "attachment" in ex.headers["content-disposition"]
    assert (
        "default-src 'none'" in ex.headers["content-security-policy"]
        and "Not answerable as planned" in ex.text
    )
    assert c.get("/api/reviews/..%2F..%2Fx").status_code == 404
    assert c.post("/api/plan", json={"request": body | {"effect": -1}}).status_code == 400
    assert (
        TestClient(c.app).post("/api/plan", json={"request": body}).status_code == 403
    )  # header needed


def _workspace(files, tmp_path, factory):  # noqa: F811
    c = TestClient(
        create_app(provider_factory=factory, home=tmp_path / "home"), headers={"x-ceteris": "1"}
    )
    slug = c.post("/api/workspace", json={"name": "Shop"}).json()["slug"]
    for name, body in files.items():
        c.post(f"/api/workspace/{slug}/file", content=body,
               params={"kind": "note" if name.endswith(".md") else "csv", "filename": name})  # fmt: skip
    c.post(f"/api/workspace/{slug}/build")
    c.put("/api/workspace/exposure-log", json={"table": "rollout_events", "unit": "account_no", "feature": "flag_name",
                                               "variation": "arm", "date": "seen_on", "control_values": ["holdout"]})  # fmt: skip
    return c


def _script():
    request = {"unit_table": "account_list_export", "unit_column": "account_no",
               "exposure": {"source": "exposure_table", "table": "rollout_events", "unit_column": "account_no",
                            "feature_column": "flag_name", "feature": "new_checkout", "value_column": "arm",
                            "treated_values": ["test"], "control_values": ["holdout"]},
               "outcome": {"name": "bought", "table": "purchases_2026", "unit_column": "account_no",
                           "date_column": "bought_on", "kind": "any", "window": {"start": "2026-03-02", "end": "2026-03-30"}},
               "traits": ["tier"], "launch_date": "2026-03-02"}  # fmt: skip
    return [
        step("read_doc", doc_id="launch-plan"),
        step("found_launch", feature="new_checkout", launch_date="2026-03-02", source="launch-plan"),
        step("propose_rollout", rollout_type="randomized", evidence_source="launch-plan",
             evidence_quote="We test the new checkout as a 50/50 experiment, random per account, from 2 March 2026."),
        json.dumps({"agree": True, "reason": "A random 50/50 split."}),
        step("propose_table", name="t", request=request),
        json.dumps({"plain_words": "Words."}),
        step("finish", summary="A random test."),
    ]  # fmt: skip


def _ask(c, cancel=False):
    job = c.post(
        "/api/agent", json={"question": "Did the new checkout increase purchases?"}
    ).json()["job"]
    if cancel:
        c.post(f"/api/agent/{job}/cancel")
    for _ in range(300):
        s = c.get(f"/api/agent/{job}").json()
        if s["done"]:
            return job, s
        time.sleep(0.05)
    raise AssertionError("the run didn't finish")


def test_agent_answer_is_saved_and_edits_are_marked(files, tmp_path):  # noqa: F811
    c = _workspace(files, tmp_path, lambda: FakeProvider(_script()))
    job, s = _ask(c)
    assert s["done"] and not s["error"] and s["review"], s["error"]
    rec = c.get(f"/api/reviews/{s['review']}").json()
    assert (
        rec["kind"] == "review" and rec["verdict_label"] == "answer" and rec["simulated"] is False
    )
    assert rec["markdown"] and rec["spec"] and not rec["edited_by_person"]
    # P4.3: other metrics on the same table. The main outcome as a guardrail must give the main estimate exactly.
    same = {
        "table": "purchases_2026",
        "kind": "any",
        "date_column": "bought_on",
        "label": "Bought anything",
    }
    value = {
        "table": "purchases_2026",
        "kind": "sum",
        "date_column": "bought_on",
        "value_column": "value",
        "label": "Spend",
    }
    bad = {"table": "nope", "kind": "count", "date_column": "x"}
    g = c.post(f"/api/agent/{job}/guardrails", json={"metrics": [same, value, bad]})
    assert g.status_code == 200, g.text
    g = g.json()
    assert g["note"].startswith("Three more metrics were checked") and "No verdict" in g["note"]
    main = s["view"]["estimate"]
    assert (
        g["results"][0]["estimate"]["value"] == main["value"]
        and g["results"][0]["estimate"]["low"] == main["low"]
    )
    assert (
        g["results"][1]["status"] == "reading" and g["results"][1]["estimate"]["value"] > 0
    )  # 20 per purchase
    assert g["results"][1]["estimate"]["value"] == pytest.approx(20 * main["value"])
    assert g["results"][2]["status"] == "error" and "no table 'nope'" in g["results"][2]["text"]
    assert (
        c.get(f"/api/agent/{job}").json()["view"]["estimate"] == main
    )  # the main verdict is unchanged
    assert c.post(f"/api/agent/{job}/guardrails", json={"metrics": [same] * 4}).status_code == 400
    exported = c.get(f"/api/reviews/{s['review']}/export").text
    assert "Other metrics" in exported and "Spend" in exported

    spec = s["spec"] | {"estimand": "ATE"}
    assert c.post(f"/api/agent/{job}/rerun", json=spec).status_code == 200
    assert c.get(f"/api/reviews/{s['review']}").json()["edited_by_person"] is True


def test_the_easy_random_test_comes_last(tmp_path):
    """ADR-050 (was P4.4): open with the claim that misleads; the plain A/B test comes last."""
    from ceteris.demo_company.generate import DEV, build

    build(DEV, tmp_path / "co")
    c = TestClient(
        create_app(
            provider_factory=lambda: FakeProvider([]),
            company_dir=tmp_path / "co",
            home=tmp_path / "h",
        )
    )
    co = c.get("/api/agent/company").json()
    third, second, first = co["examples"]
    assert DEV.ab_title.lower() in first.lower()  # the random A/B test
    assert "win-back" in second.lower()
    assert "smart search" in third.lower()


class _Down:
    model = "first-model"

    def complete(self, system, prompt, schema):
        raise ConnectionError("provider down")


class _Slow(FakeProvider):
    def complete(self, system, prompt, schema):
        time.sleep(0.2)
        return super().complete(system, prompt, schema)


def test_states_say_the_stage_and_which_model_answered(files, tmp_path):  # noqa: F811
    """P4.5: the first provider is down; the fallback answers, and the page is told which one did."""
    from ceteris.llm.groq import FallbackProvider

    c = _workspace(files, tmp_path, lambda: FallbackProvider([_Down(), FakeProvider(_script())]))
    _, s = _ask(c)
    assert not s["error"] and s["primary_model"] == "first-model" and s["model"] == "fake"
    assert {x["model"] for x in s["steps"]} == {"fake"} and s["models"] == ["fake"]
    assert (
        s["budgets"] == {"find": 8, "rollout": 4, "table": 6, "explain": 1}
        and s["stage"] == "explain"
    )
    assert [x["stage"] for x in s["steps"]][:2] == ["find", "find"]
    assert c.get(f"/api/reviews/{s['review']}").json()["model"] == "fake"


def test_a_cancelled_run_is_not_saved(files, tmp_path):  # noqa: F811
    c = _workspace(files, tmp_path, lambda: _Slow(_script()))
    _, s = _ask(c, cancel=True)
    assert s["cancel"] and not s.get("review") and "cancelled" in s["view"]["headline"]
    assert c.get("/api/reviews").json()["reviews"] == []


def test_a_workspace_suggests_questions(files, tmp_path):  # noqa: F811
    c = _workspace(files, tmp_path, lambda: FakeProvider([]))
    co = c.get("/api/agent/company").json()
    assert co["simulated"] is False and co["examples"] and "new checkout" in co["examples"][0]


def test_saves_in_the_same_second_keep_their_order(tmp_path):
    ids = [launch_log.save(tmp_path, "review", question=str(i)) for i in range(20)]
    assert [r["id"] for r in launch_log.list_all(tmp_path)] == ids[::-1]
