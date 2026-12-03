# ruff: noqa: E501  (SQL in a test string)
"""ADR-021 agent mode: a scripted whole run on a small simulated company (no live LLM)."""

import dataclasses
import json

import pandas as pd
import pytest

from ceteris.agent.loop import AgentStep, run_agent
from ceteris.agent.tools import Company, Workspace, call
from ceteris.demo_company.generate import DEV, build
from ceteris.llm.fake import FakeProvider

SMALL = dataclasses.replace(DEV, n_users=4000)


@pytest.fixture(scope="module")
def company(tmp_path_factory):
    folder = tmp_path_factory.mktemp("co")
    built = build(SMALL, folder)
    return Company(folder), built.truths


def step(tool, reason="r", **args):
    return AgentStep(reason=reason, tool=tool, args_json=json.dumps(args)).model_dump_json()


TABLE_SQL = """
select u.user_id,
  case when s.user_id is not null then 1 else 0 end as got,
  case when p.user_id is not null then 1 else 0 end as promo,
  u.plan, u.acquisition_channel,
  sum(case when o.order_date >= '2026-04-06' and o.order_date < '2026-05-04' then 1 else 0 end) as after,
  sum(case when o.order_date >= '2026-03-09' and o.order_date < '2026-04-06' then 1 else 0 end) as before,
  sum(case when o.order_date >= '2026-02-09' and o.order_date < '2026-03-09' then 1 else 0 end) as before2
from users u
left join orders o on o.user_id = u.user_id
left join (select user_id from flag_exposures where feature_key = 'smart_search') s on s.user_id = u.user_id
left join (select user_id from flag_exposures where feature_key = 'free_shipping_in') p on p.user_id = u.user_id
where u.signup_date < '2026-02-09'
group by u.user_id
"""


def orders(name, a, b):
    return {"name": name, "table": "orders", "unit_column": "user_id", "date_column": "order_date",
            "kind": "count", "window": {"start": a, "end": b}}  # fmt: skip


REQUEST = {
    "unit_table": "users", "unit_column": "user_id", "existed_before": "2026-02-09", "created_column": "signup_date",
    "exposure": {"source": "exposure_table", "table": "flag_exposures", "unit_column": "user_id",
                 "feature_column": "feature_key", "feature": "smart_search", "date_column": "first_seen", "before": "2026-05-04"},
    "outcome": orders("after", "2026-04-06", "2026-05-04"),
    "baseline": orders("before", "2026-03-09", "2026-04-06"),
    "pre_baseline": orders("before2", "2026-02-09", "2026-03-09"),
    "traits": ["plan", "acquisition_channel"],
    "other_launches": [{"source": "exposure_table", "table": "flag_exposures", "unit_column": "user_id",
                        "feature_column": "feature_key", "feature": "free_shipping_in", "name": "promo"}],
    "group_column": "country",
    "launch_date": "2026-04-06",
}  # fmt: skip


def overlap_run_script():
    """A whole staged run (ADR-033): find, rollout, table; code analyses; explain."""
    return [
        step("search_docs", query="smart search launch"),
        step("read_doc", doc_id="ticket-118"),
        step("read_flag", feature="smart_search"),
        step("found_launch", feature="smart_search", launch_date="2026-04-06", source="ticket-118"),
        step(
            "propose_rollout",
            rollout_type="targeted",  # the flag's rule decides: staggered
            evidence_source="ticket-118",
            evidence_quote="Other platforms and countries keep the current version for now.",
            drivers=["platform", "country"],
        ),
        step("propose_table", name="t", request=REQUEST),
        json.dumps({"plain_words": "Words."}),  # the report paragraph, requested during analyse
        step(
            "finish",
            summary="Smart search went to two markets; a promo overlapped and was adjusted for.",
        ),
    ]


