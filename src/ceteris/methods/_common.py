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
