# ruff: noqa: E501
"""Group-placebo eval for dated launches (handoff T2; pre-registered in ADR-023 before this file existed).

    uv run python -m evals.group_launch [--seeds 200]

SIMULATION, labelled as such. 20 groups (4 launched), 150 customers per group, three periods. Outcome for customer u
in group g at period t: a_u + G[g,t] + e[u,t], with a_u = 0.5*x_u + N(0,1), e ~ N(0,1), and group drift as a random
walk (G[g,earlier] = 0; each later period adds N(0, drift_sd)). Arms: zero effect, and a true effect of 3 * drift_sd
for launched customers in the after period. Writes evals/results/group-launch-<date>.{json,md}.
"""

import argparse
import datetime as dt
import json
from pathlib import Path

import numpy as np
import pandas as pd

from ceteris.core import analyze
from ceteris.schema import CausalQuestion, Evidence, RolloutStory

ROOT = Path(__file__).resolve().parents[1]
GROUPS, LAUNCHED, PER_GROUP = 20, 4, 150
DRIFTS = (0.1, 0.3, 0.5)
Q = CausalQuestion(
    treatment="got",
    outcome="after",
    unit="customer",
    estimand="ATT",
    baseline="before",
    pre_baseline="earlier",
    group="market",
)
STORY = RolloutStory(
    assignment_type="staggered",
    evidence=(
        Evidence(source="text", url_or_path="sim", quote="Launched in four markets on one date."),
    ),
)


def simulate(seed: int, drift: float, effect: float) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    g = np.repeat(np.arange(GROUPS), PER_GROUP)
    n = len(g)
    x = rng.normal(size=n)
    a = 0.5 * x + rng.normal(size=n)
    walk = np.zeros((GROUPS, 3))
    walk[:, 1] = rng.normal(0, drift, GROUPS)
    walk[:, 2] = walk[:, 1] + rng.normal(0, drift, GROUPS)
    launched = rng.choice(GROUPS, LAUNCHED, replace=False)
    got = np.isin(g, launched).astype(int)
    periods = [a + walk[g, k] + rng.normal(size=n) for k in range(3)]
    periods[2] = periods[2] + effect * got
    return pd.DataFrame(
        {
            "market": [f"m{i}" for i in g],
            "x": x,
            "got": got,
            "earlier": periods[0],
            "before": periods[1],
            "after": periods[2],
        }
    )


def run(seeds: int) -> dict:
    out: dict = {"seeds": seeds, "cells": {}}
    for drift in DRIFTS:
        for arm, effect in (("zero", 0.0), ("true", 3 * drift)):
            claimed = detected = refused = 0
            for s in range(seeds):
                v = analyze(simulate(s, drift, effect), Q, STORY, ["x"], None, seed=s)
                if v.label == "refused":
                    refused += 1
                    continue
                e = v.estimate
                if not (e.ci_low <= 0 <= e.ci_high):
                    claimed += 1
                if e.ci_low > 0:
                    detected += 1
            key = f"drift={drift} {arm}"
            out["cells"][key] = {
                "refused": refused / seeds,
                "false_claim" if arm == "zero" else "detected": (
                    claimed if arm == "zero" else detected
                )
                / seeds,
            }
            print(key, out["cells"][key], flush=True)
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", type=int, default=200)
    a = ap.parse_args()
    out = run(a.seeds)
    stamp = dt.date.today().isoformat()
    (ROOT / "evals" / "results" / f"group-launch-{stamp}.json").write_text(
        json.dumps(out, indent=2) + "\n"
    )
    lines = [
        f"# Group-placebo eval {stamp} (SIMULATION; pre-registered in ADR-023)",
        "",
        "| Drift sd | False claims, zero effect (≤ 10%) | Detected, effect = 3 × drift (≥ 60%) |",
        "|---|---|---|",
    ]
    for d in DRIFTS:
        z, t = out["cells"][f"drift={d} zero"], out["cells"][f"drift={d} true"]
        lines.append(f"| {d} | {z['false_claim']:.1%} | {t['detected']:.1%} |")
    (ROOT / "evals" / "results" / f"group-launch-{stamp}.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
