# ruff: noqa: E501
"""Launch roadmap P1.1 (ADR-032): TableRequest compiles to one SELECT, one row per unit, by construction."""

import dataclasses
import sqlite3

import pandas as pd
import pytest

from ceteris.agent.table import (
    Exposure,
    Filter,
    Measure,
    TableRequest,
    Window,
    compile_table,
    schema_of,
)
from ceteris.demo_company.generate import DEV, build

SMALL = dataclasses.replace(DEV, n_users=3000)


@pytest.fixture(scope="module")
def co(tmp_path_factory):
    folder = tmp_path_factory.mktemp("co")
    built = build(SMALL, folder)
    con = sqlite3.connect(folder / "company.db")
    yield con, schema_of(con), built.truths
    con.close()


def W(a, b):
    return Window(start=a, end=b)


def orders(name, a, b, kind="count"):
    return Measure(
        name=name,
        table="orders",
        unit_column="user_id",
        date_column="order_date",
        kind=kind,
        window=W(a, b),
    )


AB = TableRequest(
    unit_table="users", unit_column="user_id", existed_before="2026-05-04", created_column="signup_date",
    exposure=Exposure(source="exposure_table", table="flag_exposures", unit_column="user_id", feature_column="feature_key",
                      feature="checkout_redesign", value_column="variation", treated_values=("treatment",), control_values=("control",)),
    outcome=orders("ordered", "2026-05-04", "2026-06-01", kind="any"),
    traits=("plan", "country"), launch_date="2026-05-04",
)  # fmt: skip
TARGETED = TableRequest(
    unit_table="users", unit_column="user_id", existed_before="2026-02-09", created_column="signup_date",
    exposure=Exposure(source="exposure_table", table="flag_exposures", unit_column="user_id", feature_column="feature_key",
                      feature="smart_search", date_column="first_seen", before="2026-05-04"),
    outcome=orders("after", "2026-04-06", "2026-05-04"),
    baseline=orders("before", "2026-03-09", "2026-04-06"),
    pre_baseline=orders("before2", "2026-02-09", "2026-03-09"),
    traits=("plan", "acquisition_channel"), group_column="country",
    other_launches=(Exposure(source="exposure_table", table="flag_exposures", unit_column="user_id",
                             feature_column="feature_key", feature="free_shipping_in", name="promo"),),
    launch_date="2026-04-06",
)  # fmt: skip
SEND = TableRequest(
    unit_table="users", unit_column="user_id",
    exposure=Exposure(source="event_table", table="email_events", unit_column="user_id",
                      rule=(Filter(column="campaign", op="=", value="winback_may"), Filter(column="event", op="=", value="sent"))),
    outcome=orders("orders_2w", "2026-05-18", "2026-06-01"), traits=("plan",), launch_date="2026-05-18",
)  # fmt: skip


def run(con, c):
    assert c.ok, [p.message for p in c.problems]
    return pd.read_sql_query(c.sql, con, params=c.params)


@pytest.mark.parametrize("req", [AB, TARGETED, SEND], ids=["random", "targeted", "send"])
def test_each_scenario_compiles_to_one_row_per_unit(co, req):
    con, schema, _ = co
    df = run(con, compile_table(req, schema))
    assert df["user_id"].is_unique and len(df) > 1000
    assert set(df["treated"]) == {0, 1}


def test_the_random_test_keeps_only_logged_arms_and_tracks_the_truth(co):
    con, schema, truths = co
    df = run(con, compile_table(AB, schema))
    diff = df[df.treated == 1].ordered.mean() - df[df.treated == 0].ordered.mean()
    se = (df.ordered.var() * (1 / (df.treated == 1).sum() + 1 / (df.treated == 0).sum())) ** 0.5
    assert abs(diff - truths["scenarios"]["random_ab"]["truth"]) < 4 * se


def test_units_that_got_it_later_are_left_out_not_used_as_comparison(co):
    con, schema, _ = co

    def with_before(d):
        return TARGETED.model_copy(
            update={"exposure": TARGETED.exposure.model_copy(update={"before": d})}
        )

    kept = run(
        con, compile_table(with_before("2026-04-07"), schema)
    )  # smart search first seen 2026-04-06
    cut = run(con, compile_table(with_before("2026-04-06"), schema))
    assert kept.treated.sum() > 100
    assert cut.treated.sum() == 0  # exposed on/after 'before': not treated...
    assert len(cut) == len(kept) - kept.treated.sum()  # ...and not kept as comparison either