def test_whole_run_reaches_the_pipeline_and_reports_every_step(company):
    co, truths = company
    fake = FakeProvider(overlap_run_script())
    res = run_agent("Did smart search increase orders per customer?", co, fake)
    assert res.workspace.result is not None and res.workspace.result.verdict is not None
    assert res.workspace.result.verdict.method.method == "adjusted_difference_in_differences"
    md = res.markdown
    assert "free_shipping_in" in md and "How the agent got here" in md and "```sql" in md
    assert "Where each part of this answer comes from" in md
    assert "Code: taken from the exposure log itself" in md and "Computed by code" in md
    assert "Traits adjusted for" in md and "promo" in md
    # A dated launch: the flag's attributes define the group and are reported, never adjusted for.
    assert set(res.workspace.analysis_args["group_defined_by"]) == {"platform", "country"}
    assert res.workspace.analysis_args["drivers"] == []


def test_no_data_value_ever_reaches_the_llm(company):
    co, _ = company
    fake = FakeProvider(overlap_run_script())
    run_agent("Did smart search increase orders per customer?", co, fake)
    prompts = " ".join(c["system"] + c["prompt"] for c in fake.calls)
    orders = pd.read_sql_query("select amount from orders limit 300", co.db._connect())
    leaked = [a for a in orders.amount.astype(str) if len(a) >= 5 and a in prompts]
    assert not leaked, leaked[:5]


def test_quotes_must_be_verbatim_and_sql_read_only(company):
    co, _ = company
    ws = Workspace(company=co, provider=FakeProvider([]), question="q", free_sql=True)
    call(ws, "run_query", json.dumps({"name": "t", "sql": "select user_id from users"}))
    bad = call(
        ws,
        "analyze",
        json.dumps({"dataset": "t", "rollout_type": "targeted", "evidence_source": "ticket-118"}),
    )
    assert "hasn't been read" in bad
    call(ws, "read_doc", json.dumps({"doc_id": "ticket-118"}))
    bad = call(
        ws,
        "analyze",
        json.dumps(
            {
                "dataset": "t",
                "rollout_type": "targeted",
                "evidence_source": "ticket-118",
                "evidence_quote": "It went to everyone at random.",
            }
        ),
    )
    assert "word for word" in bad
    assert "Only SELECT" in call(
        ws, "run_query", json.dumps({"name": "x", "sql": "delete from users"})
    )


def test_query_results_show_shape_only(company):
    co, _ = company
    ws = Workspace(company=co, provider=FakeProvider([]), question="q", free_sql=True)
    obs = call(ws, "run_query", json.dumps({"name": "o", "sql": "select amount from orders"}))
    assert "rows" in obs and "distinct" in obs
    assert not any(str(v) in obs for v in ws.tables["o"].amount.head(50) if len(str(v)) >= 5)


def test_a_stage_that_runs_out_of_steps_ends_with_no_analysis(company):
    co, _ = company
    fake = FakeProvider(
        [step("list_tables")] * 8
    )  # list_tables isn't a 'find' tool: each step is used up
    res = run_agent("q", co, fake)
    assert res.stopped.startswith("no analysis: could not find the launch and its date in 8 steps")
    assert "isn't available while trying to find the launch" in res.steps[0].observation
    assert "No analysis" in res.markdown and res.workspace.result is None


def test_the_model_cannot_finish_before_the_analysis_ran(company):
    co, _ = company
    script = [step("finish", summary="The pipeline refused.")] * 8
    res = run_agent("q", co, FakeProvider(script))
    assert res.workspace.result is None and res.summary == ""
    assert "refused" not in res.markdown.split("How the agent got here")[0]


def test_a_failed_table_stage_ends_without_any_pipeline_claim(company):
    co, _ = company
    bad = {**REQUEST, "exposure": {**REQUEST["exposure"], "feature": "no_such_feature"}}
    script = overlap_run_script()[:5] + [step("propose_table", name="t", request=bad)] * 6
    res = run_agent("Did smart search increase orders?", co, FakeProvider(script))
    assert res.stopped.startswith("no analysis: could not define the analysis table in 6 steps")
    assert "nobody in the table got the change" in res.stopped
    assert res.workspace.result is None and [s.stage for s in res.steps].count("table") == 6


