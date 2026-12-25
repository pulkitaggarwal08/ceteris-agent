# ruff: noqa: E501  (plain-words messages shown to visitors)
"""Check your own launch: one CSV and a few plain questions, no AI, nothing stored (ADR-057, ADR-058).

The file arrives in the request, is analysed in memory and is gone when the answer is sent. It is never written to
disk, logged or sent to an AI. The answer is computed by the same `orchestrator.ask` the terminal uses; the visitor
fills in the checkpoints, so no model is ever called.
"""

from __future__ import annotations

import math
import re
import warnings
from datetime import date
from typing import Literal

import numpy as np
import pandas as pd
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from ceteris.agents.data import DROP_ROWS_HINT, DataError, guess_yes, prepare, profile
from ceteris.checks.groups import MIN_PLACEBO_GROUPS
from ceteris.methods._common import FEW, MOST_PAIRS, ROWS_PER_PAIR
from ceteris.methods.adjustment import LEAVES
from ceteris.methods.before_after import SHOWS_UP
from ceteris.orchestrator import AskError, AskInputs, ask
from ceteris.schema import CausalQuestion, Evidence, RolloutStory
from ceteris.trace import Trace
from ceteris.web import choices, dated, report
from ceteris.web.check_api import MAX_BYTES
from ceteris.web.limits import HUGE, CheckError
from ceteris.web.plain import plain_doubts, plain_feature, plain_reason, plain_settle
from ceteris.web.reading import Shape, read_table, refuse_repeated_people

# Sized for the free server: 512 MB, of which the site itself uses about 220.
MAX_ROWS = 50_000
MAX_COLUMNS = 60
MAX_TRAITS = 15
MAX_CELLS = 1_500_000  # rows x columns compared, one per category: adds about 110 MB at most (measured 24 Dec)
MAX_CELLS_LEARNED = 3_500_000  # the same with the learned rules and pairs (ADR-063): peaks at 350 MB in all (25 Dec)
SHAPE = Shape(bytes=MAX_BYTES, rows=MAX_ROWS, columns=MAX_COLUMNS)
DIFFERENT = 0.1  # a standardised gap between the groups worth telling a person about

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
    didnt: str = Name  # only when the column has more than two kinds of value, blanks included
    result_yes: str = Name  # for a result in words: the one that counts
    decided_by: list[str] = Field(default=[], max_length=MAX_TRAITS)
    decided_by_other: str = Name  # something that isn't in the file: leads to a refusal
    traits: list[str] = Field(default=[], max_length=MAX_TRAITS)
    known_before: bool = False
    before: str = Name  # the result measured before a dated launch
    before_that: str = Name
    group: str = Name
    test_on: str = Name  # a number the launch couldn't have moved
    drop_rows: bool = False
    blank_result: Literal["", "zero", "leave_out"] = ""  # what a blank in the result means
    # a launch everybody got (ADR-058)
    when: str = Name  # the date column
    number: str = Name  # the column to follow, or dated.COUNT_ROWS
    launched: date | None = None
    compare: str = Name  # a number the launch couldn't have touched
    happened: str = Name  # what else changed around then
    # one row per customer, each getting it or not on their own; or what else a row is (ADR-063)
    each: Literal["own", "repeats", "together"] = "own"
    finished: bool | None = None  # whether the last day or week in the file is over


def open_file(body: bytes) -> dict:
    """What the page needs to ask its questions, once the file is chosen."""
    t = read_table(body, SHAPE)
    dates, unclear = dated.date_columns(t.df)
    notes = [*t.notes, *unclear, *_status_note(t.df)]
    return columns(t.df) | {"notes": notes, "dates": dates}


STATUS = re.compile(r"(?:^|[ _.-])(?:status|state)$", re.I)
NOT_DONE = re.compile(
    r"fail|refund|cancel|void|declin|disput|charge.?back|incomplete|uncaptured|^test$", re.I
)


