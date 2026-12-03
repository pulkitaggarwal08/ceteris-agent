"""Head-to-head benchmark (ADR-054). Pre-registration: evals/benchmark/PREREGISTRATION.md.

    uv run python -m evals.benchmark.run --workers 6

Writes evals/results/benchmark-<date>.jsonl and .md.
"""

import argparse
import datetime as dt
import json
import os
import pickle
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

import numpy as np
import pandas as pd
import statsmodels.api as sm
from scipy import stats
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler

from ceteris.core import analyze
from ceteris.datasets.osrct import osrct_sample
from ceteris.schema import RolloutStory
from evals.blind.data import CACHE, draw_driver, load
from evals.blind.run import ANALYSIS_SEED, CODE, EV_OPTIN, EV_RCT, EV_TARGETED, KEYS, Q, _coded

ROOT = Path(__file__).resolve().parents[2]
RESULTS = ROOT / "evals" / "results"
BETAS = (0.5, 1.5)
SEEDS = range(20, 40)
METHODS = ("naive", "regression", "propensity", "ceteris")
Z = stats.norm.ppf(0.975)
_STATE: dict = {}


def _x(df: pd.DataFrame, cols: list[str]) -> pd.DataFrame:
    x = pd.get_dummies(df[cols], drop_first=True, dtype=float)
    return x.loc[:, x.std() > 0]


def naive(df, cols):
    t, y = df.treatment.astype(bool), df.outcome.astype(float)
    a, b = y[t], y[~t]
    est = a.mean() - b.mean()
    se = np.sqrt(a.var() / len(a) + b.var() / len(b))
    return est, est - Z * se, est + Z * se


def regression(df, cols):
    x = _x(df, cols)
    x.insert(0, "\x00t", df.treatment.astype(float).values)
    fit = sm.OLS(df.outcome.astype(float), sm.add_constant(x, has_constant="add")).fit(
        cov_type="HC1"
    )
    est, se = fit.params["\x00t"], fit.bse["\x00t"]
    return est, est - Z * se, est + Z * se


def propensity(df, cols):
    x = StandardScaler().fit_transform(_x(df, cols))
    t = df.treatment.astype(int).to_numpy()
    y = df.outcome.astype(float).to_numpy()
    ps = LogisticRegression(max_iter=2000).fit(x, t).predict_proba(x)[:, 1]
    strata = pd.qcut(ps, 5, labels=False, duplicates="drop")
    parts = []
    for s in np.unique(strata):
        m = strata == s
        yt, yc = y[m & (t == 1)], y[m & (t == 0)]
        if len(yt) < 3 or len(yc) < 3:
            continue
        parts.append(
            (m.sum(), yt.mean() - yc.mean(), yt.var(ddof=1) / len(yt) + yc.var(ddof=1) / len(yc))
        )
    n = sum(p[0] for p in parts)
    est = sum(p[0] / n * p[1] for p in parts)
    se = np.sqrt(sum((p[0] / n) ** 2 * p[2] for p in parts))
    return est, est - Z * se, est + Z * se


BASELINES = {"naive": naive, "regression": regression, "propensity": propensity}


def _init(paths):
    os.environ.setdefault("OMP_NUM_THREADS", "1")
    for k, p in paths.items():
        _STATE[k] = pickle.loads(Path(p).read_bytes())