def test_run_query_is_refused_unless_expert_sql_is_on(company):
    co, _ = company
    ws = Workspace(company=co, provider=FakeProvider([]), question="q")
    obs = call(ws, "run_query", json.dumps({"name": "t", "sql": "select user_id from users"}))
    assert obs.startswith("Error: run_query is off") and "t" not in ws.tables


def test_cancel_stops_between_steps(company):
    co, _ = company
    calls = iter([False, False, True])
    res = run_agent(
        "q", co, FakeProvider(overlap_run_script()), should_stop=lambda: next(calls, True)
    )
    assert res.stopped == "the person cancelled the run" and len(res.steps) == 2


def test_truths_are_not_inside_the_company_folder(company):
    co, truths = company
    everything = co.flags_text + " ".join(co.docs.values())
    for s in truths["scenarios"].values():
        assert f"{s['truth']:.4f}" not in everything
    assert not list(co.folder.glob("*truth*"))


def test_web_ask_runs_the_agent_and_returns_the_report(company, tmp_path):
    import time

    from fastapi.testclient import TestClient

    from ceteris.web.app import create_app

    co, _ = company
    fake = FakeProvider(overlap_run_script())
    c = TestClient(
        create_app(provider_factory=lambda: fake, company_dir=co.folder), headers={"x-ceteris": "1"}
    )
    info = c.get("/api/agent/company").json()
    assert "orders" in info["tables"] and info["examples"]
    job = c.post("/api/agent", json={"question": "Did smart search increase orders?"}).json()["job"]
    for _ in range(200):
        s = c.get(f"/api/agent/{job}").json()
        if s["done"]:
            break
        time.sleep(0.1)
    assert s["done"] and not s["error"], s["error"]
    assert [x["tool"] for x in s["steps"]][:3] == ["search_docs", "read_doc", "read_flag"]
    assert "How the agent got here" in s["markdown"]
    # Handoff T4: edit an assumption and re-run in code only (the fake has no responses left).
    spec = s["spec"]
    spec["covariates"] = spec["covariates"][:1]
    spec["edited_by_person"] = ["covariates"]
    r = c.post(f"/api/agent/{job}/rerun", json=spec)
    assert r.status_code == 200, r.text
    assert r.json()["verdict"] is not None and "Traits adjusted for" in r.json()["markdown"]
    bad = c.post(f"/api/agent/{job}/rerun", json={**spec, "outcome": "nope"})
    assert bad.status_code == 400 and "isn't a column" in bad.text
    assert c.post(f"/api/agent/{job}/cancel").json() == {"cancelled": True}


def test_one_failed_model_call_is_retried(company, monkeypatch):
    co, _ = company

    class Flaky(FakeProvider):
        def complete(self, system, prompt, schema):
            if not getattr(self, "failed", False):
                self.failed = True
                raise TimeoutError("timed out")
            return super().complete(system, prompt, schema)

    monkeypatch.setattr("ceteris.agent.loop.RETRY_WAITS", (0, 0))
    res = run_agent("q", co, Flaky(overlap_run_script()))
    assert res.workspace.result is not None and [s.tool for s in res.steps][0] == "search_docs"


def test_only_category_labels_are_shown_never_numbers_or_identifiers(company):
    co, _ = company
    ws = Workspace(company=co, provider=FakeProvider([]), question="q", free_sql=True)
    obs = call(
        ws,
        "run_query",
        json.dumps({"name": "x", "sql": "select variation, user_id, signup_date from flag_exposures "
                    "join users using (user_id)"}),
    )  # fmt: skip
    assert "labels: control, on, treatment" in obs
    assert "signup_date (text" in obs and "2026-" not in obs  # many-valued text: no labels
    tiny = call(
        ws, "run_query", json.dumps({"name": "y", "sql": "select country from users limit 5"})
    )
    assert "labels" not in tiny  # too few rows to count as categories


