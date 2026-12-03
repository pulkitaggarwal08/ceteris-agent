"""Data agent (T13, ADR-009): profile the table, prepare it for analysis, report what was done.

`profile` and `prepare` are plain deterministic code (no LLM, no web framework), so the web app and
`ceteris ask` share them. Nothing is dropped or changed silently: every coercion, excluded column
and dropped row ends up in the DataQualityReport.

`draft_roles` asks the LLM which columns were measured before the change and which might be
affected by it. It sees column names, types and descriptions only, never rows, and its answer is a
suggestion the person confirms. The verdict never reads it.
"""

import json
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import numpy as np
import pandas as pd
from pydantic import BaseModel

from ceteris.agents.question import column_schema
from ceteris.llm.provider import Provider, complete_json
from ceteris.schema import DataQualityReport

MAX_CATEGORY_LEVELS = 20  # senior-engineer T13 rule
DROP_ROWS_HINT = "choose to drop those rows"
MIN_ROWS_FOR_ID = 20  # below this, "every value different" says nothing
MIN_PER_GROUP = 5  # AIPW cross-fits in 5 stratified folds, so each group needs at least 5 rows
POSITIVE = {"1", "yes", "y", "true", "t", "treated", "treatment", "on"}
# ADR-051: when the other value is one of these, the remaining one is "got the change".
POSITIVE_LABELS = {"test", "variant", "new", "exposed", "enabled"}
NEGATIVE = {"0", "no", "n", "false", "f", "off", "control", "holdout", "baseline", "old",
            "untreated", "disabled", "none"}  # fmt: skip

Role = Literal["before", "after", "id", "unclear"]
PROMPT = (Path(__file__).resolve().parents[1] / "prompts" / "data.md").read_text()


class DataError(ValueError):
    """A plain-English problem with the table that the person must resolve."""


def _names(cols) -> str:
    return ", ".join(f"'{c}'" for c in cols)


# ---------- profile ----------


@dataclass(frozen=True)
class ColumnProfile:
    name: str
    type: str  # boolean, integer, number, text
    distinct: int
    missing: int
    id_like: bool
    constant: bool
    wide_text: bool

    @property
    def unusable_reason(self) -> str | None:
        if self.id_like:
            return "an ID (every value is different)"
        if self.constant:
            return "the same value in every row"
        if self.wide_text:
            return f"text with more than {MAX_CATEGORY_LEVELS} different values"
        return None


def profile(df: pd.DataFrame) -> list[ColumnProfile]:
    out = []
    for item in column_schema(df):
        s = df[item["name"]]
        distinct, kind = item["distinct"], item["type"]
        out.append(
            ColumnProfile(
                name=item["name"],
                type=kind,
                distinct=distinct,
                missing=int(s.isna().sum()),
                id_like=len(df) >= MIN_ROWS_FOR_ID
                and distinct == len(df)
                and kind in ("integer", "text"),
                constant=distinct <= 1,
                wide_text=kind == "text" and distinct > MAX_CATEGORY_LEVELS,
            )
        )
    return out


# ---------- prepare ----------


@dataclass(frozen=True)
class Prepared:
    df: pd.DataFrame  # only the columns used, complete, treatment (and a yes/no outcome) as 0/1
    covariates: tuple[str, ...]
    report: DataQualityReport
    drivers: tuple[str, ...] = ()  # selection_on with column names matched exactly (case fixed)


def guess_yes(vals) -> object | None:
    """The value that means "got the change", when the labels make it plain; else None (ADR-051)."""
    low = {v: str(v).strip().lower() for v in vals}
    for words in (POSITIVE, POSITIVE_LABELS):
        pos = [v for v in vals if low[v] in words]
        if len(pos) == 1:
            return pos[0]
    neg = [v for v in vals if low[v] in NEGATIVE]
    if len(vals) == 2 and len(neg) == 1:
        return next(v for v in vals if v != neg[0])
    return None


def _to_binary(s: pd.Series, what: str, yes: str | None = None) -> tuple[pd.Series, str | None]:
    vals = list(pd.unique(s.dropna()))
    if len(vals) != 2:
        raise DataError(
            f"The {what} column '{s.name}' must have exactly 2 values; it has {len(vals)}."
        )
    if yes is not None and str(yes).strip() != "":
        match = [v for v in vals if str(v).strip() == str(yes).strip()]
        if not match:
            raise DataError(
                f"'{yes}' isn't one of the values in '{s.name}' ({_names(map(str, vals))})."
            )
        other = next(v for v in vals if v != match[0])
        return (s == match[0]).astype(int), (
            f"'{s.name}' was read as 1 = '{match[0]}' and 0 = '{other}' (chosen by you)."
        )
    if pd.api.types.is_bool_dtype(s) or all(isinstance(v, bool) for v in vals):
        return s.astype(int), f"'{s.name}' was read as 1 = True and 0 = False."
    if set(vals) <= {0, 1}:
        return s.astype(int), None
    pos = guess_yes(vals)
    if pos is None:
        if what == "change":
            raise DataError(
                f"Can't tell which of {_names(map(str, vals))} in '{s.name}' got the change. "
                'Say which one: in the page, pick it under "Which value got the change?"; '
                "in the terminal, add --treated-value and the value that got it."
            )
        raise DataError(
            f"Can't tell which of {_names(map(str, vals))} in '{s.name}' means 'yes'. "
            "Recode that column as 0/1."
        )
    other = next(v for v in vals if v != pos)
    return (s == pos).astype(int), f"'{s.name}' was read as 1 = '{pos}' and 0 = '{other}'."


