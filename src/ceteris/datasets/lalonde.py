"""LaLonde / NSW job-training data, Dehejia-Wahba sample (NBER mirror).

Truth: the experimental ATT, computed from the randomised NSW sample. Observational versions keep
the NSW treated group and swap in CPS or PSID survey respondents as controls.
"""

from typing import Literal

import pandas as pd

from ceteris.datasets.fetch import fetch

COVARIATES = ["age", "education", "black", "hispanic", "married", "nodegree", "re74", "re75"]
KEEP = ["treat", *COVARIATES, "re78"]


def experimental_att(nsw: pd.DataFrame) -> float:
    return float(nsw.loc[nsw.treat == 1, "re78"].mean() - nsw.loc[nsw.treat == 0, "re78"].mean())


def build_observational(nsw: pd.DataFrame, controls: pd.DataFrame) -> pd.DataFrame:
    treated = nsw.loc[nsw.treat == 1, KEEP]
    ctrl = controls.loc[:, KEEP].assign(treat=0)
    return pd.concat([treated, ctrl], ignore_index=True)


def load_experimental() -> tuple[pd.DataFrame, float]:
    """The randomised NSW sample itself (treated + experimental controls), and its ATT."""
    nsw = pd.read_stata(fetch("nsw_dw.dta"))[KEEP].astype("float64")
    return nsw.reset_index(drop=True), experimental_att(nsw)


def load(control: Literal["cps", "psid"]) -> tuple[pd.DataFrame, float]:
    """Return (observational table, true experimental ATT)."""
    # The .dta files store float32; cast so income sums keep full precision.
    nsw = pd.read_stata(fetch("nsw_dw.dta"))[KEEP].astype("float64")
    ctrl = pd.read_stata(fetch(f"{control}_controls.dta"))[KEEP].astype("float64")
    return build_observational(nsw, ctrl), experimental_att(nsw)
