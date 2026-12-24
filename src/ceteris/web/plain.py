# ruff: noqa: E501  (sentences shown to people)
"""Plain words for the answer screen (ADR-047). The verdict, its numbers and the saved reports are unchanged;
only the sentence a person reads first is translated from the code's wording."""

import re

CHECK_WORDS = {
    "placebo": "it found a change in a number the launch couldn't have affected, so something else is moving the results",
    "balance": "the two groups were too different before the launch to compare fairly",
    "overlap": "some customers who got it have nobody like them among those who didn't",
    "sensitivity": "a small hidden difference between the groups could erase the result",
    "model_agreement": "two ways of comparing the groups gave clearly different answers, so neither can be trusted",
    "enough_results": "too few customers in the smaller group had, or would have had, this result",
    "pre_trend": "the groups were already drifting apart before the launch",
    "group_placebo": "places that never got the launch changed just as much, so this could be ordinary ups and downs",
    "sanity": "the data has a problem that stops a fair comparison",
    "split": "almost everybody was in one group, so there is nothing to compare against",
}


def _cap(s: str) -> str:
    return s[:1].upper() + s[1:] if s else s


def plain_reason(reason: str) -> str:
    """Why the data can't tell, in one plain sentence."""
    r = (reason or "").strip().rstrip(".")
    m = re.match(r"the rollout was driven by (.+?), which (?:is|are) not in the data", r)
    if m:
        what = m.group(1).replace("'", "")
        return (
            f"Customers were chosen by {what}, which isn't in your data, so no comparison is fair."
        )
    if r.startswith("non-random rollout and no pre-treatment"):
        return "Customers weren't split at random, and the data has nothing about them from before the launch to compare like with like."
    if "assigned is unknown" in r:
        return "Nobody has said how people ended up with it, so there is no telling which comparison would be fair."
    if r.startswith("the change was launched on a date to one group, but no traits"):
        return "Some groups got it on a date, and nothing you knew about customers beforehand was ticked. Without that, comparing before and after was badly wrong in one of our three tests on real data."
    if r.startswith("checks failed:"):
        names = re.findall(r"(?:^|; )(?:checks failed: )?([a-z_]+) \(", r)
        words = [CHECK_WORDS[n] for n in names if n in CHECK_WORDS]
        if words:
            return _cap("; and ".join(words)) + "."
        return "A check on the answer failed, so it isn't shown."
    return _cap(r) + "."


def plain_stopped(why: str) -> str:
    """Why no comparison was made, without internal error text."""
    w = re.sub(r"^no analysis:\s*", "", (why or "").strip(), flags=re.I)
    w = re.sub(r"\s*\(last error:.*$", "", w, flags=re.S).rstrip(". ")
    if "everybody" in w or "no comparison group" in w:
        return "Everybody in the data got the change, so there is no one to compare against."
    if re.match(r"could not find the launch", w):
        return "It couldn't find the launch in your notes. Name the feature and roughly when it launched, and ask again."
    if re.match(r"could not (settle|work out) how", w) or "rollout" in w:
        return "It couldn't find anything saying how customers got the change. Add a note that says so (a random test, chosen customers, or some markets first) and ask again."
    if re.match(r"could not (define|build) the", w) or "table" in w:
        return "It couldn't put together a fair table to compare. Check that your data has a list of who got the feature."
    if w.startswith("the pipeline failed"):
        return "Something went wrong while computing the answer. Try again; if it repeats, the data may have a problem."
    return _cap(w) + "." if w else "It stopped before comparing anything."


def plain_who(estimand: str | None, unit: str) -> str:
    return f"Among {unit}s who got it" if estimand == "ATT" else "On average"


def plain_feature(name: str) -> str:
    return (name or "the change").replace("_", " ")


def plain_range(text: str) -> str:
    """'95% range +1.4 percentage points to +4.1 percentage points' -> 'Most likely between +1.4 and +4.1 points.'"""
    m = re.match(r"95% range (.+?) to (.+)$", (text or "").strip())
    if not m:
        return (text or "").replace("percentage points", "points")
    lo, hi = (
        m.group(1).replace(" percentage points", ""),
        m.group(2).replace("percentage points", "points"),
    )
    return f"Most likely between {lo} and {hi}."


def plain_doubts(text: str, rests_on: str = "") -> str:
    """Open doubts in plain words, without repeating what the answer rests on."""
    t = (text or "").replace("Open doubts: ", "Worth knowing: ")
    t = t.replace("the placebo test didn't run", "one of the checks couldn't run")
    t = re.sub(r"\s*This relies on [^.]*\.", "", t) if rests_on else t
    return t.strip()


def plain_overlap(text: str) -> str:
    """Another launch that reached the same people, in plain words."""
    t = text.strip("- ")
    m = re.match(r"'(.+?)' started (\d+) days apart and reached (\S+) of the units", t)
    if not m:
        return t
    gap = int(m.group(2))
    when = "on the same day" if gap == 0 else f"{gap} day{'s' if gap != 1 else ''} apart"
    return f"{plain_feature(m.group(1))} started {when} and reached {m.group(3)} of the same customers. Its effect could be mistaken for this one's."


def plain_settle(text: str) -> str:
    """The next test in plain words. The size, length and smallest change are the code's own."""
    m = re.match(
        r"Run a randomised 50/50 holdout among (.+?) eligible for the change: about ([\d,]+) per group .*? for (\d+ weeks?) would detect an effect of \+?([\d.]+)( percentage points)? on '.+?' \(.*?\)\.(.*)$",
        text or "",
    )
    if not m or (m.group(6).strip() and not m.group(5)):  # never drop a caveat it can't put plainly
        return text
    return (
        f"Give it to a random half of the {m.group(1)} who could get it and hold back the other half: about {m.group(2)} "
        f"in each, for {m.group(3)}. Compare the two halves. That would show a difference of about {float(m.group(4)) * (1 if m.group(5) else 100):.1f} "
        f"or more per 100.{m.group(6).replace('percentage points', 'per 100') if m.group(5) else ''}"
    )
