# ruff: noqa: E501  (plain-words messages shown to visitors)
"""Check your own launch: one CSV and a few plain questions, no AI, nothing stored (ADR-057).

The file arrives in the request, is analysed in memory and is gone when the answer is sent. It is never written to
disk, logged or sent to an AI. The answer is computed by the same `orchestrator.ask` the terminal uses; the visitor
fills in the checkpoints, so no model is ever called.
"""

from __future__ import annotations

import io
import json
import threading
from pathlib import Path
from typing import Literal

import pandas as pd
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from ceteris.agents.data import DROP_ROWS_HINT, guess_yes, prepare, profile
from ceteris.orchestrator import AskError, AskInputs, ask
from ceteris.readout import fmt
from ceteris.schema import CausalQuestion, Evidence, RolloutStory
from ceteris.trace import Trace
from ceteris.web.plain import plain_doubts, plain_feature, plain_range, plain_reason, plain_settle

# Sized for the free server: 512 MB, of which the site itself uses about 220.
MAX_BYTES = 5 * 1024 * 1024
MAX_ROWS = 50_000
MAX_COLUMNS = 60
MAX_TRAITS = 15
MAX_CELLS = 1_400_000  # rows x columns compared, one per category: adds about 110 MB at most (measured 24 Dec)
MAX_ANSWERS = 32 * 1024
EXAMPLE = Path(__file__).parent / "site" / "example-launch.csv"
WAIT_SECONDS = 45

HOW = {
    "randomized": "A random test decided who got it",
    "opt_in": "People chose it themselves",
    "targeted": "Someone picked who got it",
    "staggered": "It launched to some groups on a date",
    "unknown": "Not known",
}


class CheckError(ValueError):
    """A plain-words problem the visitor can fix."""

    def __init__(self, message: str, can_drop_rows: bool = False):
        super().__init__(message)
        self.can_drop_rows = can_drop_rows


class Busy(RuntimeError):
    pass


Name = Field(default="", max_length=300)


class Answers(BaseModel):
    """What the visitor answered on the page."""

    model_config = ConfigDict(extra="forbid")

    change: str = Field(min_length=1, max_length=300)
    result: str = Field(min_length=1, max_length=300)
    got_it: str | None = Field(None, max_length=300)
    how: Literal["randomized", "opt_in", "targeted", "staggered", "unknown"]
    decided_by: list[str] = Field(default=[], max_length=MAX_TRAITS)
    decided_by_other: str = Name  # something that isn't in the file: leads to a refusal
    traits: list[str] = Field(default=[], max_length=MAX_TRAITS)
    known_before: bool = False
    before: str = Name  # the result measured before a dated launch
    before_that: str = Name
    group: str = Name
    test_on: str = Name  # a number the launch couldn't have moved
    drop_rows: bool = False


def read_csv(body: bytes) -> pd.DataFrame:
    if not body.strip():
        raise CheckError("That file is empty.")
    if b"\x00" in body[:4096]:
        raise CheckError(
            "That isn't a CSV file. In Excel or Google Sheets, choose Download or Save as CSV."
        )
    # Counted before parsing: a small file can hold millions of empty columns.
    if body.split(b"\n", 1)[0].count(b",") >= MAX_COLUMNS * 5:
        raise CheckError(f"The file has too many columns. Keep at most {MAX_COLUMNS}.")
    df = None
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            df = pd.read_csv(io.BytesIO(body), encoding=encoding, nrows=MAX_ROWS + 1, sep=",")
            break
        except UnicodeDecodeError:
            continue
        except Exception as e:  # noqa: BLE001 - any parse failure is the same to a visitor
            raise CheckError(
                "Couldn't read that file as a table. It should be a CSV with column names in the first row."
            ) from e
    if df is None:
        raise CheckError("Couldn't read the text in that file. Save it as CSV UTF-8 and try again.")
    df.columns = [str(c).strip() for c in df.columns]
    if df.shape[1] < 2 or len(df) < 1:
        raise CheckError(
            "The file needs column names in the first row, at least 2 columns, and one row per customer."
        )
    if df.shape[1] > MAX_COLUMNS:
        raise CheckError(f"The file has {df.shape[1]} columns. Keep at most {MAX_COLUMNS}.")
    if len(df) > MAX_ROWS:
        raise CheckError(
            f"The file has more than {MAX_ROWS:,} rows. Use a random sample of that many, not the first ones."
        )
    if len(set(df.columns)) != df.shape[1]:
        raise CheckError("Two columns have the same name. Rename one and try again.")
    return df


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


def _doubts(text: str, rests_on: str) -> str:
    t = plain_doubts(text, rests_on)
    t = t.replace(
        "one of the checks couldn't run (choose one under step 3)",
        "one check didn't run. To test for a false alarm, add a number from before the launch at the end of step 3",
    )
    return t.replace(
        "No check can see a factor that decided who got the change if it is neither in the data nor named as a driver.",
        "If something else decided who got it and you didn't name it, this number could be wrong and no check would notice.",
    )


def _plain_comparison(df: pd.DataFrame, a: Answers, traits: list[str]) -> str:
    """What comparing the two groups as they are would have said, on the same rows as the answer."""
    prep = prepare(df, a.change, a.result, traits, a.decided_by, a.test_on or None,
                   "drop_rows" if a.drop_rows else "refuse", treated_value=a.got_it or None)  # fmt: skip
    means = prep.df.groupby(a.change)[a.result].mean()
    binary = set(pd.unique(prep.df[a.result])) <= {0, 1}
    return fmt(float(means[1] - means[0]), binary).replace("percentage points", "points")


