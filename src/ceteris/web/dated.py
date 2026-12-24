# ruff: noqa: E501  (plain-words messages shown to visitors)
"""A launch everybody got: a date, a number and the launch date (ADR-058). Never says the launch caused a change."""

from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd

from ceteris.methods.before_after import MIN_BLOCKS, WINDOWS, TooShort, before_after
from ceteris.web.limits import CheckError

COUNT_ROWS = "\x00rows"  # "how many rows there are each day": one row per order, sign-up or payment
NOT_CAUSE = (
    "Everybody got the launch, so there is nobody to compare with. This says the number moved, not why. A sale, a "
    "holiday, a price change, a press mention or a change in how you count would look exactly the same."
)
NEXT_TIME = (
    "Next time, hold the launch back from a random 10 to 50% of customers for a few weeks. Then this page can compare "
    "the two groups and say what the launch itself did."
)


def parse_dates(s: pd.Series) -> pd.Series | None:
    """Days, or None if this isn't a date column. 03/04/2026 is read whichever way gives evenly spaced days."""
    if pd.api.types.is_numeric_dtype(s) or pd.api.types.is_bool_dtype(s):
        return None
    v = s.dropna().astype(str).str.strip()
    if v.empty or not v.head(200).str.contains(r"\d").all():
        return None

    def read(**kw):
        try:
            out = pd.to_datetime(v, errors="coerce", utc=True, **kw)
        except (ValueError, TypeError, OverflowError):
            return None
        good = out.notna().mean()
        return out.dt.tz_localize(None).dt.normalize() if good >= 0.99 else None

    if v.str.match(r"^\d{4}[-/.]\d{1,2}[-/.]\d{1,2}").mean() > 0.99:
        # Only the written day matters: converting a time zone would move late orders to another day.
        days = v.str.extract(r"^(\d{4}[-/.]\d{1,2}[-/.]\d{1,2})")[0].str.replace(
            r"[/.]", "-", regex=True
        )
        out = pd.to_datetime(days, errors="coerce", format="%Y-%m-%d")
        return out.reindex(s.index) if out.notna().mean() >= 0.99 else None
    m = v.str.extract(r"^(\d{1,2})[-/.](\d{1,2})[-/.](\d{2,4})")
    if m[0].notna().mean() > 0.99:
        a, b, y = (pd.to_numeric(m[i], errors="coerce") for i in range(3))
        y = y.where(y > 99, y + 2000)
        tries = []
        for mo, d in ((a, b), (b, a)):
            out = pd.to_datetime(pd.DataFrame({"year": y, "month": mo, "day": d}), errors="coerce")
            if out.notna().mean() >= 0.99:
                gaps = np.diff(
                    np.unique(out.dropna().to_numpy().astype("datetime64[D]")).astype(int)
                )
                tries.append((float(np.std(gaps)) if len(gaps) else 0.0, out))
        if not tries:
            return None
        if (
            len(tries) == 2
            and abs(tries[0][0] - tries[1][0]) < 1e-9
            and not tries[0][1].equals(tries[1][1])
        ):
            raise CheckError(
                "Can't tell the day from the month in those dates. Write them like 2026-03-04 (year, month, day) and try again.",
                "ambiguous_dates",
            )
        return min(tries, key=lambda x: x[0])[1].reindex(s.index)
    if v.head(200).str.contains(r"[A-Za-z]{3}|\d{4}").all() and not v.str.fullmatch(r"\d+").any():
        out = read(format="mixed")
        return None if out is None else out.reindex(s.index)
    return None


def date_columns(df: pd.DataFrame) -> list[dict]:
    """The columns that hold dates, with their range and whether a day appears more than once."""
    out = []
    for c in df.columns:
        d = parse_dates(df[c].head(2000) if len(df) > 2000 else df[c])
        if d is None:
            continue
        d = parse_dates(df[c]) if len(df) > 2000 else d
        if d is None or d.nunique() < 2:
            continue
        out.append({"name": c, "first": str(d.min().date()), "last": str(d.max().date()),
                    "repeats": bool(d.dropna().duplicated().any())})  # fmt: skip
    return out


def _series(df: pd.DataFrame, days: pd.Series, col: str, repeats: bool) -> pd.Series:
    if col == COUNT_ROWS:
        return pd.Series(1.0, index=df.index).groupby(days).sum()
    if not pd.api.types.is_numeric_dtype(df[col]) or pd.api.types.is_bool_dtype(df[col]):
        raise CheckError(f"'{col}' must be a column of numbers.", "not_numbers")
    if np.isinf(df[col].astype(float)).any():
        raise CheckError(f"'{col}' has infinite values. Fix them and try again.", "not_numbers")
    g = df[col].astype(float).groupby(days)
    return g.sum(min_count=1) if repeats else g.first()


