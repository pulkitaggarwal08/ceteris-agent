# ruff: noqa: E501
"""Files as people really export them, and the wrong answers they used to give (ADR-060).

A first-time visitor tried 21 realistic exports on 24 December 2026. Two gave a confident wrong answer without a
word; others left the person stuck. Each has a test here."""

import json
from datetime import date

import numpy as np
import pandas as pd
import pytest

from ceteris.web import check, choices, dated
from ceteris.web.limits import CheckError
from ceteris.web.reading import read_table, refuse_repeated_people


def _read(text):
    return read_table(text.encode(), check.SHAPE)


def _ask(df, **answers):
    return check.answer(json.dumps(answers).encode(), df.to_csv(index=False).encode())


def _orders(people=300, per=10, seed=0):
    """No effect: people differ, and the banner was shown to half of them at random."""
    r = np.random.default_rng(seed)
    who = np.repeat(np.arange(people), per)
    level, saw = r.normal(50, 20, people), r.permutation(people) % 2
    return pd.DataFrame({"order_id": [f"o{i}" for i in range(len(who))], "user_id": who,
                         "banner": np.where(saw[who], "yes", "no"), "value": level[who] + r.normal(0, 5, len(who))})  # fmt: skip


# ----- one customer in many rows -----
@pytest.mark.parametrize("column", ["user_id", "customerId", "Email", "client"])
def test_a_unique_order_number_doesnt_hide_repeated_customers(column):
    df = _orders().rename(columns={"user_id": column})
    if column in ("Email", "client"):
        df[column] = "p" + df[column].astype(str)
    with pytest.raises(CheckError, match="more than once") as e:
        _ask(df, how="randomized", change="banner", got_it="yes", result="value")
    assert column in str(e.value)


