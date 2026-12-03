"""Handoff T8: every refusal ends with a concrete holdout: people per group and weeks."""

import re

from ceteris.readiness import Readiness
from ceteris.refusal import holdout_plan
from ceteris.schema import CausalQuestion

Q = CausalQuestion(treatment="t", outcome="orders", unit="customer", estimand="ATT")


def ready(n1=2500, n0=2500, sd=1.0, mean=2.0):
    return Readiness(n_treated=n1, n_control=n0, sd=sd, mean=mean)


def test_plan_names_people_per_group_and_weeks():
    text = holdout_plan(Q, ready())
    assert re.search(r"about [\d,]+ per group \([\d,]+ in total\) for 4 weeks", text)


def test_a_claimed_change_sets_the_target():
    text = holdout_plan(Q, ready(), claimed_relative=0.18)
    assert "the claimed +18%" in text and "0.36" in text  # 18% of a mean of 2.0 orders


def test_too_few_people_is_said_plainly():
    text = holdout_plan(Q, ready(n1=100, n0=100), claimed_relative=0.01)
    assert "enough only for effects of about" in text


def test_hidden_driver_refusal_ends_with_a_number_of_customers():
    import dataclasses
    import json
    import tempfile
    from pathlib import Path

    from ceteris.agent.tools import Company, Workspace, call
    from ceteris.demo_company.generate import DEV, build
    from ceteris.llm.fake import FakeProvider

    with tempfile.TemporaryDirectory() as d:
        build(dataclasses.replace(DEV, n_users=3000), Path(d))
        ws = Workspace(
            Company(d), FakeProvider([json.dumps({"plain_words": "w"})] * 2), "q", free_sql=True
        )
        call(ws, "read_doc", json.dumps({"doc_id": "ticket-140"}))
        sql = (
            "select u.user_id, case when x.user_id is null then 0 else 1 end as sent, u.plan, "
            "1.0 * (u.user_id % 3) as y from users u left join (select distinct user_id from "
            "email_events where event = 'sent') x using (user_id)"
        )
        call(ws, "run_query", json.dumps({"name": "e", "sql": sql}))
        quote = "The score lives in the data science team's notebook and isn't in the warehouse."
        call(ws, "analyze", json.dumps({
            "dataset": "e", "feature": "winback_may", "unit": "user_id", "treatment": "sent",
            "outcome": "y", "rollout_type": "targeted", "evidence_source": "ticket-140",
            "evidence_quote": quote, "drivers": ["churn-risk score"], "covariates": ["plan"],
            "launch_date": "2026-05-18",
        }))  # fmt: skip
        md = ws.result.markdown
    assert re.search(r"about [\d,]+ per group", md), md[:600]