def test_a_table_with_repeated_units_is_refused(company):
    co, _ = company
    ws = Workspace(company=co, provider=FakeProvider([]), question="q", free_sql=True)
    call(ws, "read_doc", json.dumps({"doc_id": "ticket-101"}))
    call(ws, "run_query", json.dumps({"name": "dup", "sql": "select u.user_id, o.amount from users u "
         "join orders o using (user_id)"}))  # fmt: skip
    obs = call(ws, "analyze", json.dumps({"dataset": "dup", "rollout_type": "unknown"}))
    assert "appear more than once" in obs


def test_describe_shows_shared_labels_only(company, tmp_path):
    import shutil
    import sqlite3

    co, _ = company
    folder = tmp_path / "co2"
    shutil.copytree(co.folder, folder)
    with sqlite3.connect(folder / "company.db") as con:
        con.execute("create table people (user_id int, email text, tier text)")
        rows = [(i, f"person{i}@example.com", "gold" if i % 2 else "silver") for i in range(60)]
        con.executemany("insert into people values (?,?,?)", rows)
    ws = Workspace(company=Company(folder), provider=FakeProvider([]), question="q")
    text = call(ws, "describe_table", json.dumps({"table": "people"}))
    assert "labels: gold, silver" in text or "labels: silver, gold" in text
    assert "@example.com" not in text


def test_quotes_ignore_formatting_marks_and_units_must_not_repeat(company):
    co, _ = company
    ws = Workspace(company=co, provider=FakeProvider([]), question="q", free_sql=True)
    call(ws, "read_doc", json.dumps({"doc_id": "ticket-101"}))
    call(ws, "run_query", json.dumps({"name": "dup", "sql": "select u.user_id as unit, "
         "case when o.order_id is null then 0 else 1 end as got, 1 as y from users u "
         "left join orders o using (user_id)"}))  # fmt: skip
    args = {"dataset": "dup", "unit": "unit", "treatment": "got", "outcome": "y",
            "rollout_type": "randomized", "evidence_source": "ticket-101",
            "evidence_quote": "experiment in the flag tool (checkout_redesign), starting"}  # fmt: skip
    obs = call(ws, "analyze", json.dumps(args))
    assert "appear more than once" in obs  # the quote (without backticks) passed; units repeat


def test_prompt_never_exceeds_the_size_cap_however_long_the_run(company):
    from ceteris.agent.loop import Step, _history
    from ceteris.llm.provider import MAX_PROMPT_CHARS

    co, _ = company
    script = [step("search_docs", query="smart search " * 300) for _ in range(8)]
    fake = FakeProvider(script)
    run_agent("q" * 400, co, fake)
    assert max(len(c["system"]) + len(c["prompt"]) for c in fake.calls) <= MAX_PROMPT_CHARS
    steps = [Step("r", "run_query", "x" * 600, "y" * 900, 1.0) for _ in range(30)]
    assert len(_history(steps, 3000)) <= 3000 and "earlier steps not shown" in _history(steps, 3000)


def test_an_edited_table_request_recompiles_without_the_model(company):
    from ceteris.agent.tools import rerun

    co, _ = company
    res = run_agent("Did smart search increase orders?", co, FakeProvider(overlap_run_script()))
    ws = res.workspace
    ws.provider = FakeProvider([])  # any model call would fail
    req = json.loads(json.dumps(ws.spec.table_request))
    req["traits"] = ["plan"]  # the person drops a trait and narrows the outcome window
    req["outcome"]["window"]["end"] = "2026-04-27"
    for m in ("baseline", "pre_baseline"):
        req[m]["window"]["start"] = {"baseline": "2026-03-16", "pre_baseline": "2026-02-23"}[m]
        req[m]["window"]["end"] = {"baseline": "2026-04-06", "pre_baseline": "2026-03-16"}[m]
    edited = ws.spec.model_copy(
        update={"table_request": req, "edited_by_person": ("table_request",)}
    )
    out, problems = rerun(ws, edited)
    assert out is not None and out.verdict is not None, problems
    assert ws.spec.outcome_window == ("2026-04-06", "2026-04-27")
    assert [c.column for c in ws.spec.covariates] == ["plan", "promo"]
    assert ws.spec.edited_by_person == ("table_request",) and "'2026-04-27'" in ws.spec.dataset_sql
    bad = json.loads(json.dumps(req))
    bad["outcome"]["window"]["start"] = "2026-04-01"
    none, problems = rerun(ws, ws.spec.model_copy(update={"table_request": bad}))
    assert none is None and any("before the launch" in p.message for p in problems)


