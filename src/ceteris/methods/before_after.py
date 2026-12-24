# ruff: noqa: E501, SIM905
"""Did a number move more than it usually moves, right after a launch that everybody got? (ADR-058)

With nobody left out there is no comparison group, so this never says the launch caused anything.

    R(s) = log( mean of the H weeks from s ) - log( mean of the H weeks before s )

R at the launch is compared with R at every earlier pretend launch date. Their mean is the usual drift, their spread
is how much the number moves by itself. Whole weeks cancel weekday patterns. With a comparison number that the launch
couldn't touch, R is the difference between the two. Regression standard errors are not used: they assume independent
days, and daily numbers aren't.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.stats import t as student_t

WINDOWS = (4, 3, 2)  # weeks on each side of a date, longest first
MIN_BLOCKS = 6  # stretches of history, each one window long
MIN_FILLED = 0.75  # of a window's expected points
SHOWS_UP = 1.43  # x the half-width: a real change this big is seen about 4 times in 5
WIDEN = 1.25  # chosen on the development half only, then frozen (ADR-058)


class TooShort(ValueError):
    """Not enough history. `before` and `after` are the weeks there are."""

    def __init__(self, before: int, after: int):
        super().__init__(f"{before} weeks before and {after} after")
        self.before, self.after = before, after


@dataclass(frozen=True)
class BeforeAfter:
    change: float  # 0.12 = 12% more than expected
    low: float
    high: float
    weeks: int  # the window
    before: float  # average per point before the launch
    after: float
    expected: float  # what the usual drift would have given
    pretend: int  # how many pretend dates
    as_big: int  # how many of them moved at least this much
    smallest: float  # the smallest rise this history could show
    unsettled: bool  # the stretch just before the launch was itself unusual
    beyond_usual: bool
    explained_before: (
        bool  # a move like the one just before the launch would be enough to explain it (ADR-062)
    )


def _ratios(x: np.ndarray, h: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """log(after/before) at every split point s = h .. n-h, with both means. NaN where too little is filled in."""
    ok = np.isfinite(x)
    total = np.concatenate([[0.0], np.cumsum(np.where(ok, x, 0.0))])
    count = np.concatenate([[0], np.cumsum(ok)])
    s = np.arange(h, len(x) - h + 1)
    nb, na = count[s] - count[s - h], count[s + h] - count[s]
    usual = max(1, int(np.median(nb))) if len(nb) else 1  # some numbers skip weekends
    with np.errstate(divide="ignore", invalid="ignore"):
        b, a = (total[s] - total[s - h]) / nb, (total[s + h] - total[s]) / na
        r = np.log(a) - np.log(b)
    r[(nb < MIN_FILLED * usual) | (na < MIN_FILLED * usual) | ~np.isfinite(r)] = np.nan
    return r, b, a


def before_after(
    x: np.ndarray, launch: int, per_week: int, compare: np.ndarray | None = None
) -> BeforeAfter:
    """`x` has one point per day (per_week=7) or per week (1), NaN where missing; `launch` is the first point after."""
    x = np.asarray(x, dtype=float)
    pre, post = launch // per_week, (len(x) - launch) // per_week
    weeks = next((w for w in WINDOWS if post >= w and pre // w >= MIN_BLOCKS), None)
    if weeks is None:
        raise TooShort(pre, post)
    h = weeks * per_week
    x = x[: launch + h]
    r, b, a = _ratios(x, h)
    if compare is not None:
        r = r - _ratios(np.asarray(compare, dtype=float)[: launch + h], h)[0]
    at = r[-1]
    past = r[: launch - 2 * h + 1]  # both windows entirely before the launch
    past = past[np.isfinite(past)]
    blocks = pre // weeks
    if not np.isfinite(at) or len(past) < (MIN_BLOCKS - 2) * h:
        raise TooShort(pre, post)
    drift, spread = float(past.mean()), float(past.std(ddof=1))
    half = WIDEN * student_t.ppf(0.975, blocks - 2) * spread * (1 + 1 / (blocks - 1)) ** 0.5
    d, earlier = at - drift, abs(past[-1] - drift)
    pct = lambda v: float(np.expm1(v))  # noqa: E731
    return BeforeAfter(
        change=pct(d), low=pct(d - half), high=pct(d + half), weeks=weeks,
        before=float(b[-1]), after=float(a[-1]), expected=float(a[-1] / np.exp(d)),
        pretend=len(past), as_big=int((np.abs(past - drift) >= abs(d)).sum()), smallest=pct(SHOWS_UP * half),
        unsettled=bool(earlier > 2 * spread), beyond_usual=bool(abs(d) > half),
        explained_before=bool(earlier > 2 * spread and abs(d) - earlier <= half),
    )  # fmt: skip