def prepare(
    df: pd.DataFrame,
    treatment: str,
    outcome: str,
    covariates: Sequence[str] = (),
    selection_on: Sequence[str] = (),
    placebo_outcome: str | None = None,
    missing: Literal["refuse", "drop_rows"] = "refuse",
    baselines: Sequence[str] = (),
    keep: Sequence[str] = (),
    treated_value: str | None = None,
) -> Prepared:
    """Turn the person's choices into an analysis table, or say exactly why it can't be done.

    `baselines` are the outcome measured before the launch (difference-in-differences, ADR-013);
    they're kept as numbers and never adjusted for."""
    baselines = [b for b in baselines if b]
    keep = [k for k in keep if k]  # e.g. the launch-group column (handoff T2): kept, never adjusted
    for c in [
        treatment,
        outcome,
        *covariates,
        *baselines,
        *keep,
        *([placebo_outcome] if placebo_outcome else []),
    ]:
        if c not in df.columns:
            raise DataError(f"'{c}' is not a column in this file.")
    if treatment == outcome:
        raise DataError("The change and the outcome must be different columns.")

    if placebo_outcome in (treatment, outcome):
        raise DataError(
            f"The placebo test needs a number measured before the change, not the "
            f"{'change' if placebo_outcome == treatment else 'outcome'} itself."
        )
    # Match drivers to columns ignoring case, so 'Recency' isn't refused as "not in the data".
    by_lower = {str(c).lower(): str(c) for c in df.columns}
    fixed: list[str] = []
    case_notes: list[str] = []
    for d in dict.fromkeys(x.strip() for x in selection_on if x.strip()):
        name = d if d in df.columns else by_lower.get(d.lower(), d)
        if name != d:
            case_notes.append(f"The factor '{d}' was matched to the column '{name}'.")
        if name not in fixed:
            fixed.append(name)
    selection_on = fixed
    if placebo_outcome and placebo_outcome in selection_on:
        raise DataError(
            f"'{placebo_outcome}' decided who got the change, so it must be adjusted for. It can't "
            "also be the placebo test; pick another pre-change number, or none."
        )
    prof = {p.name: p for p in profile(df)}
    reserved = {treatment, outcome, placebo_outcome, *baselines, *keep}
    coercions: list[str] = list(case_notes)
    excluded: list[str] = []

    # Drivers that are columns must be adjusted for; if one can't be, refuse (ADR-006, ADR-009).
    drivers = [d for d in dict.fromkeys(selection_on) if d in df.columns and d not in reserved]
    bad = [d for d in drivers if prof[d].unusable_reason]
    if bad:
        d = bad[0]
        raise DataError(
            f"'{d}' decided who got the change, but it can't be adjusted for: it's "
            f"{prof[d].unusable_reason}. Ceteris can't make the comparison fair without it."
        )
    covs: list[str] = []
    for c in dict.fromkeys([*drivers, *covariates]):
        if c in reserved or c in covs:
            continue
        reason = prof[c].unusable_reason
        if reason:
            excluded.append(f"'{c}' was not adjusted for: it's {reason}.")
            continue
        covs.append(c)

    used = list(
        dict.fromkeys(
            [
                treatment,
                outcome,
                *covs,
                *baselines,
                *keep,
                *([placebo_outcome] if placebo_outcome else []),
            ]
        )
    )
    work = df[used].copy()
    n_in = len(work)

    num = [c for c in used if pd.api.types.is_numeric_dtype(work[c])]
    inf = {c: int(np.isinf(work[c].astype(float)).sum()) for c in num}
    inf = {c: n for c, n in inf.items() if n}
    if inf:
        detail = ", ".join(f"'{c}' ({n:,})" for c, n in inf.items())
        raise DataError(
            f"These columns contain infinite values: {detail}. Fix them in the file first; "
            "Ceteris won't guess what they should be."
        )
    empty = {c: int(work[c].isna().sum()) for c in used if work[c].isna().any()}
    dropped: list[str] = []
    if empty:
        rows = int(work.isna().any(axis=1).sum())
        detail = ", ".join(f"'{c}' ({n:,})" for c, n in empty.items())
        if missing == "refuse":
            # The web UI keys its "Drop those rows" button on DROP_ROWS_HINT; keep them in sync.
            raise DataError(
                f"{rows:,} of {n_in:,} rows have empty cells in: {detail}. Ceteris doesn't drop "
                f"rows silently. Untick those columns, fill the gaps, or {DROP_ROWS_HINT}."
            )
        work = work.dropna()
        if work.empty:
            raise DataError(
                f"Every row has an empty cell in: {detail}. Nothing is left to analyse."
            )
        dropped.append(
            f"Dropped {rows:,} of {n_in:,} rows ({rows / n_in:.1%}) with empty cells in: {detail}. "
            "This is only safe if those cells are empty for reasons unrelated to the outcome."
        )

    work[treatment], note = _to_binary(work[treatment], "change", treated_value)
    if note:
        coercions.append(note)
    if not pd.api.types.is_numeric_dtype(work[outcome]) or pd.api.types.is_bool_dtype(
        work[outcome]
    ):
        try:
            work[outcome], note = _to_binary(work[outcome], "outcome")
        except DataError as e:
            raise DataError(
                f"The outcome '{outcome}' must be a number or a yes/no column. {e}"
            ) from e
        if note:
            coercions.append(note)
    if work[treatment].nunique() < 2:
        raise DataError(f"After preparing the data, everyone has the same value of '{treatment}'.")
    sizes = work[treatment].value_counts()
    if sizes.min() < MIN_PER_GROUP:
        who = "got the change" if sizes.idxmin() == 1 else "didn't get the change"
        raise DataError(
            f"Only {int(sizes.min())} rows {who}. Ceteris needs at least {MIN_PER_GROUP} in each "
            "group to estimate anything."
        )
    for c in covs:
        if pd.api.types.is_bool_dtype(work[c]):
            work[c] = work[c].astype(int)
            coercions.append(f"'{c}' was read as 1 = True and 0 = False.")
    for b in baselines:
        if not pd.api.types.is_numeric_dtype(work[b]) or pd.api.types.is_bool_dtype(work[b]):
            raise DataError(f"The before-launch column '{b}' must be a number, like the outcome.")
    if placebo_outcome and not pd.api.types.is_numeric_dtype(work[placebo_outcome]):
        raise DataError(f"The placebo column '{placebo_outcome}' must be a number.")

    report = DataQualityReport(
        n_rows_in=n_in,
        n_rows_used=len(work),
        dropped_reasons=tuple(dropped),
        excluded_columns=tuple(excluded),
        coercions=tuple(coercions),
    )
    return Prepared(work.reset_index(drop=True), tuple(covs), report, tuple(selection_on))