def run_one(key: str, arm: str, beta: float, seed: int) -> list[dict]:
    p = _STATE[key]
    driver = draw_driver(key, p.pool)
    if arm == "rct":
        data, cols = p.frame, list(p.pool)
        story = RolloutStory(assignment_type="randomized", evidence=[EV_RCT])
    else:
        kept = osrct_sample(_coded(p.frame, driver), "treatment", CODE, beta, seed=seed)
        kept = kept.drop(columns=[CODE])
        if arm == "kept":
            data, cols = kept, list(p.pool)
            story = RolloutStory(
                assignment_type="targeted", evidence=[EV_TARGETED], selection_on=[driver]
            )
        else:
            data, cols = kept.drop(columns=[driver]), [c for c in p.pool if c != driver]
            story = RolloutStory(assignment_type="opt_in", evidence=[EV_OPTIN])
    base = {"dataset": key, "arm": arm, "beta": beta, "seed": seed, "truth": p.truth}
    rows = []
    for name, fn in BASELINES.items():
        est, lo, hi = fn(data, cols)
        rows.append(
            {**base, "method": name, "answered": True, "value": est, "ci_low": lo, "ci_high": hi}
        )
    v = analyze(data, Q[key], story, cols, None, ANALYSIS_SEED)
    e = v.estimate
    ans = v.label != "refused" and e is not None
    rows.append(
        {
            **base,
            "method": "ceteris",
            "answered": ans,
            "label": v.label,
            "value": e.value if ans else None,
            "ci_low": e.ci_low if ans else None,
            "ci_high": e.ci_high if ans else None,
        }
    )
    for r in rows:
        r["right"] = bool(r["answered"] and r["ci_low"] <= r["truth"] <= r["ci_high"])
        r["confidently_wrong"] = bool(r["answered"] and not r["right"])
    return rows


def _pct(x: float) -> str:
    return f"{100 * x:.0f}%"


def summarize(df: pd.DataFrame) -> str:
    out = [
        "| Dataset | Arm | Beta | Method | Right | Confidently wrong | Refused | n |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for (k, a, b), g in df.groupby(["dataset", "arm", "beta"], sort=True):
        for m in METHODS:
            h = g[g.method == m]
            out.append(
                f"| {k} | {a} | {b if a != 'rct' else '-'} | {m} | {_pct(h.right.mean())} | "
                f"{_pct(h.confidently_wrong.mean())} | {_pct(1 - h.answered.mean())} | {len(h)} |"
            )
    out += [
        "",
        "**Pooled by arm**",
        "",
        "| Arm | Method | Right | Confidently wrong | Refused | n |",
        "|---|---|---|---|---|---|",
    ]
    for a in ("rct", "kept", "hidden"):
        for m in METHODS:
            h = df[(df.arm == a) & (df.method == m)]
            out.append(
                f"| {a} | {m} | {_pct(h.right.mean())} | {_pct(h.confidently_wrong.mean())} | "
                f"{_pct(1 - h.answered.mean())} | {len(h)} |"
            )
    return "\n".join(out)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=6)
    args = ap.parse_args()
    stamp = dt.date.today().isoformat()
    jsonl = RESULTS / f"benchmark-{stamp}.jsonl"
    md = RESULTS / f"benchmark-{stamp}.md"
    paths = {}
    for k in KEYS:
        path = CACHE / k / "prepared.pkl"
        if not path.exists():
            path.write_bytes(pickle.dumps(load(k)))
        paths[k] = str(path)
    jobs = [(k, "rct", 0.0, 0) for k in KEYS]
    jobs += [(k, a, b, s) for k in KEYS for b in BETAS for a in ("kept", "hidden") for s in SEEDS]
    rows = []
    jsonl.write_text("")
    with ProcessPoolExecutor(args.workers, initializer=_init, initargs=(paths,)) as ex:
        futs = [ex.submit(run_one, *j) for j in jobs]
        for i, f in enumerate(as_completed(futs), 1):
            got = f.result()
            rows += got
            with jsonl.open("a") as fh:
                fh.write("".join(json.dumps(r, default=float) + "\n" for r in got))
            if i % 20 == 0:
                print(f"{i}/{len(jobs)} done", flush=True)
    df = pd.DataFrame(rows)
    md.write_text(
        f"# Head-to-head benchmark {stamp} (ADR-054)\n\nPre-registration: "
        "`evals/benchmark/PREREGISTRATION.md` (committed before this run).\n\n"
        f"{summarize(df)}\n"
    )
    print(summarize(df))


if __name__ == "__main__":
    main()
