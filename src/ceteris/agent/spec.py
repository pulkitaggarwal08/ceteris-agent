# ruff: noqa: E501  (long user-facing messages)
"""AnalysisSpec: everything the agent decided, as data (handoff T4, ADR-024).

The agent produces a spec; a person may edit it; `validate_spec` and the pipeline are pure code. Re-running an edited
spec calls no model. Fatal problems go back to the agent as a tool error (or to the person as a field error);
non-fatal ones are printed under "Assumed, not checked".
"""

import re
import sqlite3
from dataclasses import dataclass
from typing import Literal

import pandas as pd
from pydantic import Field

from ceteris.schema import AssignmentType, Contract, Estimand

DATE = r"'(\d{4}-\d{2}-\d{2})'"


class ColumnTiming(Contract):
    column: str
    kind: Literal["static", "before_launch", "unverified"]
    source_date_column: str = ""  # e.g. "order_date"; empty for static


class AnalysisSpec(Contract):
    question: str
    feature: str = ""
    dataset_sql: str = ""  # the one SELECT that built the table
    unit: str  # column with one row per unit
    treatment: str
    outcome: str
    estimand: Estimand = "ATT"
    outcome_window: tuple[str, str] = ("", "")  # ISO dates, start >= launch_date
    launch_date: str = ""
    rollout_type: AssignmentType
    stated_split: float | None = None  # share treated, when a flag or document states it
    group: str = ""  # column naming the launch groups (dated launches)
    baseline: str = ""
    pre_baseline: str = ""
    drivers: tuple[str, ...] = ()
    group_defined_by: tuple[str, ...] = ()  # dated launches: reported, never adjusted for
    covariates: tuple[ColumnTiming, ...] = ()
    evidence_source: str = ""
    evidence_quote: str = ""
    edited_by_person: tuple[str, ...] = Field(default=())  # field names the person changed
    # ADR-032: the TableRequest code compiled into dataset_sql (None: the AI's own SQL, expert mode).
    table_request: dict | None = None


@dataclass(frozen=True)
class SpecProblem:
    field: str
    message: str
    fatal: bool


def _block_for(sql: str, column: str) -> str:
    """The SQL text that defines `column`: its select expression, plus the subquery that computes it
    when the expression only refers to a subquery alias."""
    low = sql.lower()
    m = re.search(rf"\bas\s+\"?{re.escape(column.lower())}\"?\b", low)
    if not m:
        return ""
    # Walk back to the start of this select item (comma or SELECT at the same depth).
    depth, i = 0, m.start()
    while i > 0:
        ch = low[i - 1]
        if ch == ")":
            depth += 1
        elif ch == "(":
            if depth == 0:
                break
            depth -= 1
        elif depth == 0 and (ch == "," or low[max(0, i - 6) : i] == "select"):
            break
        i -= 1
    expr = sql[i : m.end()]
    # If the expression has no date comparison, include the innermost parenthesised block around it.
    if re.search(DATE, expr):
        return expr
    depth, j = 0, m.start()
    while j > 0:
        ch = low[j - 1]
        if ch == ")":
            depth += 1
        elif ch == "(":
            if depth == 0:
                break
            depth -= 1
        j -= 1
    depth, k = 0, m.end()
    while k < len(low):
        ch = low[k]
        if ch == "(":
            depth += 1
        elif ch == ")":
            if depth == 0:
                break
            depth -= 1
        k += 1
    return sql[max(0, j - 1) : k + 1] if j > 0 else expr


def check_timing(sql: str, cov: ColumnTiming, launch_date: str) -> SpecProblem | None:
    """A covariate built from dated events must be bounded strictly before the launch."""
    if cov.kind == "static" or not launch_date:
        return None
    block = _block_for(sql, cov.column)
    date_col = cov.source_date_column
    if not block or not date_col or date_col.lower() not in block.lower():
        return SpecProblem(
            "covariates",
            f"'{cov.column}': couldn't show from the SQL that it only uses data from before "
            f"{launch_date}",
            fatal=False,
        )
    comps = re.findall(
        rf"{re.escape(date_col)}\s*(<=|>=|<|>|=)\s*{DATE}", block, flags=re.IGNORECASE
    )
    for lo, hi in re.findall(
        rf"{re.escape(date_col)}\s+between\s+{DATE}\s+and\s+{DATE}", block, flags=re.IGNORECASE
    ):
        comps += [(">=", lo), ("<=", hi)]
    if (
        not comps
    ):  # can't show a leak or rule one out: say so, don't block (only a shown leak is fatal)
        return SpecProblem(
            "covariates",
            f"'{cov.column}': couldn't read a date limit on '{date_col}' from the SQL, so it isn't "
            f"verified that it only uses data from before {launch_date}",
            fatal=False,
        )
    for op, d in comps:
        if (op in ("<", "=") and d > launch_date) or (op == "<=" and d >= launch_date):
            return SpecProblem(
                "covariates",
                f"'{cov.column}' uses '{date_col}' up to {d}, after the launch on {launch_date}: "
                "traits must be measured before the launch",
                fatal=True,
            )
        if op in (">", ">=") and d >= launch_date:
            return SpecProblem(
                "covariates",
                f"'{cov.column}' uses '{date_col}' from {d}, on or after the launch on "
                f"{launch_date}: traits must be measured before the launch",
                fatal=True,
            )
    return None


