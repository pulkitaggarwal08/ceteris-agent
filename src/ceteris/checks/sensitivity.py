"""Sensitivity to an unmeasured confounder: Cinelli & Hazlett (2020) robustness value (RV).

RV is the strength (partial R-squared with BOTH treatment and outcome) an unmeasured confounder
would need to push the estimate to zero. It is computed on the OLS analogue of the model.

Benchmark: the strongest observed covariate, scored as min(partial R2 with treatment, partial R2
with outcome). If an observed covariate is already that strong, a similar unobserved one could
erase the effect, so the answer is 'warn' (fragile). This check can only warn, never veto: it
cannot see a confounder that is weaker than everything observed yet still present (ADR-006).
"""

import numpy as np
import pandas as pd
import statsmodels.api as sm

from ceteris.schema import CheckResult


def robustness_value(t_stat: float, dof: float) -> float:
    f = abs(t_stat) / np.sqrt(dof)
    return float(0.5 * (np.sqrt(f**4 + 4 * f**2) - f**2))


def _partial_r2(tvalues: pd.Series, dof: float) -> pd.Series:
    return tvalues**2 / (tvalues**2 + dof)


def sensitivity_check(df: pd.DataFrame, t: str, y: str, covariates: list[str]) -> CheckResult:
    x = pd.get_dummies(df[covariates], drop_first=True, dtype=float)
    x = x.loc[:, x.std() > 0]
    if x.shape[1] == 0:
        return CheckResult(
            name="sensitivity", status="unavailable", detail="no covariate varies, so no benchmark"
        )
    yv = df[y].astype(float)
    if yv.std() == 0:
        return CheckResult(
            name="sensitivity", status="unavailable", detail="the outcome is constant"
        )
    # A name no data column can have, so a covariate called "_t" can't collide (audit P2-02).
    tname = "\x00treatment"
    x.columns = [str(c) for c in x.columns]
    tv = df[t].astype(float).rename(tname)
    out = sm.OLS(yv, sm.add_constant(pd.concat([tv, x], axis=1), has_constant="add")).fit()
    if not np.isfinite(out.tvalues[tname]):
        return CheckResult(
            name="sensitivity",
            status="unavailable",
            detail="the outcome is fit exactly; no residual",
        )
    rv = robustness_value(out.tvalues[tname], out.df_resid)
    trt = sm.OLS(tv, sm.add_constant(x, has_constant="add")).fit()
    r2_t = _partial_r2(trt.tvalues.drop("const"), trt.df_resid)
    r2_y = _partial_r2(out.tvalues.drop(["const", tname]), out.df_resid)
    strength = np.minimum(r2_t, r2_y.reindex(r2_t.index))
    bench, name = float(strength.max()), str(strength.idxmax())
    status = "warn" if bench >= rv else "pass"
    detail = (
        f"robustness value {rv:.3f}; strongest observed covariate '{name}' has strength "
        f"{bench:.3f} ({'could' if status == 'warn' else 'could not'} explain the effect away)"
    )
    return CheckResult(name="sensitivity", status=status, detail=detail, metric=rv)
