"""Small randomised tests: how often does the balance check refuse a real A/B test, and how often
does it catch a false "it was random" claim? (ADR-010 D1, ADR-012.)

    uv run python -m evals.balance_small [--draws 200] [--tag baseline]

- **False refusal:** random subsamples of the real Hillstrom RCT (truly randomised), analysed as
  randomized. Any refusal there is wrong.
- **Detection:** random subsamples of OSRCT targeted data (beta = 1.5, and a milder 0.5, on
  recency; recency kept), falsely claimed as randomized. A refusal there is right.
Writes evals/results/balance-small-<tag>.json. Deterministic for a given --draws.
"""

import argparse
import json
from pathlib import Path

import numpy as np

from ceteris.config import load_config
from ceteris.core import analyze
from ceteris.datasets import hillstrom
from ceteris.datasets.osrct import osrct_sample
from ceteris.schema import RolloutStory
from evals.run import EV_RCT, Q_HILL

ROOT = Path(__file__).resolve().parents[1]
SIZES = (100, 200, 500, 2000)
WEAK_BETA = 0.5  # milder targeting than the eval's beta = 1.5, so detection is harder
STORY = RolloutStory(assignment_type="randomized", evidence=[EV_RCT])


def _sub(df, n, rng):
    idx = rng.choice(len(df), size=n, replace=False)
    return df.iloc[idx].reset_index(drop=True)


def run(draws: int) -> dict:
    cfg = load_config(ROOT / "config.toml").osrct
    df, ate = hillstrom.load()
    cov = list(hillstrom.COVARIATES)
    osrct = osrct_sample(df, "treatment", cfg.biasing_covariate, cfg.beta, seed=0)
    weak = osrct_sample(df, "treatment", cfg.biasing_covariate, WEAK_BETA, seed=0)
    out = {"draws": draws, "truth": ate, "sizes": {}}
    for n in SIZES:
        res = {}
        arms = (("rct", df), ("false_random_claim", osrct), ("false_random_claim_weak", weak))
        for arm, source in arms:
            rng = np.random.default_rng(1000 + n)
            refused = covers = 0
            for d in range(draws):
                sub = _sub(source, n, rng)
                if sub.treatment.nunique() < 2:
                    continue
                v = analyze(sub, Q_HILL, STORY, cov, None, seed=d)
                if v.label == "refused":
                    refused += 1
                elif v.estimate.ci_low <= ate <= v.estimate.ci_high:
                    covers += 1
            res[arm] = {"refused": refused / draws, "answered_and_covers": covers / draws}
        out["sizes"][str(n)] = res
        print(n, res, flush=True)
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--draws", type=int, default=200)
    ap.add_argument("--tag", default="baseline")
    a = ap.parse_args()
    out = run(a.draws)
    path = ROOT / "evals" / "results" / f"balance-small-{a.tag}.json"
    path.write_text(json.dumps(out, indent=2) + "\n")
    print("wrote", path)


if __name__ == "__main__":
    main()
