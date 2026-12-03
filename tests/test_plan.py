# ruff: noqa: E501
"""Plan mode (launch roadmap P4.1, ADR-037): answerability and holdout size from past data, in code."""

import sqlite3

import numpy as np
import pandas as pd
import pytest

from ceteris.agent.table import Measure, Window, compile_metric, schema_of
from ceteris.plan import (
    Metric,
    PlanError,
    PlanRequest,
    _mde,
    make_plan,
    metric_options,
    smallest_holdout,
)
from ceteris.readiness import POWER_MULT


@pytest.fixture()
def folder(tmp_path):
    rng = np.random.default_rng(7)
    n = 4000
    users = pd.DataFrame(
        {"user_id": range(n), "country": rng.choice(["DE", "FR", "US"], n), "plan": "free"}
    )
    k = rng.poisson(2, n)
    days = pd.to_datetime("2026-01-01") + pd.to_timedelta(rng.integers(0, 120, k.sum()), unit="D")
    orders = pd.DataFrame({"order_id": range(k.sum()), "user_id": np.repeat(users.user_id, k),
                           "order_date": days.strftime("%Y-%m-%d"), "amount": rng.gamma(2, 20, k.sum())})  # fmt: skip
    log = pd.DataFrame(
        {"user_id": [1, 2], "feature_key": "x", "variation": "on", "first_seen": "2026-02-01"}
    )
    with sqlite3.connect(tmp_path / "company.db") as con:
        users.to_sql("users", con, index=False)
        orders.to_sql("orders", con, index=False)
        log.to_sql("flag_exposures", con, index=False)
    return tmp_path, users, orders


def req(**kw):
    base = {
        "metric": Metric(table="orders", kind="count", date_column="order_date"),
        "rollout": "share",
        "effect": 0.5,
        "weeks": 4,
    }
    return PlanRequest(**(base | kw))


def test_options_come_from_the_schema(folder):
    o = metric_options(folder[0])
    assert o["unit"] == "user_id" and o["unit_table"] == "users"
    tables = {
        (m["metric"]["table"], m["metric"]["kind"], m["metric"].get("value_column", ""))
        for m in o["metrics"]
    }
    assert tables == {
        ("orders", "count", ""),
        ("orders", "any", ""),
        ("orders", "sum", "amount"),
    }  # no ids, no exposure log
    assert "country" in o["traits"]


def test_history_matches_a_hand_count(folder):
    f, users, orders = folder
    p = make_plan(f, req())
    start, end = p["history"]["start"], p["history"]["end"]
    inside = orders[(orders.order_date >= start) & (orders.order_date < end)]
    per = inside.groupby("user_id").size().reindex(users.user_id, fill_value=0)
    assert p["history"]["units"] == len(users) and p["history"]["average"] == pytest.approx(
        per.mean()
    )
    assert p["history"]["spread"] == pytest.approx(per.std(ddof=1))
    assert end == "2026-05-01"  # the day after the last order


def test_share_answerable_or_too_small(folder):
    assert make_plan(folder[0], req(effect=0.5))["answerable"] == "yes"
    small = make_plan(folder[0], req(effect=0.01))
    assert small["answerable"] == "too small" and "probably be missed" in small["why"]


def test_smallest_holdout_is_the_smallest_that_works():
    sd, n, target = 1.0, 10_000, 0.08
    q = smallest_holdout(sd, n, target)
    assert _mde(sd, (1 - q) * n, q * n) <= target < _mde(sd, (1 - q + 0.01) * n, (q - 0.01) * n)
    assert _mde(1.0, 5000, 5000) == pytest.approx(POWER_MULT * np.sqrt(2 / 5000))
    assert smallest_holdout(sd, 100, 0.01) is None


def test_everyone_rule_and_group(folder):
    f = folder[0]
    assert make_plan(f, req(rollout="everyone"))["answerable"] == "no"
    rule = make_plan(f, req(rollout="rule", rule_columns=("score",)))
    assert rule["answerable"] == "no" and "score" in rule["why"]
    strict = make_plan(f, req(rollout="rule", rule_columns=("plan",)))
    assert "overlap check would fail" in strict["why"]
    g = make_plan(f, req(rollout="group_on_date", group_column="country", group_values=("DE",)))
    de = (folder[1].country == "DE").sum()
    assert g["answerable"] == "experimental" and f"{de:,} users are in the group" in g["why"]
    assert (
        "users in DE at random" in g["holdout"] and f"of {de:,})" in g["holdout"]
    )  # the holdout comes from the group
    assert "if fewer meet the rule" in strict["holdout"]
    for p in (rule, g):
        assert "flag_exposures" in p["to_log"][0] and p["holdout"].startswith("Hold out")


def test_plain_refusals(folder):
    f = folder[0]
    with pytest.raises(PlanError, match="positive share"):
        make_plan(f, req(effect=0))
    with pytest.raises(PlanError, match="Weeks must be"):
        make_plan(f, req(weeks=3))
    with pytest.raises(PlanError, match="no table"):
        make_plan(
            f,
            req(
                metric=Metric(
                    table="orders; drop table users", kind="count", date_column="order_date"
                )
            ),
        )
    with pytest.raises(PlanError, match="isn't numeric|has no column"):
        make_plan(
            f,
            req(
                metric=Metric(
                    table="orders", kind="sum", date_column="order_date", value_column="nope"
                )
            ),
        )
    with sqlite3.connect(f / "company.db") as con:
        assert con.execute("select count(*) from users").fetchone()[0] == 4000  # nothing was run


def test_compile_metric_checks_names(folder):
    with sqlite3.connect(folder[0] / "company.db") as con:
        m = Measure(name="v", table="orders", unit_column="user_id", date_column='order_date"--', kind="count",
                    window=Window(start="2026-01-01", end="2026-02-01"))  # fmt: skip
        c = compile_metric("users", "user_id", m, schema_of(con))
        assert not c.ok and "plain name" in c.problems[0].message
        ok = compile_metric(
            "users", "user_id", m.model_copy(update={"date_column": "order_date"}), schema_of(con)
        )
        assert (
            ok.ok and ":p0" in ok.sql and "2026-01-01" not in ok.sql
        )  # values are bound, never pasted
        assert len(con.execute(ok.sql, ok.params).fetchall()) == 4000  # one row per user
