# ruff: noqa: E501
"""Shared input validation and design-matrix building for the estimators."""

from collections.abc import Sequence
from itertools import combinations
from typing import NamedTuple

import numpy as np
import pandas as pd

Z_95 = 1.959963984540054  # two-sided 95% normal quantile


def binary_treatment(df: pd.DataFrame, t: str) -> np.ndarray:
    vals = set(pd.unique(df[t]))
    if not vals <= {0, 1} or len(vals) < 2:
        raise ValueError(f"treatment '{t}' must be coded 0/1 with both groups present; got {vals}")
    return df[t].to_numpy(dtype=float)


def require_complete(df: pd.DataFrame, cols: list[str]) -> None:
    missing = [c for c in cols if df[c].isna().any()]
    if missing:
        # No silent drops (staff-engineer rule): the data step must decide what to do.
        raise ValueError(f"missing values in {missing}; handle them in the data step first")


def design_matrix(df: pd.DataFrame, covariates: list[str]) -> np.ndarray:
    """Numeric columns as-is; text/categorical columns one-hot encoded (first level dropped)."""
    x = pd.get_dummies(df[covariates], drop_first=True, dtype=float)
    return x.to_numpy(dtype=float)


FEW = 20  # a whole-number column with 3 to this many values is read as a code (region 1 to 6, store 1 to 12)
LEVEL_ROWS = 10  # each of its values must have at least this many rows
MANY = 10  # a number with more values than this also gets a squared term
MOST_PAIRS = 30  # more than this adds time and memory, not a better comparison
ZEROS = 0.1  # share of zeros, or of everything else, above which being zero is its own trait
BINS = 4  # equal-sized bands a number is cut into when it is looked at together with another reason
CELL_ROWS = 20  # a combination of two reasons needs this many rows to count on its own
ROWS_PER_PAIR = (
    80  # and there is at most one combination for this many customers, the largest first
)
SKEWED = 2.0  # sample skewness above which a number that is never negative is put on a log scale


class Design(NamedTuple):
    main: pd.DataFrame
    squares: pd.DataFrame
    pairs: pd.DataFrame  # combinations of two reasons, such as "pro and in India" (ADR-063)

    def matrix(self) -> np.ndarray:
        return np.hstack([p.to_numpy(dtype=float) for p in self])


def flexible_design(df: pd.DataFrame, covariates: list[str], reasons: Sequence[str] = ()) -> Design:
    """The columns the adjusted comparison uses, and the squares added to them (ADR-062). Straight lines alone miss a
    launch given to both ends of a range, or to regions stored as numbers, and give a confident wrong answer.

    Text is one-hot encoded; a short list of whole numbers is too; a long-tailed amount such as past spend goes on a
    log scale; every other number also gets its square."""
    main, squares = [], []
    for c in covariates:
        s = df[c]
        if not pd.api.types.is_numeric_dtype(s) or pd.api.types.is_bool_dtype(s):
            main.append(pd.get_dummies(df[[c]], drop_first=True, dtype=float))
            continue
        v = s.astype(float)
        if is_code(v):
            main.append(pd.get_dummies(s.astype(str), prefix=c, drop_first=True, dtype=float))
            continue
        name, many = c, v.nunique() > MANY
        if many and v.min() >= 0 and v.skew() > SKEWED:
            v, name = np.log1p(v / v[v > 0].median()), f"log of {c}"
        main.append(v.rename(name).to_frame())
        zero = df[c].eq(0)
        if (
            many and ZEROS <= zero.mean() <= 1 - ZEROS
        ):  # no past spend at all is not just a low amount
            main.append(zero.astype(float).rename(f"{c} is 0").to_frame())
        if many:
            squares.append((((v - v.mean()) / v.std()) ** 2).rename(f"{name} squared").to_frame())
    empty = pd.DataFrame(index=df.index)
    return Design(
        pd.concat(main, axis=1) if main else empty,
        pd.concat(squares, axis=1) if squares else empty,
        _pairs(df, [c for c in dict.fromkeys(reasons) if c in covariates]),
    )


def _pairs(df: pd.DataFrame, reasons: list[str]) -> pd.DataFrame:
    """One column for each well-filled combination of two of the reasons people got it, and the plain product of two
    numbers. Chosen by the number of rows only, never by who got it or by the result."""
    if len(reasons) < 2:
        return pd.DataFrame(index=df.index)
    room = min(MOST_PAIRS, len(df) // ROWS_PER_PAIR)
    numbers = {c for c in reasons if _is_amount(df[c])}
    bands = {c: _bands(df[c]) for c in reasons}
    out: dict[str, np.ndarray] = {}
    cells = []
    for a, b in combinations(reasons, 2):
        if {a, b} <= numbers and len(out) < room:
            za, zb = ((df[c] - df[c].mean()) / df[c].std() for c in (a, b))
            out[f"{a} times {b}"] = (za * zb).to_numpy(dtype=float)
        k = bands[b].max() + 1
        counts = np.bincount(bands[a] * k + bands[b])
        cells += [
            (-n, a, b, cell // k, cell % k) for cell, n in enumerate(counts) if n >= CELL_ROWS
        ]
    for _, a, b, i, j in sorted(cells)[: max(0, room - len(out))]:
        out[f"{a} {i} and {b} {j}"] = ((bands[a] == i) & (bands[b] == j)).astype(float)
    return pd.DataFrame(out, index=df.index)


def _is_amount(s: pd.Series) -> bool:
    number = pd.api.types.is_numeric_dtype(s) and not pd.api.types.is_bool_dtype(s)
    return number and not is_code(s.astype(float)) and s.nunique() > 2


def _bands(s: pd.Series) -> np.ndarray:
    """A number from 0 for each customer: which band or which value they have."""
    if _is_amount(s):
        s = pd.qcut(s.astype(float), BINS, labels=False, duplicates="drop")
    return pd.factorize(s, sort=True)[0]


def is_code(v: pd.Series) -> bool:
    """Whether a column of numbers is a short list of codes, such as region 1 to 6."""
    counts = v.value_counts()
    return (
        3 <= len(counts) <= FEW and bool((v.dropna() % 1 == 0).all()) and counts.min() >= LEVEL_ROWS
    )
