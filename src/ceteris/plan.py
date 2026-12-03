# ruff: noqa: E501  (user-facing sentences)
"""Plan mode, "Before you launch" (launch roadmap P4.1, ADR-037).

Before a change ships, say whether its result will be answerable, by which comparison, and how small a random
holdout can be, all from code and the company's past data. No model call. The person picks:
- a metric (an event table counted, "any" or summed per unit), from options code builds from the schema;
- how people will get the change: everyone, a random share, a rule on their traits, or one group on a date;
- the smallest relative change they would care about, and how many weeks they would measure for.

Sizes use the same power formula as the readiness report and refusals (80% power, 5% level): the metric's
spread is measured per unit over the last N weeks of history, all units included (zero when no events).
"""

from __future__ import annotations

import re
import sqlite3
from datetime import date, timedelta
from pathlib import Path
from typing import Literal

import numpy as np

from ceteris.agent.table import NUMERIC, Measure, Window, compile_metric, display_sql, schema_of
from ceteris.readiness import POWER_MULT, fmt_effect
from ceteris.schema import Contract
from ceteris.workspace import exposure_log

WEEK_CHOICES = (1, 2, 4, 8, 12)
ISO = re.compile(r"^\d{4}-\d{2}-\d{2}")
DATEISH = re.compile(r"(date|_at|_on|seen|time|day)$|^date", re.I)


class PlanError(ValueError):
    """A plain-words reason the plan can't be computed (bad metric, no history)."""


class Metric(Contract):
    table: str
    kind: Literal["count", "any", "sum"]
    date_column: str
    value_column: str = ""


class PlanRequest(Contract):
    metric: Metric
    rollout: Literal["everyone", "share", "rule", "group_on_date"]
    share: float = 0.5  # share: the share that gets the change
    rule_columns: tuple[str, ...] = ()  # rule: traits of the unit that decide who gets it
    group_column: str = ""  # group_on_date: e.g. "country"
    group_values: tuple[str, ...] = ()  # e.g. ("DE", "FR")
    effect: float  # smallest relative change worth knowing about, e.g. 0.05 for 5%
    weeks: int = 4


def _connect(folder: Path) -> sqlite3.Connection:
    return sqlite3.connect(f"{(Path(folder) / 'company.db').resolve().as_uri()}?mode=ro", uri=True)


def units_of(con, folder: Path) -> tuple[str, str]:
    """(unit table, unit column): the exposure log's unit column, and the largest table where it is unique."""
    log = exposure_log(folder)
    unit = log["unit"] if log else "user_id"
    schema = schema_of(con)
    best = ("", -1)
    for t, cols in schema.columns.items():
        if log and t == log["table"]:
            continue
        if unit in cols and schema.is_unique(t, unit):
            n = con.execute(f'select count(*) from "{t}"').fetchone()[0]
            if n > best[1]:
                best = (t, n)
    if not best[0]:
        raise PlanError(
            f"No table has one row per '{unit}', so there is nothing to count people from."
        )
    return best[0], unit


def _date_columns(con, table: str, cols: dict[str, str]) -> list[str]:
    out = []
    for c, typ in cols.items():
        if not (DATEISH.search(c) or "DATE" in typ or "TIME" in typ):
            continue
        v = con.execute(f'select "{c}" from "{table}" where "{c}" is not null limit 1').fetchone()
        if v and ISO.match(str(v[0])):
            out.append(c)
    return out


def metric_options(folder: Path) -> dict:
    """Every metric code can measure per unit: each event table counted, "any", and each numeric column summed."""
    with _connect(folder) as con:
        unit_table, unit = units_of(con, folder)
        schema = schema_of(con)
        log = exposure_log(folder)
        options = []
        size = {t: con.execute(f'select count(*) from "{t}"').fetchone()[0] for t in schema.columns}
        for t, cols in sorted(
            schema.columns.items(), key=lambda x: -size[x[0]]
        ):  # busiest table first
            if t == unit_table or (log and t == log["table"]) or unit not in cols:
                continue
            dates = _date_columns(con, t, cols)
            if not dates:
                continue
            d = dates[0]
            word = re.sub(r"_?\d{4}$", "", t).replace("_", " ")  # "purchases_2026" -> "purchases"
            options.append({"label": f"Number of {word} per {unit_label(unit)}",
                            "metric": {"table": t, "kind": "count", "date_column": d}})  # fmt: skip
            options.append({"label": f"Share of {unit_label(unit)}s with any {word}",
                            "metric": {"table": t, "kind": "any", "date_column": d}})  # fmt: skip
            for c, typ in cols.items():
                if c == unit or c.lower().endswith("id") or not any(k in typ for k in NUMERIC):
                    continue
                options.append({"label": f"Total {c.replace('_', ' ')} of {word} per {unit_label(unit)}",
                                "metric": {"table": t, "kind": "sum", "date_column": d, "value_column": c}})  # fmt: skip
        traits = [c for c in schema.columns[unit_table] if c != unit]
    return {"unit": unit, "unit_table": unit_table, "metrics": options, "traits": traits}


