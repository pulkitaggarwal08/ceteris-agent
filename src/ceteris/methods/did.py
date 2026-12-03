"""Two-period difference-in-differences on a wide table (ADR-013).

ATT = mean change (outcome - baseline) among units that got the launch, minus the mean change among
units that didn't, with a Welch (unequal-variance) 95% range. Deterministic.
"""

import numpy as np
import pandas as pd

from ceteris.methods._common import Z_95, binary_treatment, require_complete
from ceteris.schema import Estimate


def difference_in_differences(df: pd.DataFrame, t: str, y: str, baseline: str) -> Estimate:
    require_complete(df, [t, y, baseline])
    tr = binary_treatment(df, t)
    d = df[y].to_numpy(dtype=float) - df[baseline].to_numpy(dtype=float)
    d1, d0 = d[tr == 1], d[tr == 0]
    value = d1.mean() - d0.mean()
    se = np.sqrt(d1.var(ddof=1) / len(d1) + d0.var(ddof=1) / len(d0))
    return Estimate(
        estimand="ATT",
        value=float(value),
        ci_low=float(value - Z_95 * se),
        ci_high=float(value + Z_95 * se),
        n_treated=len(d1),
        n_control=len(d0),
        method="difference_in_differences",
    )