@pytest.mark.parametrize(
    ("update", "field", "words"),
    [
        ({"unit_table": "nope"}, "unit_table", "no table 'nope'"),
        ({"traits": ("plan", "favourite_colour")}, "traits", "no column 'favourite_colour'"),
        ({"unit_table": "orders", "unit_column": "user_id"}, "unit_column", "isn't unique"),
        ({"outcome": orders("after", "2026-04-01", "2026-05-04")}, "outcome", "before the launch"),
        (
            {"trait_measures": (orders("recent", "2026-03-01", "2026-04-20"),)},
            "trait_measures",
            "after the launch",
        ),
        ({"baseline": orders("before", "2026-03-16", "2026-04-06")}, "baseline", "same length"),
        (
            {"outcome": orders("spend", "2026-04-06", "2026-05-04", kind="sum")},
            "outcome",
            "needs value_column",
        ),
        (
            {
                "outcome": orders("spend", "2026-04-06", "2026-05-04", kind="sum").model_copy(
                    update={"value_column": "order_date"}
                )
            },
            "outcome",
            "isn't numeric",
        ),
    ],
)
def test_each_fatal_problem_is_raised_in_plain_words(co, update, field, words):
    _, schema, _ = co
    c = compile_table(TARGETED.model_copy(update=update), schema)
    assert not c.ok
    assert any(p.field == field and words in p.message for p in c.problems), [
        (p.field, p.message) for p in c.problems
    ]


def test_who_got_it_cannot_come_from_the_outcome_table(co):
    """Held-out eval 2 (ADR-029): 'got it' built from order rows. Here it can't be expressed."""
    _, schema, _ = co
    bad = SEND.model_copy(update={"exposure": Exposure(source="event_table", table="orders", unit_column="user_id",
                                                       rule=(Filter(column="order_date", op="=", value="2026-05-18"),))})  # fmt: skip
    c = compile_table(bad, schema)
    assert not c.ok and any("table the outcome is measured in" in p.message for p in c.problems)


@pytest.mark.parametrize("name", ['plan"; drop table users; --', "plan;", "pl'an", "1plan", ""])
def test_a_name_with_quotes_or_semicolons_is_rejected_not_escaped(co, name):
    _, schema, _ = co
    c = compile_table(AB.model_copy(update={"traits": (name,)}), schema)
    assert not c.ok and any("isn't a plain name" in p.message for p in c.problems)
    assert name not in c.sql or not name


def test_literals_reach_sqlite_only_as_bound_parameters(co):
    con, schema, _ = co
    nasty = "winback_may'; drop table users; --"
    req = SEND.model_copy(
        update={
            "exposure": SEND.exposure.model_copy(
                update={"rule": (Filter(column="campaign", op="=", value=nasty),)}
            )
        }
    )
    c = compile_table(req, schema)
    assert c.ok and nasty not in c.sql and "drop" not in c.sql.lower()
    assert nasty in c.params.values()
    seen = []
    con.set_trace_callback(seen.append)
    try:
        df = pd.read_sql_query(c.sql, con, params=c.params)
    finally:
        con.set_trace_callback(None)
    assert df["treated"].sum() == 0  # the literal matched nothing; nothing was executed from it
    assert any(
        ":p" not in s and "drop table users" in s for s in seen
    )  # SQLite bound it as a value
    assert con.execute("select count(*) from users").fetchone()[0] == SMALL.n_users


def test_a_unit_column_with_any_name_is_checked_against_the_data(tmp_path):
    con = sqlite3.connect(tmp_path / "w.db")
    con.execute("create table accounts (account_no text, tier text, opened text)")
    con.executemany(
        "insert into accounts values (?, ?, ?)", [(f"A{i}", "x", "2026-01-01") for i in range(60)]
    )
    con.execute("create table purchases (account_no text, bought_on text)")
    con.execute("create table rollout (account_no text, flag text, seen text)")
    con.executemany(
        "insert into rollout values (?, 'new_nav', '2026-03-01')", [(f"A{i}",) for i in range(30)]
    )
    con.commit()
    req = TableRequest(
        unit_table="accounts", unit_column="account_no", launch_date="2026-03-01",
        exposure=Exposure(source="exposure_table", table="rollout", unit_column="account_no", feature_column="flag", feature="new_nav"),
        outcome=Measure(name="buys", table="purchases", unit_column="account_no", date_column="bought_on", kind="count", window=W("2026-03-01", "2026-03-29")),
    )  # fmt: skip
    c = compile_table(req, schema_of(con))
    df = pd.read_sql_query(c.sql, con, params=c.params)
    assert c.ok and len(df) == 60 and df.treated.sum() == 30
    con.execute("insert into accounts values ('A1', 'y', '2026-01-02')")
    con.commit()
    again = compile_table(req, schema_of(con))
    assert any("isn't unique" in p.message for p in again.problems)


def test_an_earlier_window_without_a_before_window_is_refused(co):
    _, schema, _ = co
    c = compile_table(
        AB.model_copy(update={"pre_baseline": orders("b2", "2026-04-06", "2026-05-04")}), schema
    )
    assert not c.ok and any("needs a before-launch window" in p.message for p in c.problems)
