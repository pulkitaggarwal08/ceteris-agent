# ruff: noqa: E501
"""Handoff T4 (ADR-024): AnalysisSpec, validate_spec, flag-decided rollout and a model-free re-run."""

import dataclasses
import json

import pytest

from ceteris.agent.spec import AnalysisSpec
from ceteris.agent.tools import Company, Workspace, call, rerun
from ceteris.demo_company.generate import DEV, build
from ceteris.llm.fake import FakeProvider

SMALL = dataclasses.replace(DEV, n_users=3000)


def win(col, a, b):
    return (
        f"sum(case when o.order_date >= '{a}' and o.order_date < '{b}' then 1 else 0 end) as {col}"
    )


SQL = f"""select u.user_id, u.plan, u.country, u.platform,
 case when s.user_id is not null then 1 else 0 end as got,
 case when p.user_id is not null then 1 else 0 end as promo,
 {win("after", "2026-04-06", "2026-05-04")}, {win("before", "2026-03-09", "2026-04-06")},
 {win("before2", "2026-02-09", "2026-03-09")}, {win("leaky", "2026-03-09", "2026-04-20")}
 from users u left join orders o on o.user_id = u.user_id
 left join (select user_id from flag_exposures where feature_key = 'smart_search') s on s.user_id = u.user_id
 left join (select user_id from flag_exposures where feature_key = 'free_shipping_in') p on p.user_id = u.user_id
 where u.signup_date < '2026-02-09' group by u.user_id"""

ARGS = {
    "dataset": "t", "feature": "smart_search", "unit": "user_id", "treatment": "got", "outcome": "after",
    "rollout_type": "targeted",  # wrong on purpose: the flag decides
    "evidence_source": "ticket-118",
    "evidence_quote": "Other platforms and countries keep the current version for now.",
    "covariates": ["plan", "promo", "before"], "baseline": "before", "pre_baseline": "before2",
    "launch_date": "2026-04-06", "outcome_window": ["2026-04-06", "2026-05-04"],
}  # fmt: skip


@pytest.fixture(scope="module")
def ws(tmp_path_factory):
    folder = tmp_path_factory.mktemp("co")
    build(SMALL, folder)
    w = Workspace(
        company=Company(folder),
        provider=FakeProvider([json.dumps({"plain_words": "Words."})] * 3),
        question="q",
        free_sql=True,  # these tests exercise the expert path's guards (ADR-032)
    )
    call(w, "read_doc", json.dumps({"doc_id": "ticket-118"}))
    call(w, "read_flag", json.dumps({"feature": "smart_search"}))
    call(w, "run_query", json.dumps({"name": "t", "sql": SQL}))
    return w


def test_the_flag_decides_the_rollout_and_static_traits_pass(ws):
    obs = call(ws, "analyze", json.dumps({**ARGS, "covariates": ["plan", "promo"]}))
    assert obs.startswith(("Answer", "Refused")), obs
    assert ws.spec.rollout_type == "staggered"  # from the flag, not the agent's "targeted"
    assert set(ws.spec.group_defined_by) == {"platform", "country"} and ws.spec.drivers == ()
    timing = {c.column: c.kind for c in ws.spec.covariates}
    assert timing["plan"] == "static"
    assert any("from the flag" in p.message for p in ws.problems)


def test_a_trait_measured_after_the_launch_is_rejected(ws):
    obs = call(ws, "analyze", json.dumps({**ARGS, "covariates": ["plan", "leaky"]}))
    assert "after the launch" in obs and obs.startswith("Error")


def test_a_bounded_before_launch_trait_passes(ws):
    call(
        ws, "analyze", json.dumps({**ARGS, "covariates": ["plan", "before"], "baseline": "before"})
    )
    # 'before' is also the baseline; the timing check reads its SQL window and accepts it
    timing = {c.column: (c.kind, c.source_date_column) for c in ws.spec.covariates}
    assert timing["before"] == ("before_launch", "order_date")


def test_spec_round_trips_and_an_edited_spec_reruns_without_the_model(ws):
    call(ws, "analyze", json.dumps({**ARGS, "covariates": ["plan", "promo"]}))
    spec = AnalysisSpec.model_validate_json(ws.spec.model_dump_json())
    assert spec == ws.spec
    ws.provider = FakeProvider([])  # any model call would fail
    edited = spec.model_copy(
        update={"covariates": spec.covariates[:1], "edited_by_person": ("covariates",)}
    )
    res, problems = rerun(ws, edited)
    assert res is not None and res.verdict is not None
    assert ws.spec.edited_by_person == ("covariates",)
    bad, problems = rerun(ws, spec.model_copy(update={"outcome": "nope"}))
    assert bad is None and any(p.fatal for p in problems)