def unit_label(unit: str) -> str:
    """'user_id' -> 'user', 'account_no' -> 'account'."""
    return re.sub(r"_?(id|no|number|key)$", "", unit, flags=re.I).replace("_", " ") or "unit"


def _history(con, unit_table: str, unit: str, m: Metric, weeks: int, end: date) -> dict:
    meas = Measure(
        name="metric", table=m.table, unit_column=unit, date_column=m.date_column, kind=m.kind,
        value_column=m.value_column,
        window=Window(start=(end - timedelta(weeks=weeks)).isoformat(), end=end.isoformat()),
    )  # fmt: skip
    c = compile_metric(unit_table, unit, meas, schema_of(con))
    if not c.ok:
        raise PlanError("; ".join(p.message for p in c.problems if p.fatal))
    y = np.array([r[1] for r in con.execute(c.sql, c.params)], dtype=float)
    return {"n": len(y), "mean": float(y.mean()) if len(y) else 0.0,
            "sd": float(y.std(ddof=1)) if len(y) > 1 else 0.0, "sql": display_sql(c),
            "window": (meas.window.start, meas.window.end)}  # fmt: skip


def _mde(sd: float, n1: float, n0: float) -> float:
    return (
        float(POWER_MULT * sd * np.sqrt(1 / n1 + 1 / n0)) if n1 >= 1 and n0 >= 1 else float("inf")
    )


def smallest_holdout(sd: float, n: int, target: float) -> float | None:
    """The smallest share (1% steps, at most 50%) held out at random that detects `target`."""
    for q in np.arange(0.01, 0.505, 0.01):
        if _mde(sd, (1 - q) * n, q * n) <= target:
            return round(float(q), 2)
    return None


