# ruff: noqa: E501  (plain-words messages shown to visitors)
"""Check your own launch: one CSV and a few plain questions, no AI, nothing stored (ADR-057, ADR-058).

The file arrives in the request, is analysed in memory and is gone when the answer is sent. It is never written to
disk, logged or sent to an AI. The answer is computed by the same `orchestrator.ask` the terminal uses; the visitor
fills in the checkpoints, so no model is ever called.
"""

from __future__ import annotations

import math
import re
from datetime import date
from typing import Literal

import numpy as np
import pandas as pd
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from ceteris.agents.data import DROP_ROWS_HINT, guess_yes, prepare, profile
from ceteris.orchestrator import AskError, AskInputs, ask
from ceteris.schema import CausalQuestion, Evidence, RolloutStory
from ceteris.trace import Trace
from ceteris.web import dated
from ceteris.web.check_api import MAX_BYTES
from ceteris.web.limits import CheckError
from ceteris.web.plain import plain_doubts, plain_feature, plain_reason, plain_settle
from ceteris.web.reading import Shape, read_table, refuse_repeated_people

# Sized for the free server: 512 MB, of which the site itself uses about 220.
MAX_ROWS = 50_000
MAX_COLUMNS = 60
MAX_TRAITS = 15
MAX_CELLS = 1_400_000  # rows x columns compared, one per category: adds about 110 MB at most (measured 24 Dec)
SHAPE = Shape(bytes=MAX_BYTES, rows=MAX_ROWS, columns=MAX_COLUMNS)
DIFFERENT = 0.1  # a standardised gap between the groups worth telling a person about
SHOWS_UP = 1.43  # x the half-width: a real difference this big would be seen about 4 times in 5

HOW = {
    "randomized": "A random test decided who got it",
    "opt_in": "People chose it themselves",
    "targeted": "Someone picked who got it",
    "staggered": "It launched to some groups on a date",
    "unknown": "Not known",
}


Name = Field(default="", max_length=300)


class Answers(BaseModel):
    """What the visitor answered on the page."""

    model_config = ConfigDict(extra="forbid")

    how: Literal["randomized", "opt_in", "targeted", "staggered", "unknown", "everybody"]
    change: str = Name
    result: str = Name
    got_it: str | None = Field(None, max_length=300)
    decided_by: list[str] = Field(default=[], max_length=MAX_TRAITS)
    decided_by_other: str = Name  # something that isn't in the file: leads to a refusal
    traits: list[str] = Field(default=[], max_length=MAX_TRAITS)
    known_before: bool = False
    before: str = Name  # the result measured before a dated launch
    before_that: str = Name
    group: str = Name
    test_on: str = Name  # a number the launch couldn't have moved
    drop_rows: bool = False
    # a launch everybody got (ADR-058)
    when: str = Name  # the date column
    number: str = Name  # the column to follow, or dated.COUNT_ROWS
    launched: date | None = None
    compare: str = Name  # a number the launch couldn't have touched
    happened: str = Name  # what else changed around then


def open_file(body: bytes) -> dict:
    """What the page needs to ask its questions, once the file is chosen."""
    t = read_table(body, SHAPE)
    return columns(t.df) | {"notes": t.notes, "dates": dated.date_columns(t.df)}


def answer(head: bytes, csv: bytes) -> dict:
    """The run request: the answers as one line of JSON, then the CSV exactly as it was chosen."""
    try:
        a = Answers.model_validate_json(head)
    except ValidationError as e:
        raise CheckError(
            "Some answers are missing. Check each step and try again.", "answers"
        ) from e
    t = read_table(csv, SHAPE)
    if a.how == "everybody":
        if not (a.when and a.number and a.launched):
            raise CheckError("Choose the date column, the number and the launch date.", "answers")
        out = dated.run(t.df, a.when, a.number, a.launched, a.compare, a.happened)
        out["report"] = dated.report(out, a.launched)
    else:
        if not (a.change and a.result):
            raise CheckError("Choose who got the launch and the result you care about.", "answers")
        refuse_repeated_people(t.df)
        out = run(t.df, a)
    return out | {"how": a.how, "notes": t.notes}