def test_one_row_per_customer_passes_whatever_else_repeats():
    n = 400
    one_each = pd.DataFrame({"user_id": range(n), "account_id": [i // 4 for i in range(n)]})
    refuse_repeated_people(one_each)  # several people in one company
    refuse_repeated_people(
        pd.DataFrame({"order_id": range(n), "store_company": ["a", "b"] * (n // 2)})
    )


# ----- 1.030 is a thousand and thirty in half of Europe -----
@pytest.mark.parametrize("sep", [";", "\t", ","])
def test_dot_thousands_without_decimals_are_read_as_thousands_and_said(sep):
    t = _read(f"day{sep}orders\n1.2.2026{sep}947\n2.2.2026{sep}1.030\n3.2.2026{sep}1.120\n")
    assert t.df["orders"].tolist() == [947, 1030, 1120]
    assert "the dot marks thousands" in t.notes[0] and "1,030" in t.notes[0]


@pytest.mark.parametrize(
    "values, read",
    [
        (["1.5", "2.345"], [1.5, 2.345]),  # not all three decimals
        (["0.123", "0.456"], [0.123, 0.456]),  # rates
        (["12345", "1.030"], [12345, 1.03]),  # nobody writes thousands both ways
        (["12.500", "947"], [12500, 947]),
        (["-1.250", "300"], [-1250, 300]),
    ],
)
def test_ordinary_decimals_stay_decimals(values, read):
    t = _read("a,b\n" + "\n".join(f"x,{v}" for v in values) + "\n")
    assert t.df["b"].tolist() == pytest.approx(read)


def test_a_column_that_could_be_read_two_ways_says_which_way_it_was_read():
    t = _read("a,b\nx,1.234\ny,2.345\n")
    assert t.df["b"].tolist() == [1.234, 2.345] and "not as 1,234" in t.notes[0]


def test_decimal_commas_work_in_a_tab_file():
    assert _read("a\tb\nx\t234,56\ny\t1.234,50\n").df["b"].tolist() == [234.56, 1234.5]


# ----- shapes -----
def test_dates_across_the_top_are_turned():
    days = pd.date_range("2026-01-01", periods=30).strftime("%Y-%m-%d")
    wide = "Event," + ",".join(days) + "\nCheckout," + ",".join(str(200 + i) for i in range(30))
    t = _read(wide)
    assert list(t.df.columns) == ["date", "Checkout"] and len(t.df) == 30
    assert t.df["Checkout"].iloc[-1] == 229 and "turned" in t.notes[0]


def test_a_file_without_column_names_is_not_read_with_its_first_row_as_names():
    with pytest.raises(CheckError, match="names on top"):
        _read("2026-01-01,5\n2026-01-02,6\n")


def test_week_numbers_are_dates():
    d = dated.parse_dates(pd.Series(["2025-W23", "2025-W24", "2026-W01"]))
    assert [str(x.date()) for x in d] == ["2025-06-02", "2025-06-09", "2025-12-29"]
    assert dated.parse_dates(pd.Series(["2025-W23", "2025-W60"])) is None


# ----- weekly numbers and the week of the launch -----
def _weekly(effect_from="2026-03-04", effect=1.0, name="week"):
    d = pd.date_range("2025-06-02", periods=52, freq="7D")
    days = pd.date_range(d[0], periods=364)
    y = np.where(days >= effect_from, 100 * (1 + effect), 100.0) + np.arange(364) % 3
    totals = y.reshape(52, 7).sum(1)
    label = d + pd.Timedelta(days=6) if name == "week ending" else d
    return pd.DataFrame({name: label.strftime("%Y-%m-%d"), "orders": totals})


@pytest.mark.parametrize("name", ["week", "week ending"])
def test_the_week_of_a_midweek_launch_is_on_neither_side(name):
    o = dated.run(_weekly(name=name), name, "orders", date(2026, 3, 4))
    assert o["value"] == pytest.approx(100, abs=1.5) and "left out" in o["notes"][0]
    assert o["chart"]["launched"] == "2026-03-04"
    c = o["chart"]
    assert len(c["values"]) == 26 + c["window"]  # what the page draws, and no more
    i = c["launch"]
    gap = (date.fromisoformat(c["dates"][i]) - date.fromisoformat(c["dates"][i - 1])).days
    assert gap == 14  # the week of the launch is in neither


def test_a_launch_on_the_first_day_of_a_week_keeps_every_week():
    o = dated.run(_weekly("2026-03-02"), "week", "orders", date(2026, 3, 2))
    assert o["notes"] == [] and o["value"] == pytest.approx(100, abs=1.5)


# ----- averages and rates -----
def test_averages_are_averaged_and_rates_show_both_levels():
    d = pd.date_range("2026-02-02", "2026-09-13").strftime("%Y-%m-%d")
    r = np.random.default_rng(0)
    rows = [{"day": x, "country": c, "Conversion rate": f"{(3.6 if x >= '2026-08-10' else 3.2) + r.normal(0, .05):.2f}%"} for x in d for c in ("IN", "BR")]  # fmt: skip
    df = pd.DataFrame(rows)
    o = _ask(
        df,
        how="everybody",
        when="day",
        number="Conversion rate",
        launched="2026-08-10",
        finished=True,
    )
    assert "from 3.20% to 3.60%" in o["headline"], o["headline"]
    assert " a day" not in o["range"] and any("averaged" in n for n in o["notes"])
    info = check.open_file(df.to_csv(index=False).encode())["dates"][0]
    assert info["by"] == "country" and info["step"] == "day"


# ----- who got it, in anything but yes and no -----
def _people(n=4000, seed=1):
    r = np.random.default_rng(seed)
    plan = r.choice(["pro", "free"], n)
    got = r.random(n) < np.where(plan == "pro", 0.6, 0.3)
    kept = r.random(n) < 0.3 + 0.2 * (plan == "pro") + 0.1 * got
    return pd.DataFrame({"plan": plan, "got": got, "status": np.where(kept, "Active", "Cancelled")})


@pytest.mark.parametrize(
    "write, got, didnt",
    [
        (lambda g: np.where(g, "Yes", ""), "Yes", choices.BLANK),
        (
            lambda g: np.where(
                g, np.resize([f"2026-07-{d:02d}" for d in range(1, 29)], len(g)), ""
            ),
            choices.ANY,
            choices.BLANK,
        ),
        (lambda g: np.where(g, 1, None), "1", choices.BLANK),  # read as 1.0 next to blanks
    ],
)
def test_a_word_a_date_or_a_blank_can_say_who_got_it(write, got, didnt):
    df = _people()
    want = _ask(df, how="targeted", change="got", got_it="True", result="status", result_yes="Active", decided_by=["plan"], known_before=True)  # fmt: skip
    df["got"] = write(df["got"])
    split = next(c for c in check.open_file(df.to_csv(index=False).encode())["columns"] if c["name"] == "got")["split"]  # fmt: skip
    assert (split["got"], split["didnt"]) == (got, didnt)  # already filled in for the visitor
    out = _ask(df, how="targeted", change="got", got_it=got, didnt=didnt, result="status", result_yes="Active", decided_by=["plan"], known_before=True)  # fmt: skip
    assert out["effect"] == want["effect"]
    assert "was read as got it" in out["notes"][-1]


def test_one_variant_is_compared_with_control_and_the_rest_left_out():
    r = np.random.default_rng(2)
    df = pd.DataFrame({"group": r.choice(["control", "A", "B"], 6000)})
    df["spend"] = 50 + 10 * (df["group"] == "B") + r.normal(0, 8, 6000)
    split = check.open_file(df.to_csv(index=False).encode())["columns"][0]["split"]
    assert (
        split["didnt"] == "control" and split["got"] == ""
    )  # two variants: the visitor says which
    out = _ask(df, how="randomized", change="group", got_it="B", didnt="control", result="spend")
    assert out["effect"].startswith(("+9", "+10")) and "left out" in out["notes"][0]
    out = _ask(df, how="randomized", change="group", got_it="B", didnt=choices.REST, result="spend")
    assert "everyone else" in out["notes"][0]


@pytest.mark.parametrize("got, didnt", [("B", "B"), (choices.BLANK, "A"), ("A", choices.ANY), ("nope", "A")])  # fmt: skip
def test_impossible_choices_are_refused_in_plain_words(got, didnt):
    df = pd.DataFrame({"group": ["A", "B", "C"] * 30, "y": range(90)})
    with pytest.raises(CheckError, match="values"):
        choices.who_got_it(df, "group", got, didnt)


def test_a_result_in_words_asks_which_word_counts():
    cols = {c["name"]: c for c in check.open_file(_people().to_csv(index=False).encode())["columns"]}  # fmt: skip
    assert cols["status"]["result_values"] == ["Active", "Cancelled"]
    assert "result_values" not in cols["got"]  # true/false needs no question
    a = _ask(_people(), how="randomized", change="got", got_it="True", result="status", result_yes="Active")  # fmt: skip
    b = _ask(_people(), how="randomized", change="got", got_it="True", result="status", result_yes="Cancelled")  # fmt: skip
    assert "raised status (Active)" in a["headline"] and "lowered status (Cancelled)" in b["headline"]  # fmt: skip


# ----- said on the page, not only in the report -----
def test_a_random_split_with_nothing_to_check_it_says_so():
    out = _ask(_people(), how="randomized", change="got", got_it="True", result="status", result_yes="Active")  # fmt: skip
    assert "wasn't really random" in out["doubts"]
    assert out["rests_on"].startswith("This is right only if chance")
    assert all(c["plain"] for c in out["checks"])


def test_failed_payments_are_mentioned():
    csv = "day,amount,Status\n" + "\n".join(f"2026-01-{i:02d},10,{s}" for i, s in enumerate(["Paid", "Failed", "Refunded"] * 5, 1))  # fmt: skip
    notes = check.open_file(csv.encode())["notes"]
    assert any("Failed and Refunded" in n for n in notes)


def test_the_report_says_what_the_page_says_and_escapes_the_file():
    df = _people().rename(columns={"plan": "<script>alert(1)</script>"})
    out = _ask(df, how="targeted", change="got", got_it="True", result="status", result_yes="Active", decided_by=["<script>alert(1)</script>"], known_before=True)  # fmt: skip
    r = out["report"]
    assert "<script" not in r and "&lt;script&gt;" in r and r.startswith("<!doctype html>")
    assert out["headline"] in r and "GitHub" not in r and "For a statistician" in r
    assert "robustness value" in r  # the raw figures are still there, at the end
