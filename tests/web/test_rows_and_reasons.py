"""Reasons that act together, and rows that got the launch together (ADR-063)."""

import json

import numpy as np
import pandas as pd
import pytest

from ceteris.methods import _common
from ceteris.methods._common import flexible_design
from ceteris.methods.adjustment import LEAVES, _rule
from ceteris.web import check
from ceteris.web.limits import CheckError


def _ask(df, **answers):
    a = {"change": "got", "result": "y", "how": "randomized", "known_before": True} | answers
    return check.answer(json.dumps(a).encode(), df.to_csv(index=False).encode())


def _pro_in_one_country(seed, n=1500, effect=0.0):
    r = np.random.default_rng(seed)
    country = r.choice(["IN", "US", "UK"], n)
    plan = r.choice(["free", "pro"], n, p=[0.6, 0.4])
    hit = (country == "IN") & (plan == "pro")
    got = (r.random(n) < np.where(hit, 0.7, 0.2)).astype(int)
    y = (10 + 1.5 * hit + effect * got + r.normal(0, 1, n)).round(3)
    return pd.DataFrame({"country": country, "plan": plan, "got": got, "y": y})


def test_a_launch_for_two_things_together_is_compared_fairly():
    found = 0
    for s in range(6):
        o = _ask(_pro_in_one_country(s), how="targeted", decided_by=["country", "plan"])
        found += o["kind"] == "answer"
    assert found <= 1  # without the pairs, 6 of 6
    o = _ask(_pro_in_one_country(9, effect=1), how="targeted", decided_by=["country", "plan"])
    assert o["kind"] == "answer" and abs(float(o["effect"]) - 1) < 0.25


def test_pairs_come_only_from_the_reasons_and_stay_few():
    r = np.random.default_rng(0)
    df = pd.DataFrame({c: r.choice(list("abcdefgh"), 20_000) for c in "pqrs"})
    df["n"], df["m"] = r.normal(size=(2, 20_000))
    cols = list(df.columns)
    assert flexible_design(df, cols).pairs.shape[1] == 0
    assert flexible_design(df, cols, ["p"]).pairs.shape[1] == 0
    two = flexible_design(df, cols, ["n", "m"]).pairs
    assert "n times m" in two and two.shape[1] == 1 + _common.BINS**2
    assert flexible_design(df, cols, cols).pairs.shape[1] == _common.MOST_PAIRS
    assert flexible_design(df[:400], cols, cols).pairs.shape[1] <= 400 // _common.ROWS_PER_PAIR


def test_the_design_does_not_depend_on_who_got_it_or_on_the_result():
    df = _pro_in_one_country(1)
    a = flexible_design(df, ["country", "plan"], ["country", "plan"]).matrix()
    b = flexible_design(df.assign(got=1, y=0), ["country", "plan"], ["country", "plan"]).matrix()
    assert np.array_equal(a, b)


def test_store_numbers_are_places_and_no_past_spend_is_its_own_trait():
    r = np.random.default_rng(0)
    df = pd.DataFrame({"store": r.integers(1, 16, 2000), "spend": r.lognormal(3, 1, 2000)})
    df.loc[:700, "spend"] = 0
    main = flexible_design(df, ["store", "spend"]).main
    assert sum(c.startswith("store_") for c in main) == 14 and "spend is 0" in main


def _orders(column, seed=0, people=400):
    r = np.random.default_rng(seed)
    who = np.repeat(np.arange(people), 3)
    label = [9_100_000_000 + 7919 * i % 99_991 for i in who]
    label = label if column == "Phone" else [f"Asha {i}" for i in who]
    return pd.DataFrame(
        {
            "order_id": range(len(who)),
            column: label,
            "got": (r.random(people) < 0.5)[who].astype(int),
            "y": r.normal(50, 9, len(who)).round(2),
        }
    )


@pytest.mark.parametrize("column", ["Billing Name", "Phone", "buyer", "Email (Billing)"])
def test_one_customer_in_several_rows_is_seen_whatever_the_column_is_called(column):
    with pytest.raises(CheckError, match="one row per customer") as e:
        _ask(_orders(column))
    assert e.value.code == "repeated_customers"