def columns(df: pd.DataFrame) -> dict:
    """What the page needs to ask its questions. The values of a two-value column are shown to the visitor only."""
    out = []
    for p in profile(df):
        s = df[p.name].dropna()
        item = {"name": p.name, "number": p.type in ("integer", "number"), "missing": p.missing,
                "two_values": p.distinct == 2, "usable": p.unusable_reason is None,
                "why_not": p.unusable_reason or ""}  # fmt: skip
        if p.distinct == 2:
            vals = list(pd.unique(s))
            guess = guess_yes(vals)
            item["values"] = sorted(str(v) for v in vals)
            item["got_it_guess"] = None if guess is None else str(guess)
        out.append(item)
    return {"rows": len(df), "columns": out}


class _Visitor:
    """The pipeline's checkpoints, answered from the page."""

    def __init__(self, story: RolloutStory):
        self.story = story

    def question(self, draft, error, columns):
        return draft.question

    def rollout(self, draft, error):
        return self.story

    def covariates(self, proposed, roles, candidates):  # not reached: the traits are preset
        return proposed, True


def _unit(df: pd.DataFrame) -> str:
    ids = [c[:-3] for c in df.columns if c.lower().endswith("_id") and len(c) > 3]
    return ids[0].replace("_", " ") if len(ids) == 1 else "customer"


def _too_wide(df: pd.DataFrame, traits: list[str]) -> bool:
    width = 0
    for t in traits:
        width += 1 if pd.api.types.is_numeric_dtype(df[t]) else min(df[t].nunique(), 20)
    return width * len(df) > MAX_CELLS


def _doubts(text: str, rests_on: str, said_already: bool) -> str:
    t = plain_doubts(text, rests_on)
    t = t.replace(
        "one of the checks couldn't run (choose one under step 3)",
        "one check didn't run. To test for a false alarm, add a number from before the launch at the end of step 3",
    )
    t = re.sub(r";?\s*it assumes both groups would have changed alike[^.;]*", "", t).strip()
    t = re.sub(
        r"Not tested: it needs a column naming the launch groups[^.;]*",
        "one check didn't run. If your file names the groups, such as the city, choose that column, so Ceteris can see how far groups like these drift apart by themselves",
        t,
    )
    t = "" if t in ("Worth knowing:", "Worth knowing:.") else t
    return t.replace(
        "No check can see a factor that decided who got the change if it is neither in the data nor named as a driver.",
        ""
        if said_already
        else "If something else decided who got it and you didn't name it, this number could be wrong and no check would notice.",
    ).strip()


def _as_they_are(df: pd.DataFrame, a: Answers, traits: list[str]) -> tuple[float, str]:
    """What comparing the two groups as they are would have said, on the same rows as the answer; and the trait they
    differed on most, or "" if they were alike."""
    prep = prepare(df, a.change, a.result, traits, a.decided_by, a.test_on or None,
                   "drop_rows" if a.drop_rows else "refuse", treated_value=a.got_it or None).df  # fmt: skip
    got = prep[a.change] == 1
    means = prep.groupby(a.change)[a.result].mean()
    worst, name = DIFFERENT, ""
    for t in traits:
        x = pd.get_dummies(prep[[t]], dtype=float)
        g1, g0 = x[got], x[~got]
        sd = np.sqrt((g1.var(ddof=0) + g0.var(ddof=0)) / 2).replace(0, np.nan)
        gap = float(((g1.mean() - g0.mean()).abs() / sd).max())
        if gap > worst:
            worst, name = gap, t
    return float(means[1] - means[0]), name


