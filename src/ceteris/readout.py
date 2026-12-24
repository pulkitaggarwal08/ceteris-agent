"""Plain-English readout filled from the Verdict by a fixed template (ADR-002, ADR-007).

No LLM touches these numbers or labels. A later report agent may rephrase, never change them.
"""

from ceteris.schema import CausalQuestion, DataQualityReport, Verdict

CHECK_QUESTIONS = {
    "overlap": "Is like compared with like?",
    "balance": "Do the groups look alike after adjusting?",
    "placebo": "Does it find a fake effect where none can exist?",
    "sensitivity": "Could a hidden factor erase the result?",
    "model_agreement": "Does a more flexible model agree?",
    "outcome_varies": "Is there anything to compare?",
    "enough_results": "Are there enough results to compare?",
    "split_ratio": "Do the group sizes match the stated split?",
    "pre_trend": "Were the groups moving alike before the launch?",
    "group_placebo": "Does the effect stand out from ordinary differences between groups?",
    "parallel_after": "Would they have kept moving alike without the launch?",
}

# What each status means for each check, in plain words. The raw statistic is shown separately.
CHECK_PLAIN = {
    ("overlap", "pass"): "Yes. Almost everyone has comparable people in the other group.",
    ("overlap", "fail"): "No. Too many people have nobody comparable in the other group.",
    ("balance", "pass"): "Yes. After adjusting, the groups match on every measured trait.",
    ("balance", "warn"): "Mostly. One trait still differs a little after adjusting.",
    ("balance", "fail"): "No. At least one trait still differs a lot after adjusting.",
    ("placebo", "pass"): "No. Tested on something measured before the change, it finds nothing.",
    ("placebo", "fail"): (
        "Yes. It finds an 'effect' on something measured before the change, so the "
        "comparison is missing something."
    ),
    ("placebo", "unavailable"): (
        "Not tested: no number measured before the change was chosen for this test ({where})."
    ),
    ("sensitivity", "pass"): (
        "Only one that mattered more than everything you chose to compare on. Ceteris can't see "
        "whether there is one."
    ),
    ("sensitivity", "warn"): (
        "Possibly. A hidden factor as strong as one already measured could erase it."
    ),
    ("model_agreement", "pass"): "Yes. A more flexible model's range overlaps this one.",
    ("outcome_varies", "fail"): (
        "No. The outcome or the change column has the same value for everyone, so no effect can be "
        "measured. Check how the table was built."
    ),
    ("split_ratio", "pass"): "Yes. The group sizes are consistent with the stated split.",
    ("split_ratio", "fail"): (
        "No. The groups are far from the stated split, so the 'random' claim or the table is "
        "wrong: some people may have been filtered out or mislabelled."
    ),
    ("split_ratio", "unavailable"): "Not tested: no split was stated to compare against.",
    ("model_agreement", "fail"): (
        "No. A more flexible model gives a clearly different answer, so one of them is missing a "
        "pattern in who got the change."
    ),
    ("enough_results", "fail"): (
        "No. The smaller group is too small, or the result too rare, to compare fairly."
    ),
    ("pre_trend", "pass"): (
        "No clear change in the gap between the two earlier measurements. This test can miss "
        "small shifts."
    ),
    ("pre_trend", "fail"): (
        "No. The gap between the groups was already changing before the launch, so the "
        "comparison group doesn't show what would have happened."
    ),
    ("pre_trend", "unavailable"): (
        "Not tested: no earlier measurement was chosen to compare the trends before the launch."
    ),
    ("group_placebo", "pass"): (
        "Yes. Pretending each group that didn't get it had launched gives smaller effects than "
        "this."
    ),
    ("group_placebo", "fail"): (
        "No. Groups that never got the change differ from each other by as much as this, so normal "
        "group-to-group drift could explain the result."
    ),
    ("group_placebo", "warn"): (
        "No. Groups that never got the change differ from each other by as much as this."
    ),
    ("group_placebo", "unavailable"): (
        "Not tested: it needs a column naming the launch groups and at least 5 groups that "
        "didn't get it."
    ),
    ("parallel_after", "unavailable"): ("Can't be tested. The answer rests on it."),
}