def describe(report: DataQualityReport) -> list[str]:
    """Plain sentences for the readout, in a fixed order."""
    lines = [*report.coercions, *report.excluded_columns, *report.dropped_reasons]
    if not lines:
        lines.append(f"Used all {report.n_rows_used:,} rows as they were; nothing was changed.")
    return lines


# ---------- column roles (LLM suggestion) ----------


class _LLMRole(BaseModel):
    name: str
    role: Role
    reason: str


class _LLMRoles(BaseModel):
    columns: list[_LLMRole]


@dataclass(frozen=True)
class RolesDraft:
    roles: dict[str, Role]
    reasons: dict[str, str]
    unknown_names: tuple[str, ...]
    attempts: int
    input_tokens: int
    output_tokens: int


def draft_roles(
    provider: Provider,
    df: pd.DataFrame,
    treatment: str,
    outcome: str,
    descriptions: dict[str, str] | None = None,
) -> RolesDraft:
    cols = [c for c in column_schema(df, descriptions) if c["name"] not in (treatment, outcome)]
    if not cols:
        return RolesDraft({}, {}, (), 0, 0, 0)
    names = [c["name"] for c in cols]
    prompt = (
        f"The change is the column '{treatment}'. The outcome is '{outcome}'.\n\n"
        f"Other columns (JSON):\n{json.dumps(cols)}"
    )
    res = complete_json(provider, system=PROMPT, prompt=prompt, schema=_LLMRoles)
    roles: dict[str, Role] = {}
    reasons: dict[str, str] = {}
    unknown: list[str] = []
    by_lower = {n.lower(): n for n in names}
    for item in res.value.columns:
        name = by_lower.get(item.name.strip().lower())
        if name is None:
            unknown.append(item.name)
            continue
        if name not in roles:
            roles[name], reasons[name] = item.role, item.reason.strip()
    for n in names:
        if n not in roles:
            roles[n], reasons[n] = "unclear", "Not classified; check it yourself."
    ordered = {n: roles[n] for n in names}
    return RolesDraft(
        ordered,
        {n: reasons[n] for n in names},
        tuple(unknown),
        res.attempts,
        res.input_tokens,
        res.output_tokens,
    )