def test_a_second_reading_that_disagrees_is_a_doubt_and_changes_nothing(company):
    """Launch roadmap D-C / P1.4: no flag decides the email send, so its quote is read a second time."""
    co, _ = company
    ws_steps = [
        step("read_doc", doc_id="ticket-140"),
        step("found_launch", feature="winback_may", launch_date="2026-05-18", source="ticket-140"),
        step("propose_rollout", rollout_type="randomized", evidence_source="ticket-140",
             evidence_quote="The score lives in the data science team's notebook and isn't in the warehouse."),
        json.dumps({"agree": False, "reason": "It names a score, not chance."}),  # the second reading
        step("propose_table", name="t", request={
            "unit_table": "users", "unit_column": "user_id",
            "exposure": {"source": "event_table", "table": "email_events", "unit_column": "user_id",
                         "rule": [{"column": "campaign", "op": "=", "value": "winback_may"},
                                  {"column": "event", "op": "=", "value": "sent"}]},
            "outcome": orders("orders_2w", "2026-05-18", "2026-06-01"), "traits": ["plan"],
            "launch_date": "2026-05-18"}),
        json.dumps({"plain_words": "Words."}),
        step("finish", summary="The send was compared with everyone else."),
    ]  # fmt: skip
    res = run_agent("Did the win-back email bring customers back?", co, FakeProvider(ws_steps))
    ws = res.workspace
    assert ws.second_reading == {"agree": False, "reason": "It names a score, not chance."}
    assert (
        ws.result is not None and ws.spec.rollout_type == "randomized"
    )  # the verdict path is unchanged
    assert "**Open doubt:** a second, independent reading" in res.markdown
    assert "DID NOT agree" in res.markdown
    assert any("did not confirm 'randomized'" in p.message for p in ws.problems)


def test_a_launch_to_groups_needs_a_group_column(company):
    co, _ = company
    no_group = {k: v for k, v in REQUEST.items() if k != "group_column"}
    script = overlap_run_script()[:5] + [step("propose_table", name="t", request=no_group)] * 6
    res = run_agent("Did smart search increase orders?", co, FakeProvider(script))
    assert res.workspace.result is None and "needs group_column" in res.stopped


def test_a_provider_with_native_tool_calls_runs_every_stage(company):
    """ADR-035: the loop takes the provider's own tool calls; each stage offers only its tools."""
    from ceteris.llm.provider import StepReply

    co, _ = company
    script = [json.loads(json.loads(s)["args_json"]) | {"_tool": json.loads(s)["tool"]}
              for s in overlap_run_script() if "tool" in json.loads(s)]  # fmt: skip

    class Native(FakeProvider):
        model = "native-fake"

        def __init__(self):
            super().__init__([json.dumps({"plain_words": "Words."})])
            self.offered = []

        def complete_step(self, system, prompt, tools):
            self.offered.append([t.name for t in tools])
            a = dict(script.pop(0))
            return StepReply(a.pop("_tool"), a, "because", 1, 1, True)

    p = Native()
    res = run_agent("Did smart search increase orders?", co, p)
    assert res.workspace.result is not None and all(s.native for s in res.steps)
    assert p.offered[0] == ["search_docs", "read_doc", "read_flag", "search_logs", "found_launch"]
    assert p.offered[-1] == ["finish"] and res.summary


