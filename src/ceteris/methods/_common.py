# ruff: noqa: E501
"""Shared input validation and design-matrix building for the estimators."""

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


FEW = 8  # a whole-number column with 3 to this many values is read as a code (region 1 to 6)
LEVEL_ROWS = 10  # each of its values must have at least this many rows
MANY = 10  # a number with more values than this also gets a squared term
SKEWED = 2.0  # sample skewness above which a number that is never negative is put on a log scale


def flexible_design(df: pd.DataFrame, covariates: list[str]) -> tuple[pd.DataFrame, pd.DataFrame]:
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
        if many:
            squares.append((((v - v.mean()) / v.std()) ** 2).rename(f"{name} squared").to_frame())
    empty = pd.DataFrame(index=df.index)
    return (
        pd.concat(main, axis=1) if main else empty,
        pd.concat(squares, axis=1) if squares else empty,
    )


def is_code(v: pd.Series) -> bool:
    """Whether a column of numbers is a short list of codes, such as region 1 to 6."""
    counts = v.value_counts()
    return (
        3 <= len(counts) <= FEW and bool((v.dropna() % 1 == 0).all()) and counts.min() >= LEVEL_ROWS
    )