def _status_note(df: pd.DataFrame) -> list[str]:
    """A payments export holds failed and refunded rows too. Nothing is dropped, so say so before they are counted."""
    for c in df.columns:
        if STATUS.search(c) and df[c].nunique() <= choices.MOST_VALUES:
            bad = [str(v) for v in df[c].dropna().unique() if NOT_DONE.search(str(v))]
            if bad and len(bad) < df[c].nunique():
                return [
                    f"'{c}' has rows marked {' and '.join(bad[:3])}. Every row is counted, so remove the ones that shouldn't be, unless '{c}' is your result."
                ]
    return []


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
        if a.finished is None:
            raise CheckError(
                "Say whether the last day or week in the file was over when you exported it.",
                "answers",
            )
        out = dated.run(
            t.df, a.when, a.number, a.launched, a.compare, a.happened, t.percent, a.finished
        )
        out["notes"] = t.notes + out["notes"]
        out["report"] = report.page(
            out,
            [
                f"Launch date: {a.launched:%-d %B %Y}.",
                f"Number: {'rows in each day' if a.number == dated.COUNT_ROWS else a.number}. Dates: {a.when}.",
                *([f"Compared with: {a.compare}."] if a.compare else []),
            ],
            "The log ratio of the mean of the whole weeks after the launch to the mean of as many weeks before it, compared with the same ratio at every earlier date in the file (ADR-058).",
            [],
        )
    else:
        if not (a.change and a.result):
            raise CheckError("Choose who got the launch and the result you care about.", "answers")
        for n in (a.change, a.result):
            if n not in t.df.columns:
                raise CheckError(f"'{n}' isn't a column in this file. Choose the file again.", "wrong_file")  # fmt: skip
        refuse_repeated_people(t.df)
        df, notes = t.df, list(t.notes)
        if a.didnt:
            df, said = choices.who_got_it(df, a.change, a.got_it or "", a.didnt)
            a = a.model_copy(update={"got_it": None, "didnt": ""})
            notes.append(said)
        df, blanks, gone = blank_results(df, a)
        notes += blanks
        if a.result_yes:
            if a.result in (a.change, *a.decided_by, *a.traits):
                raise CheckError("The result can't also be the launch or a trait.", "same_column")
            df, name = choices.result_as_yes_no(df, a.result, a.result_yes)
            a = a.model_copy(update={"result": name, "result_yes": ""})
        out = run(df, a)
        used = out.pop("rows_used", None)
        if used is not None and used < len(df):
            left = len(df) - used
            out["who"] += (
                f" {left:,} of {len(df):,} rows ({left / len(df):.0%}) were left out because a cell was empty."
            )
        if gone and out["kind"] in ("answer", "unclear"):
            out["headline"] += f" This is only about customers who have a '{a.result}'."
        if gone and "who" in out:
            out["who"] += f" {gone}"
        elif gone:
            notes.append(gone)
        out["notes"] = notes
        out["report"] = report.page(
            out,
            [
                f"Launch: {a.change}. Result: {a.result}.",
                f"How people got it: {HOW[a.how].lower()}.",
                *([f"What decided it: {', '.join([*a.decided_by, a.decided_by_other]).strip(', ')}."] if a.how in ("opt_in", "targeted") and (a.decided_by or a.decided_by_other) else []),
                *([f"Known before the launch: {', '.join(a.traits)}."] if a.traits and a.how != "unknown" else []),
            ],
            out.pop("method", ""),
            report.technical_lines(out["report"]),
        )  # fmt: skip
    return out | {"how": a.how}


def columns(df: pd.DataFrame) -> dict:
    """What the page needs to ask its questions. The values of a two-value column are shown to the visitor only."""
    out = []
    for p in profile(df):
        s = df[p.name].dropna()
        item = {"name": p.name, "number": p.type in ("integer", "number"), "missing": p.missing,
                "two_values": p.distinct == 2, "usable": p.unusable_reason is None,
                "why_not": p.unusable_reason or ""}  # fmt: skip
        few = 1 <= p.distinct <= choices.MOST_VALUES
        words = p.type not in ("integer", "number")
        if p.distinct == 2 and not words:  # 0 and 1 need no question; 1 and 2 do
            words = guess_yes(list(pd.unique(s))) is None
        obvious = (
            p.distinct == 2 and guess_yes(list(pd.unique(s))) is not None
        )  # yes/no, true/false
        one = p.distinct == 1 and bool(p.missing)  # "yes" or blank, which the page asks about
        if one or (few and words and p.distinct > 1 and not obvious):
            item["result_values"] = _values(s)
        # Who got it, in anything but two tidy values: "Yes" or blank, a date or blank, control/A/B
        if item["number"] and len(s) and (s.abs().max() > 10 or not (s % 1 == 0).all()):
            few = False  # an amount, not a variant's number
        blank_means_no = bool(p.missing) and (p.distinct == 1 or not item["number"])
        if p.distinct != 2 and ((few and p.distinct > 1 and p.distinct <= (MOST_VARIANTS if item["number"] else choices.MOST_VALUES)) or blank_means_no):  # fmt: skip
            vals = _values(s) if few else []
            no = next((v for v in vals if v.lower() in CONTROL), "")
            item["split"] = {
                "values": vals, "blank": bool(p.missing),
                "got": "" if len(vals) > 1 else vals[0] if vals else choices.ANY,
                "didnt": no or (choices.BLANK if p.missing and len(vals) <= 1 else ""),
            }  # fmt: skip
        if p.distinct == 2:
            vals = list(pd.unique(s))
            guess = guess_yes(vals)
            if (
                LEFT_OUT.search(p.name) and guess is not None
            ):  # holdout = 1 means they didn't get it
                guess = next(v for v in vals if v != guess)
            item["values"] = sorted(str(v) for v in vals)
            item["got_it_guess"] = None if guess is None else str(guess)
        out.append(item)
    return {"rows": len(df), "columns": out}


