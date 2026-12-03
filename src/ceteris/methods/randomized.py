"""Difference in means for randomised rollouts, with the Neyman (unequal-variance) CI."""

import numpy as np
import pandas as pd

from ceteris.methods._common import Z_95, binary_treatment, require_complete
from ceteris.schema import Estimate


def difference_in_means(df: pd.DataFrame, t: str, y: str) -> Estimate:
    require_complete(df, [t, y])
    tr = binary_treatment(df, t)
    yv = df[y].to_numpy(dtype=float)
    y1, y0 = yv[tr == 1], yv[tr == 0]
    value = y1.mean() - y0.mean()
    se = np.sqrt(y1.var(ddof=1) / len(y1) + y0.var(ddof=1) / len(y0))
    return Estimate(
        estimand="ATE",
        value=float(value),
        ci_low=float(value - Z_95 * se),
        ci_high=float(value + Z_95 * se),
        n_treated=len(y1),
        n_control=len(y0),
        method="difference_in_means",
    )
