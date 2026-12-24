# ruff: noqa: E501
"""Deterministic core: method -> estimate -> checks -> verdict. No LLM anywhere in here (ADR-002).

The orchestrator (T14) wraps this with the LLM steps; the core eval (T7) calls it directly with
the true question and rollout story.
"""

from collections.abc import Sequence

import numpy as np
import pandas as pd

from ceteris.checks.agreement import model_agreement_check
from ceteris.checks.balance import balance_check
from ceteris.checks.groups import group_placebo
from ceteris.checks.overlap import overlap_check
from ceteris.checks.placebo import placebo_check
from ceteris.checks.sanity import enough_results, outcome_varies, split_ratio
from ceteris.checks.sensitivity import sensitivity_check
from ceteris.methods._common import Z_95, flexible_design
from ceteris.methods.adjustment import aipw
from ceteris.methods.did import (
    difference_in_differences,
    group_half_width,
    whole_groups,
    widen,
)
from ceteris.methods.randomized import difference_in_means
from ceteris.methods.rules import choose_method, confidence_label, propose_experiment
from ceteris.schema import CausalQuestion, CheckResult, Refusal, RolloutStory, Verdict


def _placebo_dim(df: pd.DataFrame, t: str, placebo: str | None) -> CheckResult:
    if placebo is None:
        return CheckResult(
            name="placebo", status="unavailable", detail="no pre-treatment outcome chosen"
        )
    e = difference_in_means(df, t=t, y=placebo)
    ok = e.ci_low <= 0 <= e.ci_high
    return CheckResult(
        name="placebo",
        status="pass" if ok else "fail",
        detail=f"difference on pre-treatment '{placebo}' is {e.value:.4g}; should be 0",
        metric=e.value,
    )


PARALLEL_AFTER = CheckResult(
    name="parallel_after",
    status="unavailable",
    detail="whether both groups would have changed alike after the launch can't be tested",
)


def _pre_trend(df: pd.DataFrame, q: CausalQuestion) -> CheckResult:
    """DiD between two pre-launch measurements, where the true effect must be zero (ADR-013)."""
    if not q.pre_baseline:
        return CheckResult(
            name="pre_trend",
            status="unavailable",
            detail="no earlier measurement (pre-baseline) chosen, so the trends weren't compared",
        )
    e = difference_in_differences(df, q.treatment, q.baseline, q.pre_baseline)
    ok = e.ci_low <= 0 <= e.ci_high
    return CheckResult(
        name="pre_trend",
        status="pass" if ok else "fail",
        detail=(
            f"before the launch, the gap between groups moved by {e.value:.4g} from "
            f"'{q.pre_baseline}' to '{q.baseline}' (95% range {e.ci_low:.4g} to {e.ci_high:.4g}); "
            "should be 0"
        ),
        metric=e.value,
    )


SEED_SPREAD_RUNS = 5  # ADR-015 (D4)
MOSTLY = 0.8  # share who got it above which the trees' overlap view is not used (ADR-062)


def _with_seed_spread(e, df, q: CausalQuestion, covs: list[str], estimand, seed: int, reasons=()):
    """Refit with seeds seed+1 .. seed+4. The answer is the middle estimate, and its range allows for how much the
    random split into folds moves it (Chernozhukov et al. 2018, median method). Also records the lowest and highest."""
    runs = [e] + [
        aipw(
            df,
            t=q.treatment,
            y=q.outcome,
            covariates=covs,
            estimand=estimand,
            seed=seed + k,
            flexible=True,
            reasons=reasons,
        ).estimate
        for k in range(1, SEED_SPREAD_RUNS)
    ]
    vals = np.array([r.value for r in runs])
    se = np.array([(r.ci_high - r.ci_low) / (2 * Z_95) for r in runs])
    mid = float(np.median(vals))
    half = Z_95 * float(np.sqrt(np.median(se**2 + (vals - mid) ** 2)))
    return e.model_copy(
        update={
            "value": mid,
            "ci_low": mid - half,
            "ci_high": mid + half,
            "seed_low": float(vals.min()),
            "seed_high": float(vals.max()),
        }
    )


CHANGE = "\x00change"  # collision-proof name for outcome - baseline


def _dated_estimate(work: pd.DataFrame, q: CausalQuestion, covs: list[str], seed: int):
    """The adjusted change, with a range that counts groups instead of customers when the groups are known."""
    res = aipw(work, t=q.treatment, y=CHANGE, covariates=covs, estimand="ATT", seed=seed)
    e = res.estimate
    if whole_groups(work, q.treatment, q.group):
        e = widen(e, group_half_width(res.residual, work, q.treatment, q.group))
    return e, res


def _pre_trend_adjusted(df: pd.DataFrame, q: CausalQuestion, covs: list[str], seed: int):
    """ADR-014: the same adjusted estimator on two pre-launch measurements; should be 0."""
    if not q.pre_baseline:
        return _pre_trend(df, q)
    work = df.assign(**{CHANGE: df[q.baseline] - df[q.pre_baseline]})
    e = _dated_estimate(work, q, covs, seed)[0]
    ok = e.ci_low <= 0 <= e.ci_high
    return CheckResult(
        name="pre_trend",
        status="pass" if ok else "fail",
        detail=(
            f"before the launch, after adjusting, the gap moved by {e.value:.4g} from "
            f"'{q.pre_baseline}' to '{q.baseline}' (95% range {e.ci_low:.4g} to {e.ci_high:.4g}); "
            "should be 0"
        ),
        metric=e.value,
    )


