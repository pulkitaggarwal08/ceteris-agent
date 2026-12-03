"""D2 (ADR-010): does the GBM propensity model stop the balance veto refusing accurate AIPW
estimates?

Pre-registered in evals/d2/PREREGISTRATION.md (committed before this file was first run).
    uv run python -m evals.d2.run_d2
Writes evals/results/d2-learner-veto-2026-11-12.{json,md}. Deterministic: draw d uses seed d.
"""

import json
from pathlib import Path

import numpy as np
import pandas as pd

from ceteris.checks.balance import balance_check
from ceteris.datasets import hillstrom
from ceteris.methods.adjustment import aipw

ROOT = Path(__file__).resolve().parents[2]
DRAWS = 40
N = 5000
BIASING = "recency"
COVS = list(hillstrom.COVARIATES)
# name -> (selection function, beta). Reconstructed S2c variants (see PREREGISTRATION.md).
VARIANTS = {
    "V_lin": ("lin", 1.5),
    "V_log": ("log", 1.5),
    "V_step": ("step", 1.5),
    "V_lin_weak": ("lin", 0.5),
}


def _f(rct: pd.DataFrame, kind: str) -> pd.Series:
    c = rct[BIASING].astype(float)
    if kind == "lin":
        return c
    if kind == "log":
        return np.log(c)
    return (c >= c.median()).astype(float)  # step


def select(rct: pd.DataFrame, kind: str, beta: float, seed: int) -> pd.DataFrame:
    """OSRCT selection (Gentzel et al. 2021): keep units whose randomised arm matches a preferred
    draw."""
    f = _f(rct, kind)
    z = (f - f.mean()) / f.std(ddof=0)
    p = 1.0 / (1.0 + np.exp(-beta * z.to_numpy()))
    preferred = np.random.default_rng(seed).binomial(1, p)
    return rct.loc[rct["treatment"].to_numpy() == preferred].reset_index(drop=True)


def arm(sub: pd.DataFrame, learner: str, ate: float, seed: int) -> dict:
    res = aipw(
        sub, t="treatment", y="visit", covariates=COVS, estimand="ATE", seed=seed, learner=learner
    )
    bal = balance_check(sub, sub["treatment"].to_numpy(), COVS, res.propensity, "ATE")
    refused = bal.status == "fail"
    e = res.estimate
    covers = e.ci_low <= ate <= e.ci_high
    return {
        "refused": refused,
        "covers": covers,
        "confident_miss": (not refused) and (not covers),
        "abs_err": abs(e.value - ate),
        "balance_metric": bal.metric,
    }


def run() -> dict:
    df, ate = hillstrom.load()
    out = {"truth": ate, "draws": DRAWS, "n": N, "variants": {}}
    for name, (kind, beta) in VARIANTS.items():
        rows = {"linear": [], "gbm": []}
        for d in range(DRAWS):
            kept = select(df, kind, beta, seed=d)
            sub = kept.sample(n=min(N, len(kept)), random_state=d).reset_index(drop=True)
            if sub["treatment"].nunique() < 2:
                continue
            for learner in rows:
                rows[learner].append(arm(sub, learner, ate, seed=d))
        summary = {}
        for learner, rs in rows.items():
            r = pd.DataFrame(rs)
            refused_cover = int((r["refused"] & r["covers"]).sum())
            summary[learner] = {
                "refused": float(r["refused"].mean()),
                "confident_miss": float(r["confident_miss"].mean()),
                "answered_covers": float(r.loc[~r["refused"], "covers"].mean())
                if (~r["refused"]).any()
                else None,
                "refused_but_covers": refused_cover / max(int(r["refused"].sum()), 1),
                "mean_abs_err": float(r["abs_err"].mean()),
                "draws": len(r),
            }
        out["variants"][name] = summary
        print(name, json.dumps(summary, indent=1), flush=True)
    return out


def decide(out: dict) -> dict:
    v = out["variants"]
    lin, gbm = {k: v[k]["linear"] for k in v}, {k: v[k]["gbm"] for k in v}
    non_control = ["V_log", "V_step", "V_lin_weak"]
    c1 = sum((lin[k]["refused"] - gbm[k]["refused"]) >= 0.25 for k in non_control) >= 2
    c2 = all(gbm[k]["confident_miss"] <= lin[k]["confident_miss"] + 0.02 for k in v)
    c3 = gbm["V_lin"]["refused"] <= lin["V_lin"]["refused"]
    switch = c1 and c2 and c3
    return {
        "c1_refuses_less_on_2_of_3": c1,
        "c2_no_more_confident_misses": c2,
        "c3_control_refusal_not_higher": c3,
        "decision": "switch the veto to the GBM propensity"
        if switch
        else "keep today's (linear) rule",
    }


def predictions(out: dict) -> dict:
    v = out["variants"]
    lin, gbm = {k: v[k]["linear"] for k in v}, {k: v[k]["gbm"] for k in v}
    p1 = all(lin[k]["refused"] >= 0.5 for k in ("V_log", "V_step"))
    p2 = all(gbm[k]["refused"] < lin[k]["refused"] for k in ("V_log", "V_step"))
    p3 = not decide(out)["c2_no_more_confident_misses"]
    p4 = lin["V_lin"]["confident_miss"] <= 0.05
    return {"P1": p1, "P2": p2, "P3": p3, "P4": p4}


def main() -> None:
    out = run()
    out["decision"] = decide(out)
    out["predictions"] = predictions(out)
    (ROOT / "evals/results/d2-learner-veto-2026-11-12.json").write_text(
        json.dumps(out, indent=2) + "\n"
    )
    print(json.dumps({"decision": out["decision"], "predictions": out["predictions"]}, indent=1))


if __name__ == "__main__":
    main()