def infer_timing(con: sqlite3.Connection, sql: str, column: str) -> ColumnTiming:
    """Static if the column is an attribute of a one-row-per-unit table; otherwise the date column its
    defining SQL reads, if any."""
    tables = [r[0] for r in con.execute("select name from sqlite_master where type='table'")]
    for t in tables:
        cols = [r[1] for r in con.execute(f'pragma table_info("{t}")')]
        if column in cols and "user_id" in cols:
            n, d = con.execute(f'select count(*), count(distinct user_id) from "{t}"').fetchone()
            if n == d:
                return ColumnTiming(column=column, kind="static")
    block = _block_for(sql, column)
    date_cols = {
        c
        for t in tables
        for c in (r[1] for r in con.execute(f'pragma table_info("{t}")'))
        if c.endswith(("_date", "_at", "first_seen")) and c != "signup_date"
    }
    hit = next((c for c in sorted(date_cols) if c.lower() in block.lower()), "")
    return ColumnTiming(
        column=column, kind="before_launch" if hit else "unverified", source_date_column=hit
    )


def validate_spec(spec: AnalysisSpec, df: pd.DataFrame) -> list[SpecProblem]:
    p: list[SpecProblem] = []
    cols = set(map(str, df.columns))
    if not spec.unit or spec.unit not in cols:
        return [SpecProblem("unit", f"'{spec.unit}' isn't a column naming one unit per row", True)]
    if df[spec.unit].duplicated().any():  # first: a repeated-unit table corrupts everything after
        return [
            SpecProblem(
                "unit",
                f"{len(df):,} rows but only {df[spec.unit].nunique():,} distinct '{spec.unit}': some units "
                "appear more than once (usually a join on an event table). Aggregate each event table to one "
                "row per unit before joining",
                True,
            )
        ]
    for f in ("treatment", "outcome"):
        if not getattr(spec, f):
            p.append(SpecProblem(f, f"no {f} column given", True))
    if p:
        return p
    for f in ("unit", "treatment", "outcome", "baseline", "pre_baseline", "group"):
        c = getattr(spec, f)
        if c and c not in cols:
            p.append(
                SpecProblem(f, f"'{c}' isn't a column of the table ({', '.join(df.columns)})", True)
            )
    if any(x.fatal for x in p):
        return p
    if df[spec.unit].duplicated().any():
        p.append(
            SpecProblem(
                "unit",
                f"{len(df):,} rows but only {df[spec.unit].nunique():,} distinct '{spec.unit}': some units "
                "appear more than once (usually a join on an event table). Aggregate each event table to one "
                "row per unit before joining",
                True,
            )
        )
    if df[spec.treatment].nunique() != 2 or len(df) < 50:
        p.append(
            SpecProblem(
                "treatment",
                f"'{spec.treatment}' must take exactly two values (got it / didn't) in the full table, even when "
                "a refusal is expected",
                True,
            )
        )
    if spec.rollout_type == "staggered" and not (spec.baseline and spec.pre_baseline):
        p.append(
            SpecProblem(
                "baseline",
                "a launch to one group on a date needs the outcome measured before the launch (baseline) and in "
                "an earlier window of the same length (pre_baseline)",
                True,
            )
        )
    start = spec.outcome_window[0]
    if start and spec.launch_date and start < spec.launch_date:
        p.append(
            SpecProblem(
                "outcome_window",
                f"the outcome window starts {start}, before the launch on {spec.launch_date}",
                True,
            )
        )
    for cov in spec.covariates:
        if cov.column not in cols:
            p.append(SpecProblem("covariates", f"'{cov.column}' isn't a column of the table", True))
            continue
        if spec.table_request is not None:
            continue  # compiled by code: trait windows were checked against the launch (ADR-032)
        problem = check_timing(spec.dataset_sql, cov, spec.launch_date)
        if problem:
            p.append(problem)
    if not spec.launch_date:
        p.append(
            SpecProblem(
                "launch_date", "no launch date given, so trait timing wasn't checked", False
            )
        )
    return p
