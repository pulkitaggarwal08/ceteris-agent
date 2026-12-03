# ruff: noqa: E501  (long user-facing messages)
"""The model chooses, code writes the SQL (launch roadmap D-A, ADR-032).

The agent fills a `TableRequest`: which table has one row per unit, where exposure to the change is logged,
which event table and window measure the outcome, which traits to keep. `compile_table` turns it into one
SELECT. Every confidently wrong agent answer so far came from a table the model built with free SQL (repeated
customers from a join, a "who got it" column built from order rows, a post-launch trait, an outcome that was
zero for everyone). Here those can't be expressed:
- every measure is its own sub-select grouped by the unit, left-joined to the unit table: one row per unit;
- the treatment comes only from `exposure`, and an event-table exposure can't be the outcome's table;
- every table and column name is checked against the schema (and must be a plain identifier: a name with a
  quote or a semicolon is rejected, never escaped); every literal is a bound parameter;
- trait windows must end by the launch; the outcome window must start on or after it; before-launch outcome
  windows must have the outcome window's length.
"""

import re
from dataclasses import dataclass, field
from datetime import date
from typing import Literal

from ceteris.schema import Contract

IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,62}$")
NUMERIC = ("INT", "REAL", "FLOA", "DOUB", "NUM", "DEC")
Literal_ = str | int | float


class Filter(Contract):
    column: str
    op: Literal["=", "!=", "in"]
    value: Literal_ | tuple[Literal_, ...]


class Window(Contract):
    start: str  # ISO date, inclusive
    end: str  # ISO date, exclusive


class Measure(Contract):
    name: str  # column name in the result
    table: str  # event table, e.g. "orders"
    unit_column: str  # e.g. "user_id"
    date_column: str  # e.g. "order_date"
    kind: Literal["count", "any", "sum"]
    value_column: str = ""  # required for "sum"
    where: tuple[Filter, ...] = ()
    window: Window


class Exposure(Contract):
    source: Literal["exposure_table", "attribute_rule", "event_table"]
    table: str
    unit_column: str
    name: str = ""  # column name for another launch's 0/1 column
    feature_column: str = ""  # exposure_table: column naming the feature
    feature: str = ""
    value_column: str = ""  # exposure_table: column holding the arm, e.g. "variation"
    treated_values: tuple[str, ...] = ()  # e.g. ("treatment", "on"); empty: any row counts
    control_values: tuple[str, ...] = ()  # when given, units with neither value are left out
    rule: tuple[
        Filter, ...
    ] = ()  # attribute_rule (columns of the unit table) or event_table filters
    date_column: str = ""  # when the unit first got it
    before: str = ""  # units that first got it on or after this date are left out


class TableRequest(Contract):
    unit_table: str  # one row per unit
    unit_column: str
    existed_before: str = ""  # keep units created before this date (uses created_column)
    created_column: str = ""
    exposure: Exposure
    outcome: Measure
    baseline: Measure | None = None
    pre_baseline: Measure | None = None
    traits: tuple[str, ...] = ()  # static columns of unit_table
    trait_measures: tuple[Measure, ...] = ()  # windows must end on or before launch_date
    other_launches: tuple[Exposure, ...] = ()  # each becomes a 0/1 column
    group_column: str = ""
    launch_date: str


TREATED = "treated"  # the compiled table's treatment column


@dataclass
class Schema:
    """Table -> column -> declared type, and the columns known to be unique per table."""

    columns: dict[str, dict[str, str]]
    unique: dict[str, set[str]] = field(default_factory=dict)  # known answers (tests, cache)
    con: object = None  # a connection to ask the rest, column by column

    def is_unique(self, table: str, column: str) -> bool:
        """Whatever the column is called: asked of the data (one count query), then cached."""
        known = self.unique.get(table, set())
        if column in known or self.con is None:
            return column in known
        n, d = self.con.execute(  # names were checked against the schema before this call
            f'select count(*), count(distinct "{column}") from "{table}"'
        ).fetchone()
        if n == d:
            self.unique.setdefault(table, set()).add(column)
        return n == d


def schema_of(con) -> Schema:
    """Read the schema of a SQLite connection. Uniqueness is checked only for the unit column a
    request names (a workspace's unit column can be called anything)."""
    tables = [
        r[0]
        for r in con.execute("select name from sqlite_master where type='table'")
        if not r[0].startswith(("_", "sqlite_"))
    ]
    cols = {
        t: {r[1]: (r[2] or "").upper() for r in con.execute(f'pragma table_info("{t}")')}
        for t in tables
    }
    return Schema(cols, {}, con)


