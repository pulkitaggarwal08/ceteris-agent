# ruff: noqa: E501
"""Each file here once got a confident answer that was wrong, or no answer when one was possible (ADR-062)."""

import json

import numpy as np
import pandas as pd
import pytest

from ceteris.methods.randomized import difference_in_means
from ceteris.web import check
from ceteris.web.limits import CheckError


def _ask(df, **answers):
    a = {
        "change": "got",
        "result": "y",
        "decided_by": [],
        "traits": [],
        "known_before": True,
    } | answers
    return check.answer(json.dumps(a).encode(), df.to_csv(index=False).encode())


def test_a_small_group_with_no_sales_is_not_a_clear_fall():
    df = pd.DataFrame({"got": [1] * 50 + [0] * 1950, "y": [0] * 50 + [1] * 21 + [0] * 1929})
    o = _ask(df, how="randomized")
    assert o["kind"] != "answer", o["headline"]


def test_the_range_for_skewed_amounts_in_small_groups_is_honest():
    wrong = 0
    for s in range(60):
        r = np.random.default_rng(s)
        y = np.where(r.random(1000) < 0.05, r.lognormal(3, 1.2, 1000), 0)
        t = (np.arange(1000) < 50).astype(int)
        e = difference_in_means(pd.DataFrame({"t": r.permutation(t), "y": y}), "t", "y")
        wrong += not e.ci_low <= 0 <= e.ci_high
    assert wrong <= 8  # 5% expected; the old way gave about 20%


def _picked(shape, n=2500, seed=0, effect=0.0):
    r = np.random.default_rng(seed)
    x = r.normal(0, 1, n)
    f = {"line": x, "both_ends": x**2 - 1, "wave": np.sin(3 * x) * 1.5}[shape]
    got = (r.random(n) < 1 / (1 + np.exp(-f * (0.5 if shape == "both_ends" else 1)))).astype(int)
    return pd.DataFrame(
        {
            "usage": (50 + 10 * x).round(1),
            "got": got,
            "y": (20 + 2 * f + effect * got + r.normal(0, 1, n)).round(3),
        }
    )


def test_customers_picked_at_both_ends_are_compared_fairly():
    o = _ask(_picked("both_ends", effect=1), how="targeted", decided_by=["usage"])
    assert o["kind"] == "answer" and abs(float(o["effect"]) - 1) < 0.3, o


def test_a_wavy_reason_is_compared_fairly():  # refused under ADR-062, learned under ADR-063
    o = _ask(_picked("wave", n=6000, effect=1), how="targeted", decided_by=["usage"])
    assert o["kind"] == "answer" and abs(float(o["effect"]) - 1) < 0.2, o


def test_nearly_everybody_got_it_can_still_be_answered():
    r = np.random.default_rng(1)
    x = r.normal(0, 1, 4000)
    got = (r.random(4000) < 1 / (1 + np.exp(-(2.9 + 0.5 * x)))).astype(int)
    df = pd.DataFrame(
        {"usage": x.round(3), "got": got, "y": (10 + 2 * x + got + r.normal(0, 1, 4000)).round(3)}
    )
    o = _ask(df, how="targeted", decided_by=["usage"])
    assert got.mean() > 0.9 and o["kind"] == "answer" and abs(float(o["effect"]) - 1) < 0.5, o


def _blanks():
    """Everybody who bought nothing is blank. Among buyers the launch looks bad; in all it is good."""
    r = np.random.default_rng(2)
    got = np.repeat([1, 0], 1500)
    buys = r.random(3000) < np.where(got == 1, 0.5, 0.2)
    y = np.where(buys, r.normal(np.where(got == 1, 40, 50), 5).round(2), np.nan)
    return pd.DataFrame({"got": got, "y": y})


def test_a_blank_result_is_asked_about_and_never_dropped_silently():
    df = _blanks()
    with pytest.raises(CheckError, match="blank"):
        _ask(df, how="randomized")
    o = _ask(df, how="randomized", blank_result="zero")
    assert o["kind"] == "answer" and float(o["effect"]) > 5
    assert any("counted as 0" in n for n in o["notes"])
    with pytest.raises(CheckError, match="two different kinds"):
        _ask(df, how="randomized", blank_result="leave_out")


def test_rows_left_out_at_random_are_said_beside_the_answer():
    r = np.random.default_rng(3)
    df = pd.DataFrame({"got": r.integers(0, 2, 2000), "y": r.normal(5, 1, 2000)})
    df.loc[r.choice(2000, 100, replace=False), "y"] = np.nan
    o = _ask(df, how="randomized", blank_result="leave_out")
    assert "100 of 2,000 rows (5%)" in o["who"]


def test_a_result_that_is_only_yes_or_blank_can_count_blank_as_no():
    r = np.random.default_rng(4)
    got = r.integers(0, 2, 2000)
    df = pd.DataFrame({"got": got, "y": np.where(r.random(2000) < 0.2 + 0.2 * got, "yes", None)})
    o = _ask(df, how="randomized", blank_result="zero", result_yes="yes")
    assert o["kind"] == "answer" and abs(float(o["effect"].split()[0]) - 20) < 6, o