def _headline(result: str, value: float, low: float, high: float, effect: str) -> str:
    if low <= 0 <= high:
        return f"No clear effect. The difference in {result} is small enough to be ordinary ups and downs."
    size = effect.lstrip("+-").replace("percentage points", "points")
    return f"The launch {'raised' if value > 0 else 'lowered'} {result} by {size}."


def run(df: pd.DataFrame, a: Answers) -> dict:
    """The answer the page shows, or a CheckError saying what to fix."""
    dated = a.how == "staggered"
    needs_driver = a.how in ("opt_in", "targeted")
    names = [a.change, a.result, *(a.decided_by if needs_driver else []), *a.traits,
             *([a.before, a.before_that, a.group] if dated else []), a.test_on]  # fmt: skip
    for n in names:
        if n and n not in df.columns:
            raise CheckError(f"'{n}' isn't a column in this file. Choose the file again.")
    other = a.decided_by_other.strip() if needs_driver else ""
    drivers = [*a.decided_by, *([other] if other else [])] if needs_driver else []
    if dated and not (a.before and a.before_that):
        raise CheckError(
            "A launch on a date needs the same result measured twice before the launch, to see whether the groups were already moving apart."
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
        raise CheckError(f"Choose at most {MAX_TRAITS} traits.")
    if traits and not a.known_before:
        raise CheckError(
            "Confirm that every trait you chose was known before the launch. Anything the launch could have changed would spoil the answer."
        )
    if _too_wide(df, traits):
        raise CheckError(
            "That is too much for the web version. Choose fewer traits or a smaller random sample."
        )
    try:
        q = CausalQuestion(
            treatment=a.change, outcome=a.result, unit=_unit(df), estimand="ATT",
            baseline=a.before if dated else "", pre_baseline=a.before_that if dated else "",
            group=a.group if dated else "",
        )  # fmt: skip
    except ValidationError as e:
        raise CheckError(
            "The launch, the result and the earlier results must all be different columns."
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
        raise CheckError(str(e)) from e
    if res.verdict is None:
        raise CheckError(res.error, can_drop_rows=DROP_ROWS_HINT in res.error)
    v, ro = res.verdict, res.readout or {}
    checks = [{"question": c["question"], "status": c["status"], "words": c["status_words"], "plain": c["plain"]} for c in ro["checks"]]  # fmt: skip
    base = {"checks": checks, "report": res.markdown}
    if v.label == "refused":
        return base | {
            "kind": "refused",
            "headline": "Your data can't tell.",
            "why": plain_reason(v.refusal.reason),
            "can_say": ro["can_say"],
            "settle": [plain_settle(x) for x in ro["settle"]],
        }
    e = v.estimate
    clear = not e.ci_low <= 0 <= e.ci_high
    return base | {
        "kind": "answer" if clear else "unclear",
        "headline": _headline(plain_feature(a.result), e.value, e.ci_low, e.ci_high, ro["effect"]),
        "effect": ro["effect"].replace("percentage points", "points"),
        "range": plain_range(ro["range"]),
        "who": f"Compared {e.n_treated:,} {q.unit}s who got it with {e.n_control:,} who didn't.",
        "rests_on": ro["rests_on"],
        "plain_comparison": _plain_comparison(df, a, traits) if needs_driver else "",
        "doubts": _doubts(ro["confidence_reason"], ro["rests_on"]),
    }  # fmt: skip


def split_body(body: bytes) -> tuple[Answers, bytes]:
    """The run request: the answers as one line of JSON, then the CSV exactly as it was chosen."""
    head, _, csv = body.partition(b"\n")
    if len(head) > MAX_ANSWERS:
        raise CheckError("Those answers are too long.")
    try:
        return Answers.model_validate_json(head), csv
    except ValidationError as e:
        raise CheckError("Some answers are missing. Check each step and try again.") from e


def _is_example(csv: bytes) -> bool:
    """The made-up example is counted apart, so the counts show how many people brought their own file."""
    return csv == EXAMPLE.read_bytes()


class Checker:
    """One check at a time (the free server is small), and the counts that say whether anybody uses this."""

    def __init__(self) -> None:
        self.gate = threading.Lock()

    @staticmethod
    def log(event: str, **facts) -> None:
        """One line in the server's log: what kind of answer it was. Never a file name, column, value or address."""
        print(json.dumps({"ceteris": event, **facts}), flush=True)

    def _guarded(self, work):
        if not self.gate.acquire(timeout=WAIT_SECONDS):
            raise Busy("Somebody else's check is still running. Try again in a minute.")
        try:
            return work()
        finally:
            self.gate.release()

    def columns(self, body: bytes) -> dict:
        out = self._guarded(lambda: columns(read_csv(body)))
        self.log(
            "file_opened",
            example=_is_example(body),
            rows_up_to=next((n for n in (100, 1000, 10_000) if out["rows"] <= n), MAX_ROWS),
        )
        return out

    def run(self, body: bytes) -> dict:
        a, csv = split_body(body)
        out = self._guarded(lambda: run(read_csv(csv), a))
        out["example"] = _is_example(csv)
        self.log("check", result=out["kind"], how=a.how, example=out["example"])
        return out