def analyze(
    df: pd.DataFrame,
    q: CausalQuestion,
    rollout: RolloutStory,
    covariates: Sequence[str],
    placebo_outcome: str | None,
    seed: int,
    experimental: bool = False,
) -> Verdict:
    """`experimental=True` runs methods the product has switched off (eval use only)."""
    covs = [c for c in covariates if c != placebo_outcome] if placebo_outcome else list(covariates)
    sane = outcome_varies(df, q.treatment, q.outcome)
    if sane.status == "fail":  # before any method: nothing can be estimated (handoff T1)
        return Verdict(
            label="refused",
            checks=(sane,),
            refusal=Refusal(reason=sane.detail, proposed_experiment=propose_experiment(q)),
        )
    choice = choose_method(q, rollout, covs, experimental)
    if isinstance(choice, Refusal):
        return Verdict(label="refused", refusal=choice)

    t = df[q.treatment].to_numpy(dtype=float)
    if choice.method == "adjusted_difference_in_differences":
        work = df.assign(**{CHANGE: df[q.outcome] - df[q.baseline]})
        estimate, res = _dated_estimate(work, q, covs, seed)
        estimate = estimate.model_copy(update={"method": choice.method})
        checks = [
            overlap_check(res.raw_propensity, t, "ATT"),
            balance_check(work, t, covs, res.propensity, "ATT"),
            _pre_trend_adjusted(df, q, covs, seed),
            sensitivity_check(work, q.treatment, CHANGE, covs),
            group_placebo(
                df, q.treatment, q.outcome, q.baseline, q.group, covs, estimate.value, seed
            ),
            PARALLEL_AFTER,
        ]
        if whole_groups(df, q.treatment, q.group) and estimate.ci_low <= 0 <= estimate.ci_high:
            # No effect is claimed, so ordinary drift between groups is the finding, not a reason to refuse.
            checks = [
                c.model_copy(update={"status": "warn"})
                if c.name == "group_placebo" and c.status == "fail"
                else c
                for c in checks
            ]
    elif choice.method == "difference_in_differences":
        estimate = difference_in_differences(df, q.treatment, q.outcome, q.baseline)
        checks = [
            _pre_trend(df, q),
            group_placebo(
                df, q.treatment, q.outcome, q.baseline, q.group, [], estimate.value, seed
            ),
            PARALLEL_AFTER,
        ]
    elif choice.method == "difference_in_means":
        estimate = difference_in_means(df, t=q.treatment, y=q.outcome, seed=seed)
        # Split check only when a split was stated: "unavailable" would wrongly lower every
        # random test that doesn't state one (deviation from the handoff, ADR-023).
        checks: list[CheckResult] = (
            [split_ratio(df[q.treatment], rollout.stated_split)]
            if rollout.stated_split is not None
            else []
        )
        if covs:
            checks.append(balance_check(df, t, covs, None, "ATE", permutation_seed=seed))
        else:
            # Without traits, a false "it was random" claim can't be caught (audit A1). Say so.
            checks.append(
                CheckResult(
                    name="balance",
                    status="unavailable",
                    detail="no traits chosen, so a wrong 'random' claim can't be detected",
                )
            )
        checks.append(_placebo_dim(df, q.treatment, placebo_outcome))
    else:
        reasons = [c for c in rollout.selection_on if c in covs]
        few = enough_results(df, q.treatment, q.outcome)
        if few.status == "fail":
            return Verdict(
                label="refused",
                method=choice,
                checks=(few,),
                refusal=Refusal(
                    reason=f"checks failed: {few.name} ({few.detail})",
                    proposed_experiment=propose_experiment(q),
                ),
            )
        res = aipw(
            df,
            t=q.treatment,
            y=q.outcome,
            covariates=covs,
            estimand=choice.estimand,
            seed=seed,
            flexible=True,
            reasons=reasons,
        )
        estimate = _with_seed_spread(res.estimate, df, q, covs, choice.estimand, seed, reasons)
        agree, trees = model_agreement_check(
            df, q.treatment, q.outcome, covs, choice.estimand, seed, estimate
        )
        # The worse of the two views of who had nobody comparable in the other group. When most people got it, the
        # trees call many of them certain by chance, so only the smoother model is asked.
        views = [res.raw_propensity] if t.mean() > MOSTLY else [res.raw_propensity, trees]
        overlap = max(
            (overlap_check(p, t, choice.estimand) for p in views), key=lambda c: c.metric or 0.0
        )
        checks = [
            overlap,
            balance_check(
                df,
                t,
                covs,
                res.propensity,
                choice.estimand,
                design=flexible_design(df, covs).main,
            ),
            placebo_check(df, q.treatment, placebo_outcome, covs, choice.estimand, seed, reasons),
            sensitivity_check(df, q.treatment, q.outcome, covs),
            agree,
        ]

    label = confidence_label(checks)
    if label == "refused":
        failed = [f"{c.name} ({c.detail})" for c in checks if c.status == "fail"]
        refusal = Refusal(
            reason="checks failed: " + "; ".join(failed),
            proposed_experiment=propose_experiment(q),
        )
        # The vetoed estimate is kept for the trace and error analysis; reports must not show it.
        return Verdict(
            label="refused", method=choice, estimate=estimate, checks=tuple(checks), refusal=refusal
        )
    assert np.isfinite(estimate.value)
    return Verdict(label=label, method=choice, estimate=estimate, checks=tuple(checks))