def _show(x: float) -> str:
    a = abs(x)
    return f"{x:,.0f}" if a >= 100 else f"{x:,.1f}" if a >= 10 else f"{x:,.2f}" if a >= 0.1 else f"{x:.3g}"  # fmt: skip


def _pct(x: float) -> str:
    p = x * 100
    return f"{p:+.0f}%" if abs(p) >= 10 else f"{p:+.1f}%"


def _words(name: str, repeats: bool) -> str:
    if name == COUNT_ROWS:
        return "the number of rows"
    return name.replace("_", " ")


def run(df: pd.DataFrame, when: str, number: str, launched: date, compare: str = "", happened: str = "") -> dict:  # fmt: skip
    for c in (when, number, compare):
        if c and c != COUNT_ROWS and c not in df.columns:
            raise CheckError(
                f"'{c}' isn't a column in this file. Choose the file again.", "wrong_file"
            )
    if len({when, number, compare or None}) < (3 if compare else 2):
        raise CheckError(
            "The date, the number and the comparison must be different columns.", "same_column"
        )
    days = parse_dates(df[when])
    if days is None:
        raise CheckError(
            f"Couldn't read '{when}' as dates. Write them like 2026-03-04.", "bad_dates"
        )
    df, days = df[days.notna()], days[days.notna()]
    repeats = bool(days.duplicated().any())
    y = _series(df, days, number, repeats)
    other = _series(df, days, compare, repeats) if compare else None

    seen = y.index.sort_values()
    gap = (
        float(np.median(np.diff(seen.to_numpy()).astype("timedelta64[D]").astype(int)))
        if len(seen) > 1
        else 0
    )
    if gap <= 2:
        per_week, step, unit = 7, 1, "day"
    elif 6 <= gap <= 8:
        per_week, step, unit = 1, 7, "week"
    else:
        raise CheckError(
            "This needs a number for every day or every week. Monthly numbers hide too much to judge one launch.",
            "not_daily",
        )
    grid = pd.date_range(seen[0], seen[-1], freq=f"{step}D")
    if step == 7:  # each date moves to the week it belongs to
        y.index = [grid[min(len(grid) - 1, max(0, round((d - grid[0]).days / 7)))] for d in y.index]
        y = y.groupby(level=0).first()
        if other is not None:
            other.index = [
                grid[min(len(grid) - 1, max(0, round((d - grid[0]).days / 7)))] for d in other.index
            ]
            other = other.groupby(level=0).first()
    y = y.reindex(grid)
    if other is not None:
        other = other.reindex(grid)
    if repeats:  # a day with no orders has no rows: that is a zero, not a gap
        y = y.fillna(0.0)
        other = other.fillna(0.0) if other is not None else None
    for s in (y, other):
        if s is not None and (s.dropna() < 0).any():
            raise CheckError(
                "This works on numbers that are zero or more, such as orders, sign-ups or a conversion rate. Some values here are negative.",
                "negative",
            )
    at = pd.Timestamp(launched)
    if not grid[0] < at <= grid[-1]:
        raise CheckError(
            f"The launch date has to fall inside the file, which runs from {grid[0]:%-d %b %Y} to {grid[-1]:%-d %b %Y}.",
            "date_outside",
        )
    launch = int(np.searchsorted(grid.to_numpy(), at.to_numpy()))
    try:
        r = before_after(
            y.to_numpy(), launch, per_week, None if other is None else other.to_numpy()
        )
    except TooShort as e:
        return _too_short(e, number, repeats)
    return _answer(r, y, other, launch, unit, per_week, number, compare, repeats, happened.strip())


def _too_short(e: TooShort, number: str, repeats: bool) -> dict:
    need = MIN_BLOCKS * WINDOWS[-1]
    if e.after < WINDOWS[-1]:
        why = f"It's too soon. There {'is' if e.after == 1 else 'are'} {e.after} full week{'' if e.after == 1 else 's'} after the launch, and this needs at least {WINDOWS[-1]}."
        settle = ["Come back when two full weeks have passed, and export the file again."]
    elif e.before < need:
        why = f"There isn't enough history. This needs {need} weeks before the launch to learn how much the number usually moves, and the file has {e.before}."
        settle = [
            f"Export the same number from further back: at least {need} weeks before the launch, and a year if you have it."
        ]
    else:
        why = "Too many days are missing or zero to learn how much this number usually moves."
        settle = [
            "Fill the gaps, or use a number that is above zero on most days. Weekly totals often work better for small counts."
        ]
    return {"kind": "refused", "headline": "Your data can't tell.", "why": why, "can_say": [], "settle": [*settle, NEXT_TIME], "checks": [], "mode": "everybody"}  # fmt: skip