# Short reasons used in the confidence sentence, so it reads as prose rather than Q&A.
WHY_NOT_HIGH = {
    ("overlap", "fail"): "too many people have nobody comparable in the other group",
    ("balance", "warn"): "one trait still differs a little after adjusting",
    ("balance", "fail"): "a trait still differs a lot after adjusting",
    ("placebo", "fail"): "it found a fake effect on something measured before the change",
    ("placebo", "unavailable"): "the placebo test didn't run ({where})",
    ("sensitivity", "warn"): "a hidden factor as strong as one already measured could erase it",
    ("pre_trend", "unavailable"): "the trends before the launch weren't compared",
    ("parallel_after", "unavailable"): (
        "it assumes both groups would have changed alike without the launch, which can't be tested"
    ),
}

# Random rollouts adjust for nothing, and since ADR-012 balance is judged against chance, so "match
# after adjusting" would be false there. Keyed by (name, status) for the difference-in-means path.
RANDOM_QUESTIONS = {"balance": "Do the groups look as alike as random assignment would make them?"}
RANDOM_PLAIN = {
    ("balance", "pass"): (
        "Yes. The groups differ no more than random assignment usually produces."
    ),
    ("balance", "warn"): (
        "Less than expected. The groups differ more than random assignment usually produces."
    ),
    ("balance", "unavailable"): (
        "Not tested: nothing known from before the launch was chosen, so a split that wasn't "
        "really random can't be noticed."
    ),
    ("balance", "fail"): (
        "No. The groups differ far more than random assignment would produce, so the 'random' "
        "claim is in doubt."
    ),
}
RANDOM_WHY_NOT_HIGH = {
    ("balance", "warn"): "the groups differ more than random assignment usually produces",
    ("balance", "unavailable"): (
        "nothing known from before the launch was chosen, so a split that wasn't really random "
        "can't be noticed"
    ),
}

EXPERIMENTAL_DID = (
    "Experimental method: one real-data test, chosen after an earlier version failed."
)

STATUS_WORDS = {"pass": "Passed", "warn": "Warning", "fail": "Failed", "unavailable": "Not run"}

METHOD_PLAIN = {
    "difference_in_means": (
        "a direct comparison of the two groups (valid because assignment was random)"
    ),
    "aipw": "an adjusted comparison that accounts for the traits you ticked (AIPW, doubly robust)",
    "adjusted_difference_in_differences": (
        "how much more the outcome changed for the group that got it than for comparable people "
        "who didn't, adjusting for the traits you ticked (doubly robust difference-in-differences)"
    ),
    "difference_in_differences": (
        "how much more the outcome changed for the group that got it than for the group that "
        "didn't (difference-in-differences)"
    ),
}


# Checks whose detail quotes the estimate itself (found 12 Nov 2026 while building ADR-019).
SHOWS_ESTIMATE = {"model_agreement"}
HELD_BACK = "(details held back: they quote the estimate Ceteris refused to give)"


def rests_on_line(v: Verdict, q: CausalQuestion) -> str:
    """What the answer depends on, in one line (handoff T3). Replaces the confidence label, which
    read "medium" for right and wrong answers alike."""
    method = v.method.method if v.method else ""
    if method == "difference_in_means":
        return "This answer rests on the change having been assigned at random, as quoted."
    if method in ("difference_in_differences", "adjusted_difference_in_differences"):
        return (
            "This answer rests on the groups that got it and didn't having moved alike without "
            "the launch. " + EXPERIMENTAL_DID
        )
    if method == "aipw":
        named = ", ".join(f"'{c}'" for c in v.method.covariates) or "the traits adjusted for"
        return (
            f"This answer rests on {named} being the only things that both decided who got the "
            f"change and affect '{q.outcome}'."
        )
    return "No answer."


def fmt(x: float, binary: bool) -> str:
    return f"{x * 100:+.1f} percentage points" if binary else f"{x:+,.4g}"