@dataclass(frozen=True)
class TableProblem:
    field: str
    message: str
    fatal: bool = True


@dataclass
class CompiledTable:
    sql: str
    params: dict  # named bound parameters (:p0, :p1, ...)
    problems: list[TableProblem]
    columns: list[str]  # result columns, in order

    @property
    def ok(self) -> bool:
        return not any(p.fatal for p in self.problems)


def _iso(s: str) -> date | None:
    try:
        return date.fromisoformat(s)
    except (TypeError, ValueError):
        return None


class _Compiler:
    def __init__(self, req: TableRequest, schema: Schema):
        self.req, self.schema = req, schema
        self.problems: list[TableProblem] = []
        self.params: dict[str, object] = {}
        self.n_alias = 0

    def bad(self, where: str, message: str) -> None:
        self.problems.append(TableProblem(where, message))

    def name(self, where: str, s: str) -> bool:
        if not IDENT.match(s or ""):
            self.bad(where, f"'{s}' isn't a plain name (letters, digits and underscores only)")
            return False
        return True

    def table(self, where: str, t: str) -> bool:
        if not self.name(where, t):
            return False
        if t not in self.schema.columns:
            self.bad(
                where, f"there is no table '{t}' (tables: {', '.join(sorted(self.schema.columns))})"
            )
            return False
        return True

    def column(self, where: str, t: str, c: str) -> bool:
        if not self.name(where, c):
            return False
        if t in self.schema.columns and c not in self.schema.columns[t]:
            self.bad(
                where,
                f"table '{t}' has no column '{c}' (columns: {', '.join(self.schema.columns[t])})",
            )
            return False
        return True

    def lit(self, v) -> str:
        """A named bound parameter: no model text is ever pasted into the SQL."""
        key = f"p{len(self.params)}"
        self.params[key] = v
        return f":{key}"

    def alias(self, prefix: str) -> str:
        self.n_alias += 1
        return f"{prefix}{self.n_alias}"

    def filters(self, where: str, t: str, fs, alias: str = "") -> list[str]:
        out = []
        pre = f"{alias}." if alias else ""
        for f in fs:
            if not self.column(where, t, f.column):
                continue
            if f.op == "in":
                vals = f.value if isinstance(f.value, tuple) else (f.value,)
                if not vals:
                    self.bad(where, f"'{f.column} in ()' has no values")
                    continue
                out.append(f'{pre}"{f.column}" in ({", ".join(self.lit(v) for v in vals)})')
            else:
                if isinstance(f.value, tuple):
                    self.bad(where, f"'{f.column} {f.op}' takes one value, not a list")
                    continue
                out.append(f'{pre}"{f.column}" {f.op} {self.lit(f.value)}')
        return out

    def window(self, where: str, w: Window) -> tuple[date, date] | None:
        a, b = _iso(w.start), _iso(w.end)
        if a is None or b is None:
            self.bad(where, f"the window {w.start} to {w.end} isn't two dates written YYYY-MM-DD")
            return None
        if b <= a:
            self.bad(where, f"the window ends ({w.end}) on or before it starts ({w.start})")
            return None
        return a, b

    def measure(self, where: str, m: Measure) -> str | None:
        """A sub-select giving (u, v): one row per unit with events in the window."""
        ok = self.table(where, m.table) and all(
            [self.column(where, m.table, m.unit_column), self.column(where, m.table, m.date_column)]
        )
        ok = self.name(where, m.name) and ok
        if self.window(where, m.window) is None:
            ok = False
        if m.kind == "sum":
            if not m.value_column:
                self.bad(where, f"'{m.name}' adds up a value, so it needs value_column")
                ok = False
            elif self.column(where, m.table, m.value_column):
                typ = self.schema.columns.get(m.table, {}).get(m.value_column, "")
                if not any(k in typ for k in NUMERIC):
                    self.bad(
                        where,
                        f"'{m.value_column}' in '{m.table}' isn't numeric, so it can't be added up",
                    )
                    ok = False
            else:
                ok = False
        if not ok:
            return None
        agg = {"count": "count(*)", "any": "1", "sum": f'sum("{m.value_column}")'}[m.kind]
        conds = [
            f'"{m.date_column}" >= {self.lit(m.window.start)}',
            f'"{m.date_column}" < {self.lit(m.window.end)}',
        ]
        conds += self.filters(where, m.table, m.where)
        return f'select "{m.unit_column}" as u, {agg} as v from "{m.table}" where {" and ".join(conds)} group by "{m.unit_column}"'

    def exposure(self, where: str, e: Exposure) -> tuple[str, str, str] | None:
        """(treated_expr, join_sql, exclude_condition) for an exposure, given unit alias `u`."""
        req = self.req
        if e.source == "attribute_rule":
            if e.table != req.unit_table:
                self.bad(
                    where,
                    f"a rule on traits must use the unit table '{req.unit_table}', not '{e.table}'",
                )
                return None
            if not e.rule:
                self.bad(where, "a rule-based exposure needs at least one rule")
                return None
            conds = self.filters(where, e.table, e.rule, alias="u")
            return (f"case when {' and '.join(conds)} then 1 else 0 end", "", "") if conds else None
        if not (self.table(where, e.table) and self.column(where, e.table, e.unit_column)):
            return None
        if e.source == "event_table" and e.table == req.outcome.table:
            self.bad(
                where,
                f"who got the change can't come from '{e.table}', the table the outcome is measured in: "
                "use the exposure log, the send log or a rule on traits",
            )
            return None
        conds: list[str] = []
        if e.source == "exposure_table":
            if not (e.feature_column and e.feature):
                self.bad(where, "an exposure log needs feature_column and feature")
                return None
            if self.column(where, e.table, e.feature_column):
                conds.append(f'"{e.feature_column}" = {self.lit(e.feature)}')
        else:
            if not e.rule:
                self.bad(
                    where,
                    "an event-table exposure needs a filter that picks the sends, e.g. campaign = ...",
                )
                return None
            conds += self.filters(where, e.table, e.rule)
        values = (*e.treated_values, *e.control_values)
        if values and not (e.value_column and self.column(where, e.table, e.value_column)):
            self.bad(where, "treated_values or control_values need value_column")
            return None
        if e.before and not (e.date_column and self.column(where, e.table, e.date_column)):
            self.bad(where, "'before' needs date_column")
            return None
        if e.before and _iso(e.before) is None:
            self.bad(where, f"'{e.before}' isn't a date written YYYY-MM-DD")
            return None
        if any(p.fatal for p in self.problems):
            return None
        tv = (
            f'"{e.value_column}" in ({", ".join(self.lit(v) for v in e.treated_values)})'
            if e.treated_values
            else "1"
        )
        cv = (
            f'"{e.value_column}" in ({", ".join(self.lit(v) for v in e.control_values)})'
            if e.control_values
            else "0"
        )
        first = f'min("{e.date_column}")' if e.date_column else "null"
        base = " and ".join(conds) or "1"
        sub = (
            f'select "{e.unit_column}" as u, max(case when {tv} then 1 else 0 end) as t, '
            f"max(case when {cv} then 1 else 0 end) as c, {first} as f "
            f'from "{e.table}" where {base} group by "{e.unit_column}"'
        )
        alias = self.alias("x")
        join = f'left join ({sub}) {alias} on {alias}.u = u."{req.unit_column}"'
        treated = f"case when coalesce({alias}.t, 0) = 1 then 1 else 0 end"
        excl = []
        if e.control_values:  # only units logged in one of the two arms stay
            excl.append(f"({alias}.t = 1 or {alias}.c = 1)")
        if e.before:  # units that first got it later are neither treated nor comparison
            excl.append(f"({alias}.f is null or {alias}.f < {self.lit(e.before)})")
        return treated, join, " and ".join(excl)

    def compile(self) -> CompiledTable:
        req = self.req
        if not (
            self.table("unit_table", req.unit_table)
            and self.column("unit_column", req.unit_table, req.unit_column)
        ):
            return CompiledTable("", {}, self.problems, [])
        if not self.schema.is_unique(req.unit_table, req.unit_column):
            self.bad(
                "unit_column",
                f"'{req.unit_column}' isn't unique in '{req.unit_table}', so that table isn't one row per unit",
            )
        launch = _iso(req.launch_date)
        if launch is None:
            self.bad("launch_date", f"'{req.launch_date}' isn't a date written YYYY-MM-DD")
        out_w = self.window("outcome", req.outcome.window)
        if launch and out_w and out_w[0] < launch:
            self.bad(
                "outcome",
                f"the outcome window starts {req.outcome.window.start}, before the launch on {req.launch_date}",
            )
        for label, m in (("baseline", req.baseline), ("pre_baseline", req.pre_baseline)):
            if m is None:
                continue
            w = self.window(label, m.window)
            if w and out_w and (w[1] - w[0]) != (out_w[1] - out_w[0]):
                self.bad(
                    label,
                    f"the {label.replace('_', '-')} window is {(w[1] - w[0]).days} days but the outcome window is {(out_w[1] - out_w[0]).days}; they must be the same length",
                )
            if w and launch and w[1] > launch:
                self.bad(
                    label,
                    f"the {label.replace('_', '-')} window ends {m.window.end}, after the launch on {req.launch_date}",
                )
        if req.pre_baseline is not None and req.baseline is None:  # dev measurement 15 Nov (qwen)
            self.bad(
                "pre_baseline",
                "an earlier before-launch window needs a before-launch window (baseline) too; for a random test, leave both out",
            )
        for m in req.trait_measures:
            w = self.window("trait_measures", m.window)
            if w and launch and w[1] > launch:
                self.bad(
                    "trait_measures",
                    f"'{m.name}' uses data up to {m.window.end}, after the launch on {req.launch_date}: traits must be measured before the launch",
                )

        select = [f'u."{req.unit_column}" as "{req.unit_column}"']
        joins: list[str] = []
        where: list[str] = []
        names = [req.unit_column]

        def add(name: str, expr: str) -> None:
            if name in names:
                self.bad("columns", f"two result columns are both called '{name}'")
            names.append(name)
            select.append(f'{expr} as "{name}"')

        for t in (*req.traits, *([req.group_column] if req.group_column else [])):
            if self.column("traits", req.unit_table, t) and t not in names:
                names.append(t)
                select.append(f'u."{t}" as "{t}"')
        ex = self.exposure("exposure", req.exposure)
        if ex:
            treated, join, excl = ex
            add(TREATED, treated)
            joins += [join] if join else []
            where += [excl] if excl else []
        for i, other in enumerate(req.other_launches):
            o = self.exposure(f"other_launches[{i}]", other)
            nm = other.name or other.feature or f"other_launch_{i + 1}"
            if o and self.name(f"other_launches[{i}]", nm):
                add(nm, o[0])
                joins += [o[1]] if o[1] else []
        for label, m in (
            ("outcome", req.outcome),
            ("baseline", req.baseline),
            ("pre_baseline", req.pre_baseline),
            *(("trait_measures", t) for t in req.trait_measures),
        ):
            if m is None:
                continue
            sub = self.measure(label, m)
            if sub is None:
                continue
            alias = self.alias("m")
            joins.append(f'left join ({sub}) {alias} on {alias}.u = u."{req.unit_column}"')
            add(m.name, f"coalesce({alias}.v, 0)")
        if req.existed_before:
            if _iso(req.existed_before) is None:
                self.bad(
                    "existed_before", f"'{req.existed_before}' isn't a date written YYYY-MM-DD"
                )
            elif req.created_column and self.column(
                "created_column", req.unit_table, req.created_column
            ):
                where.append(f'u."{req.created_column}" < {self.lit(req.existed_before)}')
            else:
                self.bad("created_column", "existed_before needs created_column")
        sql = (
            f'select {", ".join(select)}\nfrom "{req.unit_table}" u\n'
            + "\n".join(joins)
            + (f"\nwhere {' and '.join(where)}" if where else "")
        )
        return CompiledTable(sql, {}, self.problems, names)