def _rests_on(said: str, a: Answers, traits: list[str], needs_driver: bool) -> str:
    """The method's own sentence is hard going for picked, chosen and dated launches; this says the same plainly."""
    if a.how == "staggered":
        return (
            "This is right only if both groups would have changed by the same amount without the launch, and nobody can "
            "test that. The method is experimental: it was chosen after an earlier version failed a test on real data."
        )
    if not needs_driver or not traits:
        return said
    names = [plain_feature(t) for t in traits]
    these = names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]
    return (
        f"This is right only if you named everything that mattered. It compares customers who were alike on {these}. If "
        f"anything else both decided who got the launch and affects {plain_feature(a.result)}, the number is off and no check would notice."
    )


def _number(x: float, half: float, binary: bool) -> str:
    """With a sign, and no more digits than the range supports: two in its half-width."""
    if binary:
        return f"{x * 100:+.1f} points"
    places = min(6, max(0, 1 - math.floor(math.log10(half)))) if half > 0 else 2
    return f"{x:+,.{places}f}"


def _short(number: str) -> str:
    """'0.6328' -> '0.63', '1,234.5' -> '1,234'."""
    x = float(number.rstrip(".").replace(",", ""))
    return f"{x:,.0f}" if x >= 100 else f"{x:.2g}"


def _can_say(lines: list[str]) -> list[str]:
    """What a refusal can still say here: how small a difference this many people could ever show. The rest (hidden
    factors, which checks passed) is in the report."""
    out = []
    for t in lines:
        m = re.search(
            r"The data has ([\d,]+) .*? and ([\d,]+) who didn't.*?about \+?([\d.,]+)( percentage points)? or more",
            t,
        )
        if m:
            size = m.group(3) + " points" if m.group(4) else _short(m.group(3))
            out.append(
                f"{m.group(1)} people got it and {m.group(2)} didn't. Even with a random split, that many could only have shown a difference of about {size} or more."
            )
    return out


def _settle(text: str, result: str) -> str:
    if text.startswith("Link the launch PR"):
        return "Ask whoever launched it who got it and why, then run this again."
    m = re.match(
        r"Run a randomised 50/50 holdout among (.+?) eligible for the change: about ([\d,]+) per group .*? for (\d+ weeks?) would detect an effect of \+?([\d.,]+)( percentage points)? on ",
        text,
    )
    if not m:
        return plain_settle(text)
    size = m.group(4) + " points" if m.group(5) else _short(m.group(4))
    return f"Next time, give it to a random half of the {m.group(1)} who could get it and hold the other half back: about {m.group(2)} in each, for {m.group(3)}. That would show a difference in {result} of about {size} or more."


def _headline(result: str, value: float, low: float, high: float, effect: str) -> str:
    if low <= 0 <= high:
        return f"No clear effect. The difference in {result} is small enough to be ordinary ups and downs."
    size = effect.lstrip("+-")
    return f"The launch {'raised' if value > 0 else 'lowered'} {result} by {size}."


