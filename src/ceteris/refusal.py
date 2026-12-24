# ruff: noqa: E501  (user-facing sentences)
"""Better refusals (ADR-019): what CAN be said, the likely explanations, and what would settle it.

A refusal used to be "can't tell" plus a generic experiment. This builds three lists from facts the
run already has: the checks, the rollout story, the readiness report. Fixed templates, no LLM.

Rule (audit 15b): the vetoed estimate is NEVER shown, not its value, its range or its sign. The
sensitivity statement uses only the robustness value, which says how strong a hidden factor would
need to be, not what the estimate was.
"""

from __future__ import annotations

from collections.abc import Sequence

from ceteris.readiness import POWER_MULT, Readiness, fmt_effect, n_per_group_for
from ceteris.schema import CausalQuestion, RolloutStory, Verdict

LIKELY_FROM_CHECK = {
    "overlap": (
        "The change went almost only to certain kinds of people, so many who got it have nobody "
        "comparable who didn't (overlap check failed)."
    ),
    "balance": (
        "Even after adjusting, the two groups still differ a lot on a measured trait, so the "
        "adjustment couldn't make them comparable (balance check failed)."
    ),
    "placebo": (
        "The groups already differed on a number measured before the change, which points to "
        "something that decided who got it and isn't in the data (placebo check failed)."
    ),
    "model_agreement": (
        "Two ways of adjusting gave clearly different answers, so who got the change depends on the "
        "traits in a way one of them misses (model agreement check failed)."
    ),
    "enough_results": (
        "Too few people in the smaller group would have had this result for a fair comparison "
        "(enough results check failed)."
    ),
    "pre_trend": (
        "The groups were already drifting apart before the launch, so the comparison group "
        "doesn't show what would have happened (pre-trend check failed)."
    ),
}

SETTLE_FROM_CHECK = {
    "overlap": (
        "Narrow the question to people who could plausibly have got either version (for example "
        "one plan or one region where both groups exist), or run the randomised test below."
    ),
    "balance": "Add the traits that decided who got the change, measured before it, and rerun.",
    "placebo": (
        "Find what decided who got the change (the launch PR, ticket or flag rule) and add that "
        "trait as a column, measured before the change."
    ),
    "model_agreement": (
        "Add a column that says directly who was eligible, or narrow the question to one kind of "
        "customer, and rerun."
    ),
    "enough_results": (
        "Wait until more people have got the change, or use a result that happens more often, such "
        "as a visit instead of an order."
    ),
    "pre_trend": (
        "Choose a comparison group that moved like the launched group before the launch (another "
        "region or platform), or run the randomised test below."
    ),
}


def holdout_plan(
    q: CausalQuestion,
    readiness: Readiness,
    claimed_relative: float | None = None,
    weeks: int = 4,
) -> str:
    """Handoff T8: the smallest randomised holdout that would settle the question, in people and weeks.

    Target effect: the relative change someone claimed (for example a dashboard's +18%), converted to the
    outcome's units; otherwise the smallest effect a 50/50 split of the people in this data could detect."""
    sd, mean = readiness.sd, readiness.mean
    n = (readiness.n_treated or 0) + (readiness.n_control or 0)
    if not sd or not n:
        return ""
    even = POWER_MULT * sd * (4 / n) ** 0.5  # detectable with everyone here split 50/50
    if claimed_relative and mean:
        target, why = abs(claimed_relative * mean), f"the claimed {claimed_relative:+.0%}"
    else:
        target, why = even, "the smallest effect a 50/50 split of these people could detect"
    per = n_per_group_for(target, sd)
    text = (
        f"Run a randomised 50/50 holdout among {q.unit}s eligible for the change: about {per:,} per group "
        f"({2 * per:,} in total) for {weeks} weeks would detect an effect of "
        f"{fmt_effect(target, readiness.binary_outcome)} on '{q.outcome}' ({why}; 80% power, 5% level)."
    )
    if 2 * per > n:
        text += (
            f" This data has {n:,} {q.unit}s, enough only for effects of about "
            f"{fmt_effect(even, readiness.binary_outcome)} or more."
        )
    return text


def _plain_list(xs: Sequence[str]) -> str:
    xs = [f"'{x}'" for x in xs]
    return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " and " + xs[-1]