def compile_table(req: TableRequest, schema: Schema) -> CompiledTable:
    """One SELECT with bound parameters, plus every problem found. Run it only if `.ok`."""
    c = _Compiler(req, schema)
    out = c.compile()
    return CompiledTable(out.sql, dict(c.params), out.problems, out.columns)


def compile_metric(unit_table: str, unit_column: str, m: Measure, schema: Schema) -> CompiledTable:
    """One value per unit (zero when it had no events): the same checked sub-select a table request uses,
    for Plan mode (P4.1), which sizes a holdout from past data before any launch exists."""
    c = _Compiler(None, schema)  # type: ignore[arg-type]  # measure() never reads the request
    if not (c.table("unit_table", unit_table) and c.column("unit_column", unit_table, unit_column)):
        return CompiledTable("", {}, c.problems, [])
    if not schema.is_unique(unit_table, unit_column):
        c.bad("unit_column", f"'{unit_column}' isn't unique in '{unit_table}'")
    sub = c.measure("metric", m)
    if sub is None:
        return CompiledTable("", dict(c.params), c.problems, [])
    sql = (
        f'select u."{unit_column}" as "{unit_column}", coalesce(m.v, 0) as "{m.name}"\n'
        f'from "{unit_table}" u\nleft join ({sub}) m on m.u = u."{unit_column}"'
    )
    return CompiledTable(sql, dict(c.params), c.problems, [unit_column, m.name])


def display_sql(c: CompiledTable) -> str:
    """The compiled SQL with its values written in, for people to read. Never executed: the database
    always gets the parameterised text and the values separately."""

    def show(v) -> str:
        return repr(v) if isinstance(v, str) else str(v)

    return re.sub(r":(p\d+)\b", lambda m: show(c.params[m.group(1)]), c.sql)  # one pass
