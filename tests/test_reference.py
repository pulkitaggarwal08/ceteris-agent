# ruff: noqa: E501
"""Gate (a) scorer for P1.5 (evals/agent/reference.py), tested on dev2 before held-out 3 exists."""

import dataclasses

import pytest

from ceteris.agent import stages
from ceteris.agent.table import Exposure, Filter
from ceteris.agent.tools import Company, Workspace
from ceteris.demo_company.generate import DEV2, build
from ceteris.llm.fake import FakeProvider
from evals.agent.reference import EXPECTED_ROLLOUT, fields_right, reference

W = dataclasses.replace(DEV2, n_users=4000)
DRIVERS = {"hidden_driver": ["churn-risk score"], "targeted_overlap": []}


@pytest.fixture(scope="module")
def co(tmp_path_factory):
    folder = tmp_path_factory.mktemp("dev2")
    build(W, folder)
    return Company(folder)


def accepted(co, key, req):
    ws = Workspace(company=co, provider=FakeProvider([]), question="q")
    ws.launch = {"feature": "x", "launch_date": req.launch_date, "source": "s"}
    kind = EXPECTED_ROLLOUT[key]
    ws.rollout = {"rollout_type": kind, "evidence_source": "s", "evidence_quote": "q",
                  "drivers": DRIVERS.get(key, []), "group_defined_by": ["platform", "country"] if kind == "staggered" else [],
                  "stated_split": None}  # fmt: skip
    ws.launch["feature"] = req.exposure.feature
    stages.define_table(ws, {"name": "t", "request": req.model_dump(mode="json")})
    return ws


@pytest.mark.parametrize("key", ["random_ab", "zero_effect", "hidden_driver"])
def test_the_reference_itself_scores_every_field_right(co, key):
    f = fields_right(W, key, accepted(co, key, reference(W, key)))
    assert all(f.values()), f


def test_a_dated_launch_needs_baselines_the_overlap_and_a_group(co):
    req = reference(W, "targeted_overlap").model_copy(update={
        "group_column": "country",
        "other_launches": (Exposure(source="exposure_table", table=W.t_exposures, unit_column="user_id",
                                    feature_column="feature_key", feature=W.ov_key, name="promo"),),
    })  # fmt: skip
    f = fields_right(W, "targeted_overlap", accepted(co, "targeted_overlap", req))
    assert all(f.values()), f
    bare = fields_right(
        W, "targeted_overlap", accepted(co, "targeted_overlap", reference(W, "targeted_overlap"))
    )
    assert not bare["overlap"] and bare["group"] and bare["treated"] and bare["baseline"]


def test_counting_the_later_market_as_treated_is_wrong(co):
    ref = reference(W, "targeted_overlap")
    rule = Exposure(source="attribute_rule", table=W.t_users, unit_column="user_id",
                    rule=(Filter(column=W.c_platform, op="=", value=W.tg_platform),
                          Filter(column=W.c_country, op="in", value=(*W.tg_countries, W.exp_country))))  # fmt: skip
    ws = Workspace(company=co, provider=FakeProvider([]), question="q")
    ws.launch = {"feature": W.tg_key, "launch_date": ref.launch_date, "source": "s"}
    ws.rollout = {"rollout_type": "staggered", "evidence_source": "s", "evidence_quote": "q", "drivers": [],
                  "group_defined_by": ["platform", "country"], "stated_split": None}  # fmt: skip
    try:
        stages.define_table(
            ws,
            {
                "name": "t",
                "request": ref.model_copy(update={"exposure": rule}).model_dump(mode="json"),
            },
        )
    except (
        stages.ToolError
    ) as e:  # the exposure-log check may already refuse it: also "not specified right"
        assert "exposure log" in str(e)
        return
    assert not fields_right(W, "targeted_overlap", ws)["treated"]


def test_counting_orders_instead_of_converting_is_wrong(co):
    ref = reference(W, "random_ab")
    wrong = ref.model_copy(update={"outcome": ref.outcome.model_copy(update={"kind": "count"})})
    f = fields_right(W, "random_ab", accepted(co, "random_ab", wrong))
    assert f["treated"] and not f["outcome"]


def test_no_accepted_table_gets_every_table_field_wrong():
    f = fields_right(W, "hidden_driver", None)
    assert not any(f.values()) and set(f) == {
        "rollout_type",
        "launch_date",
        "treated",
        "outcome",
        "driver_named",
    }
