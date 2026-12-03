# ruff: noqa: E501
"""Property test for compile_table (launch roadmap P5.3): any valid table request, over a random database with
repeated events and repeated exposure rows, gives exactly one row per unit, with a 0/1 treatment column and no
missing measure. A seeded loop instead of a property-testing library, so no new dependency."""

import random
import sqlite3
from datetime import date, timedelta

import pytest

from ceteris.agent.table import (
    TREATED,
    Exposure,
    Filter,
    Measure,
    TableRequest,
    Window,
    compile_table,
    schema_of,
)

LAUNCH = date(2026, 3, 2)
N_REQUESTS = 300


@pytest.fixture(scope="module")
def con(tmp_path_factory):
    rng = random.Random(7)
    db = tmp_path_factory.mktemp("prop") / "company.db"
    c = sqlite3.connect(db)
    n = 400
    c.execute("create table users (user_id int, plan text, country text, signup text)")
    c.executemany("insert into users values (?,?,?,?)",
                  [(i, rng.choice(["free", "pro"]), rng.choice(["DE", "FR", "US"]), str(LAUNCH - timedelta(days=rng.randint(-20, 300)))) for i in range(n)])  # fmt: skip
    for t in ("orders", "visits"):
        c.execute(f"create table {t} (user_id int, day text, amount real, kind text)")
        rows = [(rng.randrange(n + 20), str(LAUNCH + timedelta(days=rng.randint(-120, 90))), rng.random() * 50, rng.choice(["a", "b"])) for _ in range(3000)]  # fmt: skip
        c.executemany(
            f"insert into {t} values (?,?,?,?)", rows
        )  # includes ids not in users, and repeats
    c.execute("create table exposures (user_id int, feature text, arm text, seen text)")
    rows = [(rng.randrange(n), rng.choice(["f1", "f2"]), rng.choice(["on", "off", "holdout"]), str(LAUNCH + timedelta(days=rng.randint(-10, 20)))) for _ in range(900)]  # fmt: skip
    c.executemany("insert into exposures values (?,?,?,?)", rows)  # a unit can appear many times
    c.commit()
    yield c
    c.close()


def _window(rng, after: bool, days: int) -> Window:
    if after:
        start = LAUNCH + timedelta(days=rng.randint(0, 10))
    else:
        start = LAUNCH - timedelta(days=days + rng.randint(0, 20))
    return Window(start=str(start), end=str(start + timedelta(days=days)))


def _measure(rng, name: str, table: str, after: bool, days: int) -> Measure:
    kind = rng.choice(["count", "any", "sum"])
    op = rng.choice(["=", "!=", "in"])
    where = (
        (Filter(column="kind", op=op, value=("a", "b") if op == "in" else "a"),)
        if rng.random() < 0.4
        else ()
    )
    return Measure(name=name, table=table, unit_column="user_id", date_column="day", kind=kind,
                   value_column="amount" if kind == "sum" else "", where=where, window=_window(rng, after, days))  # fmt: skip


def _exposure(rng, outcome_table: str) -> Exposure:
    src = rng.choice(["exposure_table", "attribute_rule", "event_table"])
    if src == "exposure_table":
        control = rng.choice([(), ("off",), ("off", "holdout")])
        return Exposure(source=src, table="exposures", unit_column="user_id", feature_column="feature", feature=rng.choice(["f1", "f2"]),
                        value_column="arm", treated_values=("on",), control_values=control,
                        date_column="seen", before=str(LAUNCH + timedelta(days=5)) if rng.random() < 0.3 else "")  # fmt: skip
    if src == "attribute_rule":
        return Exposure(
            source=src,
            table="users",
            unit_column="user_id",
            rule=(Filter(column="country", op="in", value=("DE", "FR")),),
        )
    other = "visits" if outcome_table == "orders" else "orders"
    return Exposure(source=src, table=other, unit_column="user_id", rule=(Filter(column="kind", op="=", value="a"),),
                    date_column="day", before=str(LAUNCH + timedelta(days=3)) if rng.random() < 0.5 else "")  # fmt: skip


def _request(rng) -> TableRequest:
    out_t = rng.choice(["orders", "visits"])
    days = rng.choice([7, 14, 28])
    dated = rng.random() < 0.5
    req = {
        "unit_table": "users",
        "unit_column": "user_id",
        "launch_date": str(LAUNCH),
        "exposure": _exposure(rng, out_t),
        "outcome": _measure(rng, "y", out_t, True, days),
        "traits": tuple(rng.sample(["plan", "country"], rng.randint(0, 2))),
        "trait_measures": (_measure(rng, "past_visits", "visits", False, 28),)
        if rng.random() < 0.4
        else (),
        "other_launches": (
            Exposure(
                source="exposure_table",
                table="exposures",
                unit_column="user_id",
                name="other_f",
                feature_column="feature",
                feature="f2",
                value_column="arm",
                treated_values=("on",),
            ),
        )
        if rng.random() < 0.3
        else (),  # fmt: skip
    }
    if dated:
        base = _measure(rng, "y_before", out_t, False, days)
        base = base.model_copy(
            update={"window": Window(start=str(LAUNCH - timedelta(days=days)), end=str(LAUNCH))}
        )
        req["baseline"] = base
        if rng.random() < 0.5:
            req["pre_baseline"] = base.model_copy(
                update={
                    "name": "y_earlier",
                    "window": Window(
                        start=str(LAUNCH - timedelta(days=2 * days)),
                        end=str(LAUNCH - timedelta(days=days)),
                    ),
                }
            )
        req["group_column"] = "country"
    if rng.random() < 0.3:
        req["existed_before"], req["created_column"] = str(LAUNCH), "signup"
    return TableRequest(**req)


def test_any_valid_request_gives_one_row_per_unit(con):
    rng = random.Random(2026)
    schema = schema_of(con)
    n_units = con.execute("select count(*) from users").fetchone()[0]
    for i in range(N_REQUESTS):
        req = _request(rng)
        c = compile_table(req, schema)
        assert c.ok, (i, [p.message for p in c.problems if p.fatal], req)
        rows = con.execute(c.sql, c.params).fetchall()
        ids = [r[0] for r in rows]
        assert len(ids) == len(set(ids)), (i, "a unit appears twice", req)
        assert len(ids) <= n_units and set(ids) <= set(range(n_units)), i
        cols = c.columns
        t = cols.index(TREATED)
        assert {r[t] for r in rows} <= {0, 1}, (i, "treatment isn't 0/1")
        for m in (req.outcome, req.baseline, req.pre_baseline, *req.trait_measures):
            if m is not None:
                k = cols.index(m.name)
                assert all(r[k] is not None for r in rows), (i, f"{m.name} has a missing value")
        if not (req.exposure.control_values or req.exposure.before or req.existed_before):
            assert len(ids) == n_units, (i, "rows were lost without a rule that drops them")