LEFT_OUT = re.compile(r"control|hold.?out|held.?(?:out|back)|exclud|without|not_?got", re.I)
MOST_VARIANTS = 6  # a number with more values than this is an amount, not a list of variants
CONTROL = {"control", "holdout", "none", "no", "off", "0", "baseline", "original", "false", "default"}  # fmt: skip


def _values(s: pd.Series) -> list[str]:
    return sorted({choices.label(v) for v in pd.unique(s)})


def blank_results(df: pd.DataFrame, a: Answers) -> tuple[pd.DataFrame, list[str], str]:
    """The rows to use, notes, and a sentence to put beside the answer.

    Blank often means "bought nothing". Leaving those customers out can turn the answer round, so it is asked."""
    col = df[a.result]
    blank = col.isna()
    n = int(blank.sum())
    if not n:
        return df, [], ""
    if a.blank_result == "zero":
        values = list(col.dropna().unique())
        if a.result_yes:  # a result in words: anything but the word that counts
            fill = next((v for v in values if choices.label(v) != a.result_yes), "none")
            said = f"not '{a.result_yes[:60]}'"
        elif pd.api.types.is_numeric_dtype(col):
            fill = said = 0
        else:
            yes = guess_yes(values)
            rest = [v for v in values if v != yes]
            if yes is None or len(rest) != 1:
                raise CheckError(f"'{a.result}' isn't a number, so a blank can't be counted as 0. Fill the blanks in and try again.", "blank_result")  # fmt: skip
            fill, said = rest[0], f"'{rest[0]}'"
        note = f"{n:,} blanks in '{a.result}' were counted as {said}."
        return df.assign(**{a.result: col.fillna(fill)}), [note], ""
    if a.blank_result != "leave_out":
        raise CheckError(f"'{a.result}' is blank in {n:,} rows. Say what a blank means there.", "blank_result")  # fmt: skip
    share = blank.groupby(df[a.change]).agg(["mean", "size"])
    if len(share) == 2:
        (p1, n1), (p0, n0) = share.to_numpy()
        p, gap = n / len(df), abs(p1 - p0)
        if gap > 0.01 and gap > 2.6 * math.sqrt(p * (1 - p) * (1 / n1 + 1 / n0)):
            raise CheckError(
                f"'{a.result}' is blank for {max(p1, p0):.0%} of one group and {min(p1, p0):.0%} of the other. Leaving those customers out would compare two different kinds of people. If blank means they did nothing, count it as 0. Otherwise the gaps have to be filled in.",
                "blank_result",
            )
    gone = f"{n:,} of {len(df):,} rows ({n / len(df):.0%}) had no '{a.result}' and were left out."
    return df[~blank].reset_index(drop=True), [], gone


def _groups_without(df: pd.DataFrame, a: Answers) -> int:
    """How many groups went without a dated launch."""
    vals = list(pd.unique(df[a.change].dropna()))
    yes = a.got_it or guess_yes(vals)
    got = (
        df[a.change].map(choices.label, na_action="ignore") == choices.label(yes)
        if yes is not None
        else df[a.change] == 1
    )
    return int(df.loc[~got & df[a.change].notna(), a.group].nunique())


def _on_their_own(a: Answers) -> None:
    """What the visitor says about the rows, for files where nothing shows it."""
    if a.each == "repeats":
        raise CheckError(
            "Some customers are in more than one row, which would make the answer look surer than it is. Make it one row per customer, for example with a pivot table that adds up each customer's orders, and try again.",
            "repeated_customers",
        )
    if a.each == "together":
        raise CheckError(
            "Whole stores, cities or teams got it together, so there are only as many pieces of evidence as there are of those. Make the file one row for each of them, with the average result, and try again. If they got it on a date, choose that above.",
            "whole_groups",
        )