@pytest.mark.parametrize("strays", [0, 1, 20])
def test_whole_stores_are_seen_even_with_a_few_exceptions(strays):
    r = np.random.default_rng(0)
    store = r.integers(0, 10, 2000)
    got = store % 2
    got[:strays] = 1 - got[:strays]
    df = pd.DataFrame({"store": [f"S{s}" for s in store], "got": got, "y": r.normal(9, 1, 2000)})
    with pytest.raises(CheckError, match="one row for each store") as e:
        _ask(df)
    assert e.value.code == "whole_groups"


def test_ordinary_repeating_columns_and_simple_cut_offs_are_not_refused():
    r = np.random.default_rng(0)
    n = 1500
    df = pd.DataFrame(
        {
            "first_name": [f"n{i}" for i in r.integers(0, 400, n)],
            "postcode": r.integers(10_000, 10_500, n),
            "joined": [f"2026-0{m}-{d:02d}" for m, d in r.integers([1, 1], [7, 29], (n, 2))],
            "age": r.integers(18, 70, n),
            "y": r.normal(9, 1, n).round(2),
        }
    )
    for got in (r.random(n) < 0.5, r.random(n) < 0.05, df.joined > "2026-03-15", df.age > 40):
        assert _ask(df.assign(got=got.astype(int)))["kind"] in ("answer", "unclear")


@pytest.mark.parametrize(
    "said,code", [("repeats", "repeated_customers"), ("together", "whole_groups")]
)
def test_rows_the_visitor_says_are_not_single_customers_are_refused(said, code):
    df = _pro_in_one_country(0)
    with pytest.raises(CheckError) as e:
        _ask(df, each=said)
    assert e.value.code == code


def test_a_trait_that_cannot_be_used_is_named():
    df = _pro_in_one_country(0).assign(uid=[f"u{i}" for i in range(1500)])
    with pytest.raises(CheckError, match="'uid' can't be used"):
        _ask(df, how="targeted", decided_by=["plan"], traits=["uid"])


def test_leaving_blanks_out_is_said_in_the_headline():
    df = _pro_in_one_country(0)
    df.loc[::10, "y"] = np.nan
    o = _ask(df, blank_result="leave_out")
    assert "only about customers who have a 'y'" in o["headline"]


def _under_27_on_android(seed, n=4000, effect=0.0):
    r = np.random.default_rng(seed)
    age, phone = r.integers(18, 75, n), r.choice(["android", "ios"], n)
    hit = (age < 27) & (phone == "android")  # a cut that no fixed band lines up with
    got = (r.random(n) < np.where(hit, 0.7, 0.2)).astype(int)
    y = (10 + 1.5 * hit + effect * got + r.normal(0, 1, n)).round(3)
    return pd.DataFrame({"age": age, "phone": phone, "got": got, "y": y})


def test_a_rule_with_a_cut_off_is_learned_and_compared_fairly():
    said = [
        _ask(_under_27_on_android(s), how="targeted", decided_by=["age", "phone"])["kind"]
        for s in range(6)
    ]
    assert said.count("answer") <= 1 and said.count("refused") <= 1
    df = _under_27_on_android(9, effect=1)
    o = _ask(df, how="targeted", decided_by=["age", "phone"])
    assert o["kind"] == "answer" and abs(float(o["effect"]) - 1) < 0.2


def test_the_rule_is_learned_from_the_training_customers_only():
    df = _under_27_on_android(0)
    raw = np.column_stack([df.age, df.phone == "ios"]).astype(float)
    got, train = df.got.to_numpy(dtype=float), np.arange(3000)
    other = got.copy()
    other[3000:] = 1 - other[3000:]
    assert np.array_equal(_rule(raw, got, train), _rule(raw, other, train))
    assert 1 <= _rule(raw, got, train).shape[1] < LEAVES
    luck = np.random.default_rng(1).permutation(got)
    assert _rule(raw, luck, train).shape[1] <= 1  # no rule, so none is made up
