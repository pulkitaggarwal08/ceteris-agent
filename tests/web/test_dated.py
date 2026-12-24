# ruff: noqa: E501
"""A launch everybody got (ADR-058): moved more than usual or not, never why."""

from datetime import date

import numpy as np
import pandas as pd
import pytest

from ceteris.methods.before_after import before_after
from ceteris.web import check, dated
from ceteris.web.limits import CheckError

LAUNCH = date(2026, 8, 10)


def _daily(effect=0.2, seed=0, noise=0.05, start="2026-02-02", end="2026-09-13"):
    r = np.random.default_rng(seed)
    d = pd.date_range(start, end)
    week = np.array([1.05, 1.1, 1.05, 1, 1, 0.8, 0.8])[d.day_of_week]
    y = 300 * week * np.exp(r.normal(0, noise, len(d))) * np.where(d >= "2026-08-10", 1 + effect, 1)
    return pd.DataFrame({"day": d.strftime("%Y-%m-%d"), "orders": y.round()})


def _run(df, number="orders", when="day", launched=LAUNCH, **kw):
    return dated.run(df, when, number, launched, **kw)


def test_a_real_rise_is_seen_and_never_called_the_launchs_doing():
    o = _run(_daily())
    assert (
        o["kind"] == "answer"
        and "went up by about" in o["headline"]
        and "more than usual" in o["headline"]
    )
    assert o["low"] < 20 < o["high"]
    text = " ".join([o["headline"], o["range"], *[c["plain"] for c in o["checks"]]]).lower()
    assert (
        "the launch raised" not in text
        and "because of the launch" not in text
        and "caused" not in text
    )
    assert "not why" in o["doubts"]
    assert o["chart"]["dates"][o["chart"]["launch"]] == "2026-08-10"


def test_ordinary_movement_is_not_called_a_change():
    kinds = [_run(_daily(effect=0, seed=s))["kind"] for s in range(40)]
    assert kinds.count("answer") <= 3
    o = _run(_daily(effect=0, seed=1))
    assert (
        "didn't move more than usual" in o["headline"]
        and "isn't the same as no effect" in o["doubts"]
    )


def test_a_number_the_launch_couldnt_touch_takes_out_a_shared_rise():
    df, other = _daily(effect=0, seed=2), _daily(effect=0, seed=3)
    sale = np.where(pd.to_datetime(df.day) >= "2026-08-08", 1.4, 1)
    df = df.assign(orders=df.orders * sale, elsewhere=other.orders * sale)
    assert _run(df)["kind"] == "answer"  # fooled by the sale
    o = _run(df, compare="elsewhere", happened="summer sale")
    assert o["kind"] == "unclear" and "exactly the same" not in o["doubts"]
    assert "touched only orders" in o["doubts"]


@pytest.mark.parametrize("form", ["%Y-%m-%d", "%d/%m/%Y", "%m/%d/%y", "%b %d, %Y", "%Y-%m-%dT23:30:00-08:00", "%d-%m-%Y %H:%M"])  # fmt: skip
def test_dates_are_read_the_way_people_write_them(form):
    df = _daily()
    want = _run(df)
    df["day"] = pd.to_datetime(df.day).dt.strftime(form)
    got = _run(df)
    assert got["effect"] == want["effect"] and got["chart"]["dates"] == want["chart"]["dates"]


def test_dates_that_could_be_read_two_ways_are_asked_about():
    df = pd.DataFrame({"day": ["01/02/2026", "02/01/2026"], "orders": [1, 2]})
    with pytest.raises(CheckError, match="day from the month"):
        _run(df)


def test_a_list_of_orders_is_counted_and_added_up_and_empty_days_are_zero():
    df = _daily(noise=0.02)
    n = (df.orders // 30).astype(int)
    rows = df.loc[df.index.repeat(n), ["day"]].assign(amount=30.0)
    by_count, by_sum = _run(rows, dated.COUNT_ROWS), _run(rows, "amount")
    assert by_count["effect"] == by_sum["effect"] and "number of rows" in by_count["headline"]
    gone = rows[rows.day != "2026-08-20"]
    chart = _run(gone, dated.COUNT_ROWS)["chart"]
    assert chart["values"][chart["dates"].index("2026-08-20")] == 0


def test_weekly_numbers_work_and_monthly_ones_are_refused():
    df = _daily().assign(day=lambda x: pd.to_datetime(x.day))
    weekly = (
        df.groupby(pd.Grouper(key="day", freq="W-MON", label="left", closed="left"))
        .orders.sum()
        .iloc[1:]
        .reset_index()
    )
    weekly["day"] = weekly.day.dt.strftime("%Y-%m-%d")
    assert _run(weekly)["low"] < 20 < _run(weekly)["high"]
    monthly = (
        df.groupby(pd.Grouper(key="day", freq="MS")).orders.sum().reset_index().astype({"day": str})
    )
    with pytest.raises(CheckError, match="every day or every week"):
        _run(monthly)


def test_too_early_too_short_and_impossible_files_say_what_to_do():
    df = _daily()
    assert "too soon" in _run(df[df.day < "2026-08-18"])["why"]
    assert "enough history" in _run(df[df.day > "2026-06-25"])["why"]
    refused = _run(df[df.day < "2026-08-18"])
    assert refused["kind"] == "refused" and "effect" not in refused and refused["settle"]
    with pytest.raises(CheckError, match="inside the file"):
        _run(df, launched=date(2027, 1, 1))
    with pytest.raises(CheckError, match="negative"):
        _run(df.assign(orders=df.orders - 300))
    with pytest.raises(CheckError, match="different columns"):
        _run(df, compare="orders")
    assert _run(df.assign(orders=0.0))["kind"] == "refused"


def test_numbers_that_skip_weekends_work():
    df = _daily()
    work = df[pd.to_datetime(df.day).dt.day_of_week < 5]
    o = _run(work)
    assert o["kind"] == "answer" and o["low"] < 20 < o["high"]


def test_what_else_happened_is_repeated_back():
    o = _run(_daily(), happened="summer sale")
    assert "summer sale" in o["doubts"] and "summer sale" in dated.report(o, LAUNCH)


def test_the_request_needs_the_three_answers():
    csv = _daily().to_csv(index=False).encode()
    with pytest.raises(CheckError, match="launch date"):
        check.answer(b'{"how":"everybody","when":"day","number":"orders"}', csv)
    out = check.answer(
        b'{"how":"everybody","when":"day","number":"orders","launched":"2026-08-10"}', csv
    )
    assert out["kind"] == "answer" and "Launch date: 2026-08-10" in out["report"]


def test_the_range_uses_earlier_dates_only():
    """Changing anything after the window, or the launch's own weeks, must not change the usual spread."""
    r = np.random.default_rng(5)
    x = 100 * np.exp(r.normal(0, 0.05, 210))
    a, b = before_after(x, 168, 7), before_after(np.concatenate([x[:168], x[168:] * 3]), 168, 7)
    assert a.pretend == b.pretend and np.isclose(
        np.log1p(a.high) - np.log1p(a.low), np.log1p(b.high) - np.log1p(b.low)
    )
