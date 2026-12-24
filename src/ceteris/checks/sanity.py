# ruff: noqa: E501
"""Sanity checks that run before any estimate (handoff T1, ADR-023).

- `outcome_varies`: the outcome and the change column must each take more than one value. A
  constant outcome produced "0, range 0 to 0" with a confidence label, which is a false certainty.
- `split_ratio`: when a random rollout states its split (for example 50/50 in the flag), the
  actual group sizes must be consistent with it. A chi-square test with p < 0.001 fails, which
  catches a "random" claim whose groups were filtered or mislabelled. Without a stated split the
  check is "unavailable".
- `enough_results`: an adjusted comparison needs enough buyers (and non-buyers) in the smaller group. They are counted
  from everybody together, as if the launch did nothing, so a real drop to zero is never refused for being a drop.
"""

import pandas as pd
from scipy.stats import chisquare

from ceteris.checks._thresholds import MIN_EXPECTED
from ceteris.schema import CheckResult

SPLIT_P_FAIL = 0.001


def outcome_varies(df: pd.DataFrame, treatment: str, outcome: str) -> CheckResult:
    flat = [c for c in (outcome, treatment) if df[c].nunique(dropna=True) < 2]
    if flat:
        which = " and ".join(f"'{c}'" for c in flat)
        return CheckResult(
            name="outcome_varies",
            status="fail",
            detail=f"{which} has the same value for every row, so there is nothing to compare",
        )
    return CheckResult(name="outcome_varies", status="pass", detail="both columns vary")


def split_ratio(treatment: pd.Series, stated_split: float | None) -> CheckResult:
    if stated_split is None or not 0 < stated_split < 1:
        return CheckResult(
            name="split_ratio", status="unavailable", detail="no stated split to compare against"
        )
    n = int(treatment.notna().sum())
    n1 = int((treatment == 1).sum())
    expected = [n * stated_split, n * (1 - stated_split)]
    p = float(chisquare([n1, n - n1], expected).pvalue)
    status = "fail" if p < SPLIT_P_FAIL else "pass"
    return CheckResult(
        name="split_ratio",
        status=status,
        detail=(
            f"{n1:,} of {n:,} got it ({n1 / n:.1%}) against a stated {stated_split:.0%} "
            f"(chi-square p = {p:.2g})"
        ),
        metric=p,
    )


def enough_results(df: pd.DataFrame, treatment: str, outcome: str) -> CheckResult:
    shares = df[outcome].value_counts(normalize=True)
    common = float(shares.iloc[0])
    # Yes/no: the rarer answer. An amount: everybody who differs from the commonest one, usually zero.
    share = min(common, 1 - common) if len(shares) == 2 else 1 - common
    small = int(df[treatment].value_counts().min())
    expected = small * share
    return CheckResult(
        name="enough_results",
        status="pass" if expected >= MIN_EXPECTED else "fail",
        detail=(
            f"the smaller group has {small:,} rows; about {expected:.0f} of them would have a result "
            f"other than the commonest one, and {MIN_EXPECTED} are needed"
        ),
        metric=float(expected),
    )