def _answer(r, y, other, launch, unit, per_week, number, compare, repeats, happened) -> dict:
    what = _words(number, repeats)
    size = _pct(r.change).lstrip("+-")
    direction = "up" if r.change > 0 else "down"
    if r.beyond_usual:
        headline = (
            f"{what[:1].upper() + what[1:]} went {direction} by about {size}, more than usual."
        )
    else:
        headline = f"{what[:1].upper() + what[1:]} didn't move more than usual."
    span = f"{r.weeks} weeks"
    drift = r.expected / r.before - 1 if r.before else 0.0
    trend = f" Going by its usual trend, about {_show(r.expected)} was expected." if abs(drift) >= 0.005 and not compare else ""  # fmt: skip
    lead = (
        f"The average was {_show(r.after)} a {unit} in the {span} after the launch, against {_show(r.before)} in the {span} before.{trend} "
        f"The change is most likely between {_pct(r.low)} and {_pct(r.high)}."
    )
    share = r.as_big / r.pretend
    often = "none" if r.as_big == 0 else f"{r.as_big:,}"
    checks = [
        {"question": "How often does it move this much with no launch?", "status": "pass" if r.beyond_usual else "fail",
         "plain": f"Ceteris pretended you had launched on each of {r.pretend:,} earlier dates. A change this big or bigger followed {often} of them{'' if r.as_big == 0 else f' ({share:.0%})'}."},
        {"question": "Were the weeks just before the launch normal?", "status": "warn" if r.unsettled else "pass",
         "plain": "No. They were already unusual, so part of this change may be the number going back to normal." if r.unsettled else "Yes. Nothing out of the ordinary was happening just before."},
    ]  # fmt: skip
    if compare:
        checks.append({"question": f"Did {_words(compare, repeats)} move too?", "status": "pass",
                       "plain": f"Its own movement has been taken out, so what is left is the change in {what} beyond it."})  # fmt: skip
    else:
        checks.append({"question": "Did something the launch couldn't touch move too?", "status": "unavailable",
                       "plain": "Not tested. If your file has such a number, such as another country's orders, choose it in step 3. It helps rule out a general rise or fall."})  # fmt: skip
    if compare:
        doubts = [
            f"Everybody got the launch, so there is nobody to compare with. This says {what} moved beyond {_words(compare, repeats)}, not why. "
            f"A sale or a holiday that moved both alike has been taken out. Anything that touched only {what} has not."
        ]
        can = f"If it touched only {what}, this check can't separate the two."
    else:
        doubts, can = [NOT_CAUSE], "This check can't separate the two."
    if happened:
        doubts.append(f"You said this also happened around then: {happened[:200]}. {can}")
    if r.unsettled:
        doubts.append(checks[1]["plain"][4:])
    if not r.beyond_usual:
        doubts.append(
            f"That isn't the same as no effect. With this history, only a change of about {_pct(r.smallest).lstrip('+')} or more would stand out."
        )
    idx = list(y.index)
    n = r.weeks * per_week
    out = {
        "kind": "answer" if r.beyond_usual else "unclear", "mode": "everybody", "headline": headline, "range": lead, "who": "",
        "effect": _pct(r.change), "value": r.change * 100, "low": r.low * 100, "high": r.high * 100, "unit": "%",
        "rests_on": "", "plain_comparison": "", "doubts": " ".join(doubts), "settle": [NEXT_TIME], "checks": checks,
        "chart": {
            "dates": [f"{d:%Y-%m-%d}" for d in idx],
            "values": [None if not np.isfinite(v) else round(float(v), 4) for v in y.to_numpy()],
            "launch": launch, "window": n, "before": r.before, "after": r.after, "expected": r.expected, "unit": unit, "name": what,
        },
    }  # fmt: skip
    return out


def report(o: dict, launched: date) -> str:
    """The downloadable text version."""
    lines = [
        f"# {o['headline']}",
        "",
        o.get("range") or o.get("why", ""),
        "",
        f"Launch date: {launched.isoformat()}",
        "",
    ]
    if o.get("doubts"):
        lines += ["## Before you rely on it", "", o["doubts"], ""]
    if o["checks"]:
        lines += [
            "## How it was checked",
            "",
            *(f"- **{c['question']}** {c['plain']}" for c in o["checks"]),
            "",
        ]
    lines += ["## What to do next", "", *(f"- {x}" for x in o["settle"]), "",
              "Method: the average of whole weeks after the launch divided by the same number of weeks before it, compared with the same measure at every earlier date in the file (ADR-058). Made with Ceteris."]  # fmt: skip
    return "\n".join(lines) + "\n"