def test_a_refused_off_stage_call_uses_up_a_step_and_the_run_goes_on(company):
    from ceteris.llm.provider import OffStageToolError, StepReply

    co, _ = company
    script = [json.loads(json.loads(s)["args_json"]) | {"_tool": json.loads(s)["tool"]}
              for s in overlap_run_script() if "tool" in json.loads(s)]  # fmt: skip

    class Native(FakeProvider):
        model = "native-fake"
        refused = False

        def complete_step(self, system, prompt, tools):
            if not self.refused:
                self.refused = True
                raise OffStageToolError("propose_table")
            a = dict(script.pop(0))
            return StepReply(a.pop("_tool"), a, "", 1, 1, True)

    res = run_agent("q", co, Native([json.dumps({"plain_words": "W."})]))
    assert res.steps[0].tool == "propose_table" and "isn't available" in res.steps[0].observation
    assert res.workspace.result is not None


# ADR-043: found_launch opens a cited source the model hadn't read, and keeps it only if it gives the date.
def test_found_launch_opens_an_unread_source_that_gives_the_date(company):
    from ceteris.agent.stages import found_launch

    co, _ = company
    ws = Workspace(company=co, provider=FakeProvider([]), question="q")
    out = found_launch(
        ws, {"feature": "checkout_redesign", "launch_date": "2026-05-04", "source": "release-notes"}
    )
    assert ws.launch == {
        "feature": "checkout_redesign",
        "launch_date": "2026-05-04",
        "source": "release-notes",
    }
    assert "opened for you" in out
    assert "release-notes" in ws.read_texts  # recorded as read, as read_doc would


def test_found_launch_refuses_an_unread_source_without_the_date(company):
    from ceteris.agent.stages import found_launch
    from ceteris.agent.tools import ToolError

    co, _ = company
    ws = Workspace(company=co, provider=FakeProvider([]), question="q")
    with pytest.raises(ToolError, match="doesn't mention 2026-05-11"):
        found_launch(
            ws,
            {
                "feature": "checkout_redesign",
                "launch_date": "2026-05-11",
                "source": "release-notes",
            },
        )
    assert ws.launch is None
    with pytest.raises(ToolError, match="hasn't been read"):
        found_launch(ws, {"feature": "x", "launch_date": "2026-05-04", "source": "no-such-doc"})
    assert ws.launch is None


@pytest.mark.parametrize(
    ("text", "ok"),
    [
        ("- 04 May: Checkout redesign experiment started.", True),
        ("Started on May 4th, 2026", True),
        ("launch: 2026-05-04", True),
        ("4-May rollout", True),
        ("- 14 May: something else", False),
        ("May 40 items", False),
        ("04 March", False),
    ],
)
def test_mentions_date(text, ok):
    from datetime import date

    from ceteris.agent.stages import mentions_date

    assert mentions_date(text, date(2026, 5, 4)) is ok


# ADR-044: propose_rollout opens an unread source too; the quote must still be word for word.
def test_propose_rollout_opens_an_unread_source_and_still_checks_the_quote(company):
    from ceteris.agent.stages import propose_rollout
    from ceteris.agent.tools import ToolError

    co, _ = company
    ws = Workspace(company=co, provider=FakeProvider([]), question="q")
    ws.launch = {"feature": "checkout_redesign", "launch_date": "2026-05-04", "source": "x"}
    with pytest.raises(ToolError, match="word for word"):
        propose_rollout(ws, {"rollout_type": "randomized", "evidence_source": "release-notes",
                             "evidence_quote": "Assignment is random per customer, said nobody here."})  # fmt: skip
    assert ws.rollout is None and "release-notes" in ws.read_texts
    ws2 = Workspace(company=co, provider=FakeProvider([]), question="q")
    ws2.launch = ws.launch
    propose_rollout(ws2, {"rollout_type": "randomized", "evidence_source": "release-notes",
                          "evidence_quote": "Checkout redesign experiment started."})  # fmt: skip
    assert ws2.rollout["rollout_type"] == "randomized"
    with pytest.raises(ToolError, match="hasn't been read"):
        propose_rollout(
            ws2,
            {"rollout_type": "randomized", "evidence_source": "no-such-doc", "evidence_quote": "x"},
        )