def explain_refusal(
    v: Verdict,
    q: CausalQuestion,
    story: RolloutStory | None = None,
    readiness: Readiness | None = None,
    columns: Sequence[str] = (),
    named_drivers: Sequence[str] = (),
    ambiguities: Sequence[str] = (),
    claimed_relative: float | None = None,
) -> dict[str, list[str]]:
    """`named_drivers`: every factor the rollout story or notes named (before column matching)."""
    can_say: list[str] = []
    likely: list[str] = []
    settle: list[str] = []
    failed = [c for c in v.checks if c.status == "fail"]
    passed = [c for c in v.checks if c.status == "pass"]

    # --- What can still be said ---
    sens = next((c for c in v.checks if c.name == "sensitivity" and c.metric is not None), None)
    if sens is not None:
        msg = (
            f"How strong a hidden factor would need to be: one explaining at least "
            f"{sens.metric:.1%} of the remaining differences in both who got the change and "
            f"'{q.outcome}' would be enough to erase the estimate Ceteris held back. "
        )
        msg += (
            "A measured trait is already about that strong, so such a factor is plausible."
            if sens.status == "warn"
            else "No measured trait is that strong, so it would have to matter more than "
            "anything in the data."
        )
        msg += " This is about hidden factors only; it doesn't undo the failed check."
        can_say.append(msg)
    if passed:
        can_say.append(
            "Checks that did pass: " + ", ".join(c.name.replace("_", " ") for c in passed) + "."
        )
    if readiness is not None and readiness.mde is not None:
        n = (readiness.n_treated or 0) + (readiness.n_control or 0)
        can_say.append(
            f"The data has {readiness.n_treated:,} people who got the change and "
            f"{readiness.n_control:,} who didn't. If they had been split at random, a difference "
            f"of about {fmt_effect(readiness.mde, readiness.binary_outcome)} or more in "
            f"'{q.outcome}' would have been detectable. Smaller effects can't be ruled in or out "
            f"from {n:,} people even with a perfect design."
        )

    # --- Most likely explanations ---
    lower = {c.lower() for c in columns}
    drivers = list(dict.fromkeys([*(story.selection_on if story else ()), *named_drivers]))
    missing = [d for d in drivers if columns and d.lower() not in lower]
    if missing:
        likely.append(
            f"The rollout story says {_plain_list(missing)} decided who got the change, and the "
            "data doesn't measure it, so the two groups may differ in it in ways no adjustment "
            "can see."
        )
    likely += [LIKELY_FROM_CHECK[c.name] for c in failed if c.name in LIKELY_FROM_CHECK]
    if story is not None:
        if story.assignment_type == "unknown":
            likely.append(
                "Nothing read says how people were chosen for the change, so no method can be "
                "justified."
            )
        for e in story.evidence[:2]:
            if story.assignment_type in ("opt_in", "targeted", "staggered"):
                likely.append(f'The rollout notes say: "{e.quote}" ({e.url_or_path}).')
        if story.eligibility:
            likely.append(f"Eligibility in the rollout story: {story.eligibility}")
    likely += [f"Unclear in the notes: {a}" for a in ambiguities[:3]]
    if not likely:
        likely.append(v.refusal.reason[0].upper() + v.refusal.reason[1:] + ".")

    # --- What would settle it ---
    if missing:
        settle.append(
            f"Export {_plain_list(missing)}, measured before the change, as a column and rerun."
        )
    if story is not None and story.assignment_type == "unknown":
        settle.append("Link the launch PR, ticket or feature-flag rule that says who got it.")
    if story is not None and story.assignment_type == "staggered" and not q.baseline:
        settle.append(f"Add '{q.outcome}' measured before the launch as a column (a baseline).")
    settle += [SETTLE_FROM_CHECK[c.name] for c in failed if c.name in SETTLE_FROM_CHECK]
    plan = holdout_plan(q, readiness, claimed_relative) if readiness is not None else ""
    if plan:
        settle.append(plan)
    elif v.refusal and v.refusal.proposed_experiment:
        settle.append(v.refusal.proposed_experiment)
    return {"can_say": can_say, "likely": list(dict.fromkeys(likely)), "settle": settle}