TOGETHER = 0.8  # how far from chance (0) to total (1) rows sharing a value got the launch together
SHARED_ROWS = (
    0.2  # a column matters when at least this share of the rows shares its value with another row
)
SMALL = 10  # rows per value: below this it is a customer with several rows, above it a branch


def refuse_shared_launch(df: pd.DataFrame, a: Answers) -> None:
    """The ranges count every row as one customer who got the launch or not on their own. Rows that always got it
    together show up in the data, whatever their column is called: one customer's orders, or a whole branch (ADR-063)."""
    got = pd.Series(pd.factorize(df[a.change])[0], index=df.index)
    got = (
        (got > 0).astype(float).where(got >= 0)
    )  # one of the two groups, and blank where nobody knows
    for c in df.columns:
        if c in (a.change, a.result):
            continue
        s = df[c]
        number = pd.api.types.is_numeric_dtype(s)
        if s.nunique() < 4 or (number and not (s.dropna() % 1 == 0).all()):
            continue
        g = pd.DataFrame({"v": s, "got": got}).dropna().groupby("v")["got"].agg(["size", "sum"])
        g = g[g["size"] > 1]
        if len(g) < 4 or g["size"].sum() < SHARED_ROWS * len(df) or not _together(g):
            continue
        if _cut_off(
            g, number
        ):  # "everybody over 40" is a rule about customers, not a list of branches
            continue
        if g["size"].mean() < SMALL:
            raise CheckError(
                f"Rows with the same '{c}' nearly always got the launch together or missed it together, so they look like one customer in several rows, or one team. That would make the answer look surer than it is. Make it one row per customer, for example with a pivot table that adds up each customer's orders. If '{c}' was only given out with the launch, remove that column and try again.",
                "repeated_customers",
            )
        raise CheckError(
            f"Nearly everybody with the same '{c}' either got the launch or didn't, so it went to whole groups and not to single customers. Counting every customer would make the answer look far surer than it is. Make the file one row for each {plain_feature(c)}, with the average result, and try again. If they got it on a date, choose that above. If '{c}' was only given out with the launch, remove that column.",
            "whole_groups",
        )


def _together(g: pd.DataFrame) -> bool:
    """Whether people sharing a value got the launch together far more than single customers would by chance."""
    k, x = g["size"].to_numpy(dtype=float), g["sum"].to_numpy(dtype=float)
    p = x.sum() / k.sum()
    same = p**2 + (1 - p) ** 2  # the chance that two customers are on the same side
    if same > 1 - 1e-9:
        return False
    # For each row, the share of the others with its value that are on its side, averaged over the rows.
    agree = ((x * (x - 1) + (k - x) * (k - x - 1)) / (k - 1)).sum() / k.sum()
    pairs = k * (k - 1) / 2
    var = pairs * same * (1 - same) + pairs * 2 * (k - 2) * (p**3 + (1 - p) ** 3 - same**2)
    noise = math.sqrt((var * (2 / (k - 1)) ** 2).sum()) / k.sum()
    return (agree - same) / (1 - same) >= TOGETHER and agree - same > 4 * noise


def _cut_off(g: pd.DataFrame, number: bool) -> bool:
    """Whether one cut, such as an age or a joining date, explains nearly all of who got it."""
    order = g.index
    if not number:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            order = pd.to_datetime(pd.Series(g.index.astype(str)), errors="coerce", format="mixed")
        if order.isna().any():
            return False
    g = g.iloc[np.argsort(np.asarray(order), kind="stable")]
    below, got = g["size"].cumsum().to_numpy(), g["sum"].cumsum().to_numpy()
    # rows on the right side of a cut after each value, if those below it are the ones without the launch
    right = (below - got) + (got[-1] - got)
    return max(right.max(), below[-1] - right.min()) >= 0.98 * below[-1]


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