def build_readout(
    v: Verdict,
    q: CausalQuestion,
    binary_outcome: bool,
    labels: dict[str, str] | None = None,
    data: DataQualityReport | None = None,
    where: str = "choose a number measured before the change in step 3",
    explanation: dict[str, list[str]] | None = None,
) -> dict:
    """`where` says how to give the placebo test a pre-change number
    (web step 3, CLI --placebo, or the agent's table).
    `explanation` (ADR-019, refusals only) comes from `refusal.explain_refusal`."""
    labels = labels or {}
    # Dropped rows and excluded columns travel with the shared summary, not only the page.
    data_note = ""
    if data and (data.dropped_reasons or data.excluded_columns):
        data_note = " Data: " + " ".join([*data.dropped_reasons, *data.excluded_columns])
    random = v.method is not None and v.method.method == "difference_in_means"
    plain_for = {**CHECK_PLAIN, **RANDOM_PLAIN} if random else CHECK_PLAIN
    question_for = {**CHECK_QUESTIONS, **RANDOM_QUESTIONS} if random else CHECK_QUESTIONS
    why_for = {**WHY_NOT_HIGH, **RANDOM_WHY_NOT_HIGH} if random else WHY_NOT_HIGH
    refused = v.label == "refused"
    checks = [
        {
            "name": c.name,
            "status": c.status,
            "status_words": STATUS_WORDS[c.status],
            "question": question_for.get(c.name, c.name),
            "plain": plain_for.get((c.name, c.status), "").format(where=where),
            # Audit 15b: a refusal never shows the vetoed estimate, including inside a detail.
            "detail": HELD_BACK if refused and c.name in SHOWS_ESTIMATE else c.detail,
        }
        for c in v.checks
    ]
    title = f"Effect of {q.treatment} on {q.outcome}"
    glossary = [f"{col}: {labels[col]}" for col in (q.treatment, q.outcome) if labels.get(col)]
    if v.label == "refused":
        ex = explanation or {}
        can_say, likely = ex.get("can_say", []), ex.get("likely", [])
        settle = ex.get("settle") or [v.refusal.proposed_experiment]
        summary = f"{title}: no answer. Ceteris refused because {v.refusal.reason}."
        if likely:
            summary += " Most likely: " + " ".join(likely[:2])
        if can_say:
            summary += " What can be said: " + can_say[0]
        summary += f" To settle it: {' '.join(settle)}{data_note}"
        return {
            "can_say": can_say,
            "likely": likely,
            "settle": settle,
            "title": title,
            "glossary": glossary,
            "effect": None,
            "who": "",
            "range": "",
            "body": f"Ceteris refused because {v.refusal.reason}.",
            "next_step": v.refusal.proposed_experiment,
            "rests_on": "",
            "confidence_reason": "",
            "checks": checks,
            "summary_text": summary,
        }
    e = v.estimate
    who = f"For the {q.unit}s who got it" if e.estimand == "ATT" else f"Averaged over all {q.unit}s"
    rng = f"95% range {fmt(e.ci_low, binary_outcome)} to {fmt(e.ci_high, binary_outcome)}"
    body = (
        f"Based on {e.n_treated:,} {q.unit}s who got it and {e.n_control:,} who didn't, "
        f"using {METHOD_PLAIN.get(v.method.method, v.method.method)}."
    )
    if e.ci_low <= 0 <= e.ci_high:
        body += " The range includes zero, so 'no effect' is also consistent with the data."
    if e.seed_low is not None and e.seed_high is not None:
        body += (
            " Re-running with 5 different random splits of the data gave estimates from "
            f"{fmt(e.seed_low, binary_outcome)} to {fmt(e.seed_high, binary_outcome)}."
        )
    weak = [c for c in checks if c["status"] != "pass"]
    # Standing caveats no check can remove (audit finding 11), stated on every answer.
    if v.method.method in ("difference_in_differences", "adjusted_difference_in_differences"):
        caveat = ""  # the rests-on line already states the assumption and the banner (T2, T3)
    elif v.method.method == "aipw":
        caveat = (
            " No check can see a factor that decided who got the change if it is neither in "
            "the data nor named as a driver."
        )
    else:
        caveat = " This relies on the change really having been assigned at random, as quoted."
    rests_on = rests_on_line(v, q)
    if weak:
        reasons = [
            why_for.get((c["name"], c["status"]), c["plain"]).format(where=where) for c in weak
        ]
        reasons = [
            r.rstrip(". ") for r in reasons if r.strip(" .")
        ]  # a check with no wording adds nothing
        why = (
            ("Open doubts: " + "; ".join(reasons) + ".")
            if reasons
            else "Some checks gave a warning or couldn't run; see the checks below."
        )
    else:
        why = "The checks found no problem."
    why += caveat
    summary = (
        f"{title}: {fmt(e.value, binary_outcome)} ({who.lower()}; {rng}). "
        f"{rests_on} {why} {body}{data_note}"
    )
    return {
        "can_say": [],
        "likely": [],
        "settle": [],
        "title": title,
        "glossary": glossary,
        "effect": fmt(e.value, binary_outcome),
        "who": who,
        "range": rng,
        "body": body,
        "next_step": "",
        "rests_on": rests_on,
        "confidence_reason": why,
        "checks": checks,
        "summary_text": summary,
    }