def make_plan(folder: Path, req: PlanRequest) -> dict:
    if not (0 < req.effect <= 5):
        raise PlanError("The change worth knowing about must be a positive share, such as 5%.")
    if req.weeks not in WEEK_CHOICES:
        raise PlanError(f"Weeks must be one of {', '.join(map(str, WEEK_CHOICES))}.")
    m = req.metric
    with _connect(folder) as con:
        unit_table, unit = units_of(con, folder)
        schema = schema_of(con)
        if m.table not in schema.columns or m.date_column not in schema.columns[m.table]:
            raise PlanError(f"There is no table '{m.table}' with a date column '{m.date_column}'.")
        last, first = con.execute(f'select max("{m.date_column}"), min("{m.date_column}") from "{m.table}"').fetchone()  # fmt: skip
        if not last or not ISO.match(str(last)):
            raise PlanError(f"'{m.table}' has no dates in '{m.date_column}'.")
        end = date.fromisoformat(str(last)[:10]) + timedelta(days=1)
        start = date.fromisoformat(str(first)[:10])
        history_weeks = (end - start).days // 7
        if history_weeks < req.weeks:
            days = (end - start).days
            raise PlanError(
                f"'{m.table}' covers {days} day{'s' if days != 1 else ''} of history; "
                f"measuring {req.weeks} weeks needs at least {req.weeks} weeks of past data."
            )
        hist = {
            w: _history(con, unit_table, unit, m, w, end)
            for w in WEEK_CHOICES
            if w <= history_weeks
        }
        groups = None
        if req.rollout == "group_on_date":
            g = req.group_column
            if g not in schema.columns[unit_table] or not req.group_values:
                raise PlanError(
                    f"Say which column of '{unit_table}' holds the group, and which values get the change."
                )
            marks = ",".join("?" * len(req.group_values))
            inside = con.execute(f'select count(*) from "{unit_table}" where "{g}" in ({marks})', req.group_values).fetchone()[0]  # fmt: skip
            groups = (inside, hist[req.weeks]["n"] - inside)
        missing_rule = [c for c in req.rule_columns if c not in schema.columns[unit_table]]
    h = hist[req.weeks]
    binary = m.kind == "any"
    u = unit_label(unit)
    n, sd, mean = h["n"], h["sd"], h["mean"]
    if sd == 0 or mean == 0:
        raise PlanError(
            f"In the last {req.weeks} weeks this metric was the same for every {u} ({mean:g}), so no change in it could be measured."
        )
    target = req.effect * mean
    eff = f"{req.effect:.0%} ({fmt_effect(target, binary)} on an average of {fmt_effect(mean, binary) if binary else f'{mean:,.4g}'})"
    # Who the holdout comes from: everyone, or only the launch group (its spread is taken as everyone's).
    elig, who = n, f"{u}s"
    if req.rollout == "group_on_date" and groups:
        elig, who = groups[0], f"{u}s in {', '.join(req.group_values)}"
    elif req.rollout == "rule":
        who = f"{u}s who meet the rule"
    q = smallest_holdout(sd, elig, target)

    def holdout_text() -> str:
        caveat = (f" This counts all {n:,} {u}s; if fewer meet the rule, the share must be larger."
                  if req.rollout == "rule" else "")  # fmt: skip
        if q is not None:
            return (f"Hold out {q:.0%} of {who} at random (about {round(q * elig):,} of {elig:,}) for {req.weeks} weeks: "
                    f"that detects a change of {eff} 80% of the time.{caveat}")  # fmt: skip
        longer = [w for w in hist if w > req.weeks and smallest_holdout(hist[w]["sd"], elig, req.effect * hist[w]["mean"]) is not None]  # fmt: skip
        even = _mde(sd, elig / 2, elig / 2)
        text = (f"Even a 50/50 split of all {elig:,} {who} for {req.weeks} weeks would only detect changes of about "
                f"{fmt_effect(even, binary)} ({even / mean:.1%}) or more, not {req.effect:.0%}.")  # fmt: skip
        if longer:
            w = longer[0]
            q2 = smallest_holdout(hist[w]["sd"], elig, req.effect * hist[w]["mean"])
            text += f" Measuring for {w} weeks would: hold out {q2:.0%} of {who} at random."
        return text + caveat

    log = exposure_log(folder)
    where = (f"the '{log['table']}' table (columns {log['unit']}, {log['feature']}, {log['variation'] or 'an arm column'}, {log['date']})"
             if log else "a table Ceteris can read as the exposure log")  # fmt: skip
    to_log = [
        f"One row per {u} at the moment they could first see the change, in both groups, written to {where}: who, the feature's name, the arm (for example 'treatment' or 'holdout'), and the date.",
        "Log the holdout too, at the moment they would have seen it. Without those rows nobody can tell a holdout member from someone who never came back.",
        f"Keep '{m.table}' as it is now, so the same metric can be measured after the launch.",
    ]
    risks = [
        "Giving the holdout the change before the measurement ends.",
        f"Another launch reaching the same {u}s during the same weeks: Ceteris will flag it, but it may not be separable.",
        "Choosing who is held out by hand, or by a rule, instead of at random.",
        "Stopping early because the numbers look good, or changing the metric after the launch.",
    ]
    out = {
        "unit": unit, "unit_table": unit_table, "metric": m.model_dump(), "weeks": req.weeks,
        "history": {"start": h["window"][0], "end": h["window"][1], "units": n, "average": mean, "spread": sd},
        "effect": req.effect, "effect_in_units": target, "binary": binary,
        "smallest_holdout": q, "holdout": holdout_text(), "to_log": to_log, "unanswerable_if": risks,
        "metric_sql": h["sql"],
    }  # fmt: skip

    if req.rollout == "share":
        s = req.share
        if not (0 < s < 1):
            raise PlanError("The share that gets the change must be between 0% and 100%.")
        mde = _mde(sd, s * n, (1 - s) * n)
        ok = mde <= target
        out |= {
            "answerable": "yes" if ok else "too small",
            "comparison": f"A random comparison: the average for {u}s who got it against those who didn't. Chance alone decided who got it, so no adjustment is needed and this is the strongest answer Ceteris gives.",
            "why": (f"With {s:.0%} getting it, a change of {fmt_effect(mde, binary)} ({mde / mean:.1%}) or more would be detected 80% of the time over {req.weeks} weeks"
                    + ("." if ok else f", so a {req.effect:.0%} change would probably be missed.")),
        }  # fmt: skip
    elif req.rollout == "everyone":
        out |= {
            "answerable": "no",
            "comparison": "None. With everyone getting it, there is nobody left to compare with.",
            "why": "A before-and-after comparison would mix the change with the season, prices and every other launch in those weeks. Ceteris refuses that question. A random holdout makes it answerable.",
        }  # fmt: skip
    elif req.rollout == "rule":
        if missing_rule:
            why = f"The rule uses {', '.join(missing_rule)}, which isn't a column of '{unit_table}', so nothing could account for it."
        else:
            why = ("A strict rule means everyone who meets it gets the change and nobody who meets it doesn't, so there is no comparable "
                   f"{u} who didn't get it. Ceteris's overlap check would fail and it would refuse. Hold out a random share of the {u}s who meet the rule instead.")  # fmt: skip
        out |= {
            "answerable": "no",
            "comparison": "None that Ceteris would trust: the rule itself separates the groups.",
            "why": why,
        }
    else:
        inside, outside = groups or (0, 0)
        mde = _mde(sd, inside, outside)
        enough = 2 * req.weeks <= history_weeks
        out |= {
            "answerable": "experimental",
            "comparison": (f"Before against after, for {u}s in {', '.join(req.group_values)} against everyone else. "
                           "Ceteris marks this method experimental: it trusts that both groups would have moved alike without the change, which can't be checked fully."),
            "why": (f"{inside:,} {u}s are in the group and {outside:,} aren't. Even as a fair random split, that could only detect about "
                    f"{fmt_effect(mde, binary)} ({mde / mean:.1%}) or more over {req.weeks} weeks; a dated comparison needs more. "
                    + (f"There are {history_weeks} weeks of history, enough for the before period." if enough
                       else f"There are only {history_weeks} weeks of history, too few for {req.weeks} weeks before and after.")
                    + f" A random holdout inside {', '.join(req.group_values)} would give a trustworthy answer instead."),
        }  # fmt: skip
    return out
