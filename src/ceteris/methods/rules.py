"""Method choice by a fixed rule table (ADR-003) and the confidence label (a pure function).

The LLM never chooses the method; it may only explain the rule that fired.
"""

from collections.abc import Sequence

from ceteris.schema import (
    CausalQuestion,
    CheckResult,
    ConfidenceLabel,
    MethodChoice,
    Refusal,
    RolloutStory,
)


def propose_experiment(q: CausalQuestion) -> str:
    return (
        f"Run a randomised rollout: give '{q.treatment}' to a random 50% of eligible {q.unit}s, "
        f"hold out the rest, and compare '{q.outcome}' over the same window."
    )


# ADR-013 results: plain difference-in-differences was a confident miss on 1 of 3 real tests
# (LaLonde CPS), so the product refuses it. The eval can still run it (`experimental=True`).
DID_GATE_REASON = (
    "the change was launched on a date to one group, but no traits measured before the launch "
    "were ticked. The unadjusted before/after comparison gave a confidently wrong answer on one "
    "of Ceteris's three real-data tests, so it needs at least one such trait (age, plan, past "
    "activity) to compare like with like"
)


# ADR-014: the adjusted (doubly robust) version, switched on only if its pre-registered eval passes.
ADJUSTED_DID_ENABLED = True  # ADR-014 eval passed its pre-registered rule (12 Nov)


def choose_method(
    q: CausalQuestion,
    rollout: RolloutStory,
    covariates: Sequence[str],
    experimental: bool = False,
) -> MethodChoice | Refusal:
    kind = rollout.assignment_type
    if kind == "randomized":
        # Under randomisation ATT = ATE, so difference in means answers either question.
        return MethodChoice(
            method="difference_in_means",
            estimand="ATE",
            covariates=tuple(covariates),
            reason="assignment was randomised, so a simple comparison of groups is unbiased",
        )
    if kind in ("opt_in", "targeted"):
        missing = [d for d in rollout.selection_on if d not in covariates]
        if missing:
            return Refusal(
                reason=(
                    f"the rollout was driven by {', '.join(repr(m) for m in missing)}, which "
                    f"{'is' if len(missing) == 1 else 'are'} not in the data, so no adjustment "
                    "can remove that bias"
                ),
                proposed_experiment=propose_experiment(q),
            )
        if not rollout.selection_on:
            # ADR-053: with no stated reason, the 12 Nov blind test was confidently wrong in 64 of
            # 120 runs. Ask for the reason instead of guessing.
            who = "people chose it themselves" if kind == "opt_in" else "someone picked who got it"
            return Refusal(
                reason=(
                    f"{who}, and nothing says what decided it. Without that, Ceteris can't tell "
                    "the change's effect apart from the kind of people who got it. Say what decided "
                    "who got it (for example heavy users, a plan, a region); if it is a column in "
                    "the data, Ceteris adjusts for it"
                ),
                proposed_experiment=propose_experiment(q),
            )
        if not covariates:
            return Refusal(
                reason="non-random rollout and no pre-treatment covariates to adjust for",
                proposed_experiment=propose_experiment(q),
            )
        return MethodChoice(
            method="aipw",
            estimand=q.estimand,
            covariates=tuple(covariates),
            reason=f"{kind.replace('_', '-')} rollout; adjusting for pre-treatment covariates",
        )
    if kind == "staggered" and q.baseline and not q.pre_baseline:
        return Refusal(
            reason=(
                "the change was launched on a date to one group, and a fair before/after "
                "comparison needs an earlier measurement too (a pre-baseline), to check the groups "
                "were moving alike before the launch; none was given"
            ),
            proposed_experiment=propose_experiment(q),
        )
    if kind == "staggered":
        if q.baseline and covariates and (experimental or ADJUSTED_DID_ENABLED):
            return MethodChoice(
                method="adjusted_difference_in_differences",
                estimand="ATT",
                covariates=tuple(covariates),
                reason=(
                    "launched on a date to one group with a comparison group that never got it; "
                    f"comparing how '{q.outcome}' changed from '{q.baseline}' in each group, "
                    "adjusting for traits measured before the launch"
                ),
            )
        if q.baseline and not experimental:
            why = DID_GATE_REASON
        elif q.baseline:
            return MethodChoice(
                method="difference_in_differences",
                estimand="ATT",
                reason=(
                    "launched on a date to one group with a comparison group that never got it; "
                    f"comparing how '{q.outcome}' changed from '{q.baseline}' in each group"
                ),
            )
        else:
            why = (
                "the change was launched on a date to one group, which needs the same outcome "
                "measured before the launch (a baseline column) to compare how each group "
                "changed; none given"
            )
    else:
        why = "how units were assigned is unknown, so no method can be justified"
    return Refusal(reason=why, proposed_experiment=propose_experiment(q))


def confidence_label(checks: Sequence[CheckResult]) -> ConfidenceLabel:
    statuses = {c.status for c in checks}
    if "fail" in statuses:
        return "refused"
    if statuses == {"pass"}:
        return "high"
    return "medium"  # any warn/unavailable, or no checks at all