def test_a_result_that_is_the_launch_itself_is_refused():
    r = np.random.default_rng(5)
    got = r.integers(0, 2, 500)
    with pytest.raises(CheckError):
        _ask(pd.DataFrame({"got": got, "y": got}), how="randomized")


def test_whole_branches_need_the_group_question():
    r = np.random.default_rng(6)
    c = np.arange(3000) % 12
    df = pd.DataFrame(
        {
            "branch": [f"b{i}" for i in c],
            "got": (c < 6) * 1,
            "y": r.normal(20, 3, 3000) + r.normal(0, 2, 12)[c],
        }
    )
    for how in ("randomized", "targeted"):
        with pytest.raises(CheckError, match="branch"):
            _ask(df, how=how, decided_by=["branch"] if how == "targeted" else [], traits=["branch"])


@pytest.mark.parametrize("groups, said", [(6, "5"), (20, None)])
def test_a_dated_launch_needs_enough_groups_without_it(groups, said):
    r = np.random.default_rng(7)
    c = np.arange(4000) % groups
    b = r.normal(30, 5, 4000)
    df = pd.DataFrame(
        {
            "city": [f"c{i}" for i in c],
            "got": (c < 3) * 1,
            "y": b + 6 * (c < 3) + r.normal(0, 2, 4000),
            "y1": b + r.normal(0, 2, 4000),
            "y2": b + r.normal(0, 2, 4000),
            "plan": r.choice(["a", "b"], 4000),
        }
    )
    a = dict(how="staggered", before="y1", before_that="y2", traits=["plan"], group="city")
    if said:
        with pytest.raises(CheckError, match=said):
            _ask(df, **a)
    else:
        assert _ask(df, **a)["kind"] == "answer"


def test_a_control_column_is_read_the_right_way_round():
    csv = b"id,holdout,y\n" + b"".join(b"%d,%d,%d\n" % (i, i % 2, i % 7) for i in range(100))
    col = next(c for c in check.open_file(csv)["columns"] if c["name"] == "holdout")
    assert col["got_it_guess"] == "0"


# ----- a launch everybody got -----
def _days(n=196, launch=168, seed=0, slope=0.0, effect=0.0, noise=0.05):
    r = np.random.default_rng(seed)
    z = np.arange(n)
    y = 300 * np.exp(slope * z + r.normal(0, noise, n)) * np.where(z >= launch, 1 + effect, 1)
    d = pd.date_range("2026-01-05", periods=n).strftime("%Y-%m-%d")
    return pd.DataFrame({"day": d, "orders": y.round()}), d[launch]


def _everybody(df, launched, **kw):
    a = {
        "how": "everybody",
        "when": "day",
        "number": "orders",
        "launched": launched,
        "finished": True,
    } | kw
    return check.answer(json.dumps(a).encode(), df.to_csv(index=False).encode())


def test_the_last_day_has_to_be_called_finished_or_is_left_out():
    df, launched = _days(n=182, seed=1)
    df.loc[df.index[-1], "orders"] = 20  # exported at breakfast
    a = {"how": "everybody", "when": "day", "number": "orders", "launched": launched}
    with pytest.raises(CheckError, match=r"(?i)over|finished|complete"):
        check.answer(json.dumps(a).encode(), df.to_csv(index=False).encode())
    df, launched = _days(n=183, seed=1)
    whole = _everybody(df[:-1], launched)
    df.loc[df.index[-1], "orders"] = 20
    assert _everybody(df, launched, finished=False)["value"] == whole["value"]


def test_the_headline_never_says_a_growing_number_fell():
    df, launched = _days(slope=0.004, effect=-0.12, noise=0.03)
    o = _everybody(df, launched)
    assert (
        o["kind"] == "answer" and "below" in o["headline"] and "went down" not in o["headline"]
    ), o["headline"]


def test_a_spike_just_before_the_launch_gets_no_direction_and_no_size():
    df, launched = _days(seed=3)
    df.loc[161:167, "orders"] *= 2.2
    o = _everybody(df, launched)
    assert (
        o["kind"] == "unclear"
        and "No clear answer" in o["headline"]
        and "most likely" not in o["range"]
    ), o


def test_a_few_repeated_dates_are_named():
    df, launched = _days(seed=4)
    with pytest.raises(CheckError, match="more than once|twice|repeat"):
        _everybody(pd.concat([df, df.iloc[[50]]]), launched)


def test_dates_that_could_be_read_two_ways_do_not_block_a_file_that_may_not_need_them():
    out = check.open_file(
        b"id,got,y,signup\n1,1,4,01/02/2026\n2,0,3,02/01/2026\n3,1,5,01/02/2026\n4,0,6,02/01/2026\n"
    )
    assert out["dates"] == [] and any("signup" in n and "month first" in n for n in out["notes"])
