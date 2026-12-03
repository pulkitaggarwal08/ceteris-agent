"""OSRCT: turn a randomised experiment into an observational dataset with a known true effect.

Gentzel, Pruthi & Jensen, "How and Why to Use Experimental Data to Evaluate Methods for
Observational Causal Inference", ICML 2021 (arXiv 2010.03051).

Each unit draws a "preferred" arm with P(prefer treated) = sigmoid(beta * z(C)). It is kept only if
its real, randomised arm matches the draw. Because the real arm was random, the kept sample's
treatment depends on C only, so adjusting for C recovers the RCT effect, and hiding C cannot.
"""

import numpy as np
import pandas as pd


def osrct_sample(
    rct: pd.DataFrame, t: str, biasing_covariate: str, beta: float, seed: int, hide: bool = False
) -> pd.DataFrame:
    c = rct[biasing_covariate].astype(float)
    z = (c - c.mean()) / c.std(ddof=0)
    p = 1.0 / (1.0 + np.exp(-beta * z.to_numpy()))
    preferred = np.random.default_rng(seed).binomial(1, p)
    kept = rct.loc[rct[t].to_numpy() == preferred].reset_index(drop=True)
    return kept.drop(columns=[biasing_covariate]) if hide else kept