def run(df: pd.DataFrame, a: Answers) -> dict:
    """The answer the page shows, or a CheckError saying what to fix."""
    dated = a.how == "staggered"
    needs_driver = a.how in ("opt_in", "targeted")
    names = [a.change, a.result, *(a.decided_by if needs_driver else []), *a.traits,
             *([a.before, a.before_that, a.group] if dated else []), a.test_on]  # fmt: skip
    for n in names:
        if n and n not in df.columns:
            raise CheckError(
                f"'{n}' isn't a column in this file. Choose the file again.", "wrong_file"
            )
    other = a.decided_by_other.strip() if needs_driver else ""
    drivers = [*a.decided_by, *([other] if other else [])] if needs_driver else []
    if dated and not (a.before and a.before_that):
        raise CheckError(
            "A launch on a date needs the same result measured twice before the launch, to see whether the groups were already moving apart.",
            "needs_earlier",
        )
    traits = (
        []
        if a.how == "unknown"
        else list(dict.fromkeys([*(a.decided_by if needs_driver else []), *a.traits]))
    )
    traits = [
        t
        for t in traits
        if t not in (a.change, a.result, a.before, a.before_that, a.group, a.test_on)
    ]
    if len(traits) > MAX_TRAITS:
        raise CheckError(f"Choose at most {MAX_TRAITS} traits.", "too_many_traits")
    if traits and not a.known_before:
        raise CheckError(
            "Confirm that every trait you chose was known before the launch. Anything the launch could have changed would spoil the answer.",
            "not_confirmed",
        )
    if _too_wide(df, traits):
        raise CheckError(
            "That is too much for the web version. Choose fewer traits or a smaller random sample.",
            "too_much",
        )
    try:
        q = CausalQuestion(
            treatment=a.change, outcome=a.result, unit=_unit(df), estimand="ATT",
            baseline=a.before if dated else "", pre_baseline=a.before_that if dated else "",
            group=a.group if dated else "",
        )  # fmt: skip
    except ValidationError as e:
        raise CheckError(
            "The launch, the result and the earlier results must all be different columns.",
            "same_column",
        ) from e
    story = RolloutStory(
        assignment_type=a.how,
        evidence=() if a.how == "unknown" else (
            Evidence(source="text", url_or_path="answered on the page", quote=HOW[a.how]),),
        selection_on=tuple(drivers),
    )  # fmt: skip
    inputs = AskInputs(
        question=f"Did {a.change} change {a.result}?", df=df, preset_question=q, preset_covariates=traits,
        placebo=a.test_on or None, placebo_where="choose one under step 3", missing="drop_rows" if a.drop_rows else "refuse",
        llm_report=False, data_name="your file", treated_value=a.got_it or None,
    )  # fmt: skip
    try:
        res = ask(inputs, None, _Visitor(story), Trace())  # type: ignore[arg-type]  # no model: every AI step is preset
    except (AskError, ValueError) as e:
        raise CheckError(str(e), "not_usable") from e
    if res.verdict is None:
        empty = DROP_ROWS_HINT in res.error
        raise CheckError(res.error, "empty_cells" if empty else "not_usable", can_drop_rows=empty)
    v, ro = res.verdict, res.readout or {}
    checks = [{"question": c["question"], "status": c["status"], "words": c["status_words"], "plain": c["plain"]} for c in ro["checks"]]  # fmt: skip
    base = {"checks": checks, "report": res.markdown}
    if v.label == "refused":
        return base | {
            "kind": "refused",
            "headline": "Your data can't tell.",
            "why": plain_reason(v.refusal.reason),
            "can_say": _can_say(ro["can_say"]),
            "settle": [_settle(x, plain_feature(a.result)) for x in ro["settle"]],
        }
    e = v.estimate
    clear = not e.ci_low <= 0 <= e.ci_high
    binary = "percentage points" in ro["effect"]
    half = (e.ci_high - e.ci_low) / 2
    said, differed = _as_they_are(df, a, traits) if needs_driver else (None, "")
    effect, low, high = (_number(x, half, binary) for x in (e.value, e.ci_low, e.ci_high))
    return base | {
        "kind": "answer" if clear else "unclear",
        "headline": _headline(plain_feature(a.result), e.value, e.ci_low, e.ci_high, effect),
        "effect": effect,
        "range": f"Most likely between {low.removesuffix(' points')} and {high}.",
        "who": f"Compared {e.n_treated:,} {q.unit}s who got it with {e.n_control:,} who didn't.",
        "rests_on": _rests_on(ro["rests_on"], a, traits, needs_driver),
        "plain_comparison": "" if said is None else _number(said, half, binary),
        "differed_on": plain_feature(differed) if differed else "",
        "smallest": "" if clear else _number(SHOWS_UP * half, half, binary).lstrip("+"),
        "settle": [] if clear else ["More customers in both groups, or a longer window for the result."],
        "doubts": _doubts(ro["confidence_reason"], ro["rests_on"], said_already=needs_driver and bool(traits)),
    }  # fmt: skip