def _too_wide(df: pd.DataFrame, traits: list[str], reasons: int) -> bool:
    width = 0
    for t in traits:
        kinds = df[t].nunique()
        width += (
            min(kinds, 20)
            if not pd.api.types.is_numeric_dtype(df[t])
            else kinds
            if kinds <= FEW
            else 3
        )
    learned = (2 * LEAVES if reasons else 0) + (
        min(MOST_PAIRS, len(df) // ROWS_PER_PAIR) if reasons > 1 else 0
    )
    return width * len(df) > MAX_CELLS or (width + learned) * len(df) > MAX_CELLS_LEARNED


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
    """The method's own sentence is hard going; this says the same plainly."""
    if a.how == "randomized":
        return "This is right only if chance alone decided who got it."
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
        f"This is the effect on the customers who got it, and is right only if you named everything that mattered. It compares customers who were alike on {these}. If "
        f"anything else both decided who got the launch and affects {plain_feature(a.result)}, the number is off and no check would notice."
    )


def _plain_check(name: str, status: str, plain: str, detail: str, clear: bool) -> str:
    """A check whose short wording claims more than it shows."""
    if name == "model_agreement" and status == "pass" and clear:
        m = re.search(r"boosted fit gives \S+ \((\S+) to (\S+)\)", detail)
        if m and float(m.group(1)) <= 0 <= float(m.group(2)):
            return "Partly. A more flexible model gives a similar size, but it is less sure: its own range includes no effect."
    return plain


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
    if dated and not a.group:
        raise CheckError(
            "Choose the column that names the groups, such as the city. A launch to a few groups can only be judged by how much groups like these drift apart by themselves.",
            "needs_group",
        )
    if a.how in ("randomized", "opt_in", "targeted"):
        refuse_shared_launch(df, a)
        _on_their_own(a)
        if (
            df[a.result].nunique() == df[a.change].nunique() == 2
            and len(df[[a.change, a.result]].drop_duplicates()) == 2
        ):
            raise CheckError(
                f"'{a.result}' says the same as '{a.change}' for every customer, so it can't be the result of it.",
                "same_column",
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
    why_not = {p.name: p.unusable_reason for p in profile(df) if p.unusable_reason}
    for t in traits:
        if t in why_not and t not in drivers:
            raise CheckError(f"'{t}' can't be used to compare customers: {why_not[t]}. Untick it and try again.", "not_usable")  # fmt: skip
    for c in (a.result, a.before, a.before_that, *traits):
        if c and pd.api.types.is_numeric_dtype(df[c]) and df[c].abs().max() > HUGE:
            raise CheckError(f"'{c}' has numbers too large to be real. Check the file and try again.", "huge")  # fmt: skip
    if _too_wide(df, traits, len(a.decided_by) if needs_driver else 0):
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
    if dated:
        by = df.dropna(subset=[a.group, a.change]).groupby(a.group)[a.change].nunique()
        if (by > 1).any():
            raise CheckError(
                f"In some values of '{a.group}', some customers got the launch and others didn't. Choose the column for groups that got it as a whole.",
                "mixed_groups",
            )
        without = _groups_without(df, a)
        if without < MIN_PLACEBO_GROUPS:
            raise CheckError(
                f"Only {without} group{'' if without == 1 else 's'} went without the launch, and this needs at least {MIN_PLACEBO_GROUPS} to see how far groups like these drift apart by themselves. If you have the numbers by day or week, choose Everybody got it for the group that did, with another group as the comparison.",
                "few_groups",
            )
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
    except (AskError, DataError) as e:
        raise CheckError(str(e), "not_usable") from e
    if res.verdict is None:
        empty = DROP_ROWS_HINT in res.error
        raise CheckError(res.error, "empty_cells" if empty else "not_usable", can_drop_rows=empty)
    v, ro = res.verdict, res.readout or {}
    e = v.estimate
    clear = e is not None and not e.ci_low <= 0 <= e.ci_high
    checks = [{"question": c["question"], "status": c["status"], "words": c["status_words"],
               "plain": _plain_check(c["name"], c["status"], c["plain"], c["detail"], clear)} for c in ro["checks"]]  # fmt: skip
    base = {"checks": checks, "report": res.markdown, "method": ro["body"]}
    if v.label == "refused":
        return base | {
            "kind": "refused",
            "headline": "Your data can't tell.",
            "why": plain_reason(v.refusal.reason),
            "can_say": _can_say(ro["can_say"]),
            "settle": [_settle(x, plain_feature(a.result)) for x in ro["settle"]],
        }
    binary = "percentage points" in ro["effect"]
    half = (e.ci_high - e.ci_low) / 2
    said, differed = _as_they_are(df, a, traits) if needs_driver else (None, "")
    effect, low, high = (_number(x, half, binary) for x in (e.value, e.ci_low, e.ci_high))
    return base | {
        "kind": "answer" if clear else "unclear", "rows_used": e.n_treated + e.n_control,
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