def test_timing_reads_between_and_date_functions_and_never_blocks_on_unreadable_sql():
    from ceteris.agent.spec import ColumnTiming, check_timing

    cov = ColumnTiming(column="b", kind="before_launch", source_date_column="order_date")
    ok_between = "select sum(case when o.order_date between '2026-03-01' and '2026-04-05' then 1 else 0 end) as b from orders o"
    ok_func = "select sum(case when o.order_date >= date('2026-04-06', '-28 days') and o.order_date < '2026-04-06' then 1 else 0 end) as b from orders o"
    leak_between = "select sum(case when o.order_date between '2026-03-01' and '2026-04-20' then 1 else 0 end) as b from orders o"
    unreadable = "select sum(case when o.order_date >= date(:launch, '-28 days') then 1 else 0 end) as b from orders o"
    assert check_timing(ok_between, cov, "2026-04-06") is None
    assert check_timing(ok_func, cov, "2026-04-06") is None
    assert check_timing(leak_between, cov, "2026-04-06").fatal
    p = check_timing(unreadable, cov, "2026-04-06")
    assert p is not None and not p.fatal


def test_a_feature_missing_from_the_exposure_log_is_not_an_error(ws):
    call(ws, "read_doc", json.dumps({"doc_id": "ticket-140"}))
    call(
        ws,
        "run_query",
        json.dumps(
            {
                "name": "e",
                "sql": "select u.user_id, case when x.user_id is null then 0 else 1 end as sent, u.plan, 1.0 * (u.user_id % 3) as y from users u left join (select distinct user_id from email_events where event = 'sent') x using (user_id)",
            }
        ),
    )
    obs = call(
        ws,
        "analyze",
        json.dumps(
            {
                "dataset": "e",
                "feature": "winback_may",
                "unit": "user_id",
                "treatment": "sent",
                "outcome": "y",
                "rollout_type": "targeted",
                "evidence_source": "ticket-140",
                "evidence_quote": "The score lives in the data science team's notebook and isn't in the warehouse.",
                "drivers": ["churn-risk score"],
                "covariates": ["plan"],
                "launch_date": "2026-05-18",
            }
        ),
    )
    assert obs.startswith("Refused") and "churn-risk score" in obs


def test_a_column_named_as_the_feature_falls_back_to_the_one_flag_read(ws):
    obs = call(
        ws, "analyze", json.dumps({**ARGS, "feature": "got", "covariates": ["plan", "promo"]})
    )
    assert obs.startswith(("Answer", "Refused")), obs
    assert ws.spec.feature == "smart_search" and ws.spec.rollout_type == "staggered"
    assert any("used the one flag read" in p.message for p in ws.problems)


def test_a_treatment_that_disagrees_with_the_exposure_log_is_rejected(ws):
    """Held-out eval 2 (ADR-029): a treatment built from order rows inside a GROUP BY marked only
    customers with a recent order as treated, and every check passed."""
    bad = SQL.replace(
        "case when s.user_id is not null then 1 else 0 end as got",
        "case when s.user_id is not null and o.order_date >= '2026-04-06' then 1 else 0 end as got",
    )
    call(ws, "run_query", json.dumps({"name": "bad", "sql": bad}))
    obs = call(ws, "analyze", json.dumps({**ARGS, "dataset": "bad", "covariates": ["plan"]}))
    assert obs.startswith("Error") and "disagrees with the exposure log" in obs, obs
    good = call(ws, "analyze", json.dumps({**ARGS, "covariates": ["plan"]}))
    assert "exposure log" not in good


def test_a_finish_without_analysis_cannot_claim_the_pipeline_refused():
    from ceteris.agent.loop import AgentResult, render

    res = AgentResult(
        question="q", summary="The driver isn't a column, so the pipeline correctly refused."
    )
    md = render(res)
    assert "correctly refused" not in md and "no analysis ran" in md
    for fine in (
        "The score isn't in the warehouse.",
        "No analysis ran, so nothing was found.",
        "No analysis ran; the score that decided the send isn't in the warehouse.",
        "The analysis was never run because the queries timed out.",
    ):
        assert fine in render(AgentResult(question="q", summary=fine)), fine
    mixed = "No analysis ran. The pipeline found the driver missing."
    assert "found the driver" not in render(AgentResult(question="q", summary=mixed))
