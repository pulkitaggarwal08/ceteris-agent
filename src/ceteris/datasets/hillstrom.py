"""Hillstrom (MineThatData) e-mail RCT, 64k customers, 2008.

v1 uses the Women's e-mail arm vs no e-mail, outcome = visit (binary). Truth: the full RCT's
difference in visit rates (ATE). The men's arm is dropped.
"""

import pandas as pd

from ceteris.datasets.fetch import fetch

TREATED, CONTROL = "Womens E-Mail", "No E-Mail"
COVARIATES = ["recency", "history", "mens", "womens", "newbie", "zip_code", "channel"]


def prepare_hillstrom(raw: pd.DataFrame) -> pd.DataFrame:
    df = raw.loc[raw.segment.isin([TREATED, CONTROL])].copy()
    df["treatment"] = (df.segment == TREATED).astype(int)
    return df.loc[:, [*COVARIATES, "treatment", "visit"]].reset_index(drop=True)


def rct_ate(df: pd.DataFrame) -> float:
    return float(
        df.loc[df.treatment == 1, "visit"].mean() - df.loc[df.treatment == 0, "visit"].mean()
    )


def load() -> tuple[pd.DataFrame, float]:
    """Return (full RCT table, true ATE)."""
    df = prepare_hillstrom(pd.read_csv(fetch("hillstrom.csv")))
    return df, rct_ate(df)
