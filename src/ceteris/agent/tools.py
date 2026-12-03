# ruff: noqa: E501  (long user-facing messages)
"""Agent-mode tools (ADR-021). Each returns a SHORT text observation for the LLM.

Hard rules, each tested:
- Query results never reach the LLM: `run_query` keeps the table here and returns only its shape,
  column names, types and null/distinct counts (no numbers, no min/max/means). The one exception is
  category labels of low-cardinality text columns (for example "treatment", "control"), needed to
  write the next query; never for small results or many-valued columns.
- SQL is read-only (single SELECT, SQLite opened mode=ro; ADR-016) and every query is kept for the
  report.
- Overlap detection is deterministic code; the LLM only decides when to call it.
- Analysis goes through the existing pipeline (`orchestrator.ask`): the rule table picks the
  method and the checks can veto. The agent only supplies the choices a person would otherwise
  confirm.
"""

import json
import re
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer

from ceteris.agent.spec import AnalysisSpec, SpecProblem, infer_timing, validate_spec
from ceteris.agent.table import TREATED, TableRequest, compile_table, display_sql, schema_of
from ceteris.agents.rollout import RolloutDraft
from ceteris.connectors import SourceDoc
from ceteris.connectors.flags import FlagError, read_growthbook
from ceteris.connectors.sql import SqlError, SQLiteSource, check_select_only
from ceteris.llm.provider import Provider
from ceteris.orchestrator import AskInputs, AutoAccept, RunResult, ask
from ceteris.redact import mask_text
from ceteris.schema import CausalQuestion, Evidence, RolloutStory
from ceteris.trace import Trace
from ceteris.workspace import exposure_log

OVERLAP_DAYS = 14  # launches within two weeks of each other count as overlapping
MAX_LABELS = 12  # text columns with at most this many distinct values show their labels ...
MIN_ROWS_FOR_LABELS = 50  # ... and only when the result has at least this many rows
MIN_LABEL_COUNT = 20  # in describe_table, every label must be shared by at least this many rows


class ToolError(ValueError):
    """Shown to the agent as the observation, so it can correct itself."""


@dataclass
class Company:
    """A company folder: company.db (SQLite), optional flags.json, docs/*.md."""

    folder: Path

    def __post_init__(self):
        self.folder = Path(self.folder)
        self.db = SQLiteSource(self.folder / "company.db")
        flags = self.folder / "flags.json"
        self.flags_text = flags.read_text() if flags.exists() else ""
        docs = (
            sorted((self.folder / "docs").glob("*.md")) if (self.folder / "docs").exists() else []
        )
        self.docs = {p.stem: p.read_text() for p in docs}
        self.docs.update(_enterprise_items(self.folder))  # ADR-022: tickets, Slack, dashboards
        # P5.2 (ADR-040): personal details are masked once, here, so the model, the quote check and the
        # report all see the same text. `masked` counts items per document.
        from ceteris.redact import mask  # noqa: PLC0415

        found = {k: mask(v) for k, v in self.docs.items()}
        self.docs = {k: m.text for k, m in found.items()}
        self.masked = {k: m.count for k, m in found.items() if m.count}
        self.logs = (
            sorted((self.folder / "logs").glob("*.log")) if (self.folder / "logs").exists() else []
        )
        self._log = exposure_log(self.folder)  # launch roadmap P3.3: no hard-coded names
        self._ids = list(self.docs)
        self._vec = TfidfVectorizer(stop_words="english") if self.docs else None
        self._mat = self._vec.fit_transform(self.docs.values()) if self.docs else None


def _log_of(company: "Company") -> dict | None:
    return getattr(company, "_log", None)


def _enterprise_items(folder: Path) -> dict[str, str]:
    """Tickets, Slack messages and dashboards as readable items keyed by a stable id."""
    items: dict[str, str] = {}
    tickets = folder / "tickets.json"
    if tickets.exists():
        for t in json.loads(tickets.read_text()):
            items[t["key"]] = (
                f"# {t['title']}\n\n{t['type']} · {t['status']} · {t['team']} team · created "
                f"{t['created']}"
                + (f" · epic {t['epic']}" if t.get("epic") else "")
                + f"\n\n{t['description']}\n"
            )
    for ch in sorted((folder / "slack").glob("*.json")) if (folder / "slack").exists() else []:
        for i, m in enumerate(json.loads(ch.read_text())):
            items[f"slack-{ch.stem}-{i + 1}"] = (
                f"# #{ch.stem} message, {m['date']}\n\n{m['author']}: {m['text']}\n"
            )
    for d in (
        sorted((folder / "dashboards").glob("*.json")) if (folder / "dashboards").exists() else []
    ):
        dash = json.loads(d.read_text())
        lines = [
            f"# Dashboard: {dash['title']}",
            "",
            f"Owner: {dash.get('owner', '')}",
            "",
            "Metrics:",
        ]
        lines += [f"- {m['name']}: {m['description']}" for m in dash.get("metrics", [])]
        lines += ["", "Tiles:"] + [f"- {x['title']} ({x['note']})" for x in dash.get("tiles", [])]
        if dash.get("weekly_orders_by_country"):
            lines += ["", "Also charts weekly orders by country (aggregates)."]
        items[f"dashboard-{d.stem}"] = "\n".join(lines) + "\n"
    return items


_UID = re.compile(r"(user_id|customer_id|email)=\S+")


def search_logs(ws: "Workspace", args: dict) -> str:
    """Daily counts of log lines containing `pattern` between two dates, plus 3 masked samples."""
    pattern = str(args.get("pattern", "")).lower().strip()
    start, end = str(args.get("start", "0000")), str(args.get("end", "9999"))
    if not pattern or not ws.company.logs:
        raise ToolError("Give a pattern to look for (and there must be log files).")
    counts: dict[str, int] = {}
    samples: list[str] = []
    for f in ws.company.logs:
        for line in f.read_text().splitlines():
            day = line[:10]
            if start <= day <= end and pattern in line.lower():
                counts[day] = counts.get(day, 0) + 1
                if len(samples) < 3:
                    samples.append(mask_text(_UID.sub(r"\1=[masked]", line)))
    if not counts:
        return f"No log lines matching '{pattern}' between {start} and {end}."
    top = sorted(counts.items(), key=lambda kv: -kv[1])[:10]
    return (
        f"{sum(counts.values()):,} matching lines on {len(counts)} days. Busiest days: "
        + ", ".join(f"{d} ({n})" for d, n in sorted(top))
        + "\nSamples (ids masked):\n"
        + "\n".join(samples)
    )


@dataclass
class Workspace:
    company: Company
    provider: Provider
    question: str
    tables: dict[str, pd.DataFrame] = field(default_factory=dict)
    queries: list[tuple[str, str]] = field(default_factory=list)  # (name, sql)
    read_texts: dict[str, str] = field(default_factory=dict)  # doc id or flag:<key> -> text
    flag_drafts: dict[str, RolloutDraft] = field(default_factory=dict)
    overlaps: list[str] = field(default_factory=list)
    result: RunResult | None = None
    analysis_args: dict | None = None
    trace: Trace = field(default_factory=Trace)
    spec: AnalysisSpec | None = None  # handoff T4: what the agent decided, editable
    spec_table: str = ""
    problems: list[SpecProblem] = field(default_factory=list)  # non-fatal: "Assumed, not checked"
    table_requests: dict[str, TableRequest] = field(default_factory=dict)  # ADR-032, by table name
    free_sql: bool = False  # config [agent] free_sql: offer run_query (the model's own SQL)
    # ADR-033 stages: what each finished stage established (code-checked), and non-fatal notes.
    launch: dict | None = None  # {feature, launch_date, source}
    rollout: dict | None = None  # {rollout_type, evidence_source, evidence_quote, drivers, ...}
    stage_notes: list[SpecProblem] = field(default_factory=list)
    second_reading: dict | None = None  # launch roadmap D-C: {agree: bool | None, reason}
    masked: dict[str, int] = field(default_factory=dict)  # P5.2: items masked per document read


def _cols(con: sqlite3.Connection, table: str) -> list[str]:
    return [r[1] for r in con.execute(f'pragma table_info("{table}")')]


def list_tables(ws: Workspace, args: dict) -> str:
    tables = ws.company.db.tables()
    out = []
    with ws.company.db._connect() as con:
        for t, cols in tables.items():
            if t.startswith("_"):
                continue
            n = con.execute(f'select count(*) from "{t}"').fetchone()[0]
            out.append(f"{t} ({n:,} rows): {', '.join(cols)}")
    return "Tables:\n" + "\n".join(out)


def describe_table(ws: Workspace, args: dict) -> str:
    table = str(args.get("table", ""))
    tables = ws.company.db.tables()
    if table not in tables:
        raise ToolError(
            f"No table '{table}'. Tables: {', '.join(t for t in tables if t[0] != '_')}"
        )
    desc = {}
    if "_columns" in tables:
        with ws.company.db._connect() as con:
            desc = dict(
                con.execute(
                    "select column_name, description from _columns where table_name = ?", (table,)
                ).fetchall()
            )
    lines = []
    with ws.company.db._connect() as con:
        for c in tables[table]:
            line = f"- {c}: {(desc.get(c) or '(no description)')}"
            # Category labels, only if few and each shared by many rows (never one person's value).
            rows = con.execute(
                f'select "{c}", count(*) from "{table}" where typeof("{c}") = \'text\' '
                f"group by 1 order by 2 desc limit {MAX_LABELS + 1}"
            ).fetchall()
            if rows and len(rows) <= MAX_LABELS and min(n for _, n in rows) >= MIN_LABEL_COUNT:
                line += f" (labels: {', '.join(str(v) for v, _ in rows)})"
            lines.append(line)
    return f"{table} columns:\n" + "\n".join(lines)


def search_docs(ws: Workspace, args: dict) -> str:
    """Keyword search (TF-IDF) over every text source. Not embeddings."""
    query = str(args.get("query", "")).strip()
    if not query or ws.company._vec is None:
        raise ToolError("Give a non-empty query (or there are no documents).")
    scores = (ws.company._mat @ ws.company._vec.transform([query]).T).toarray().ravel()
    best = scores.argsort()[::-1][:8]
    hits = []
    for i in best:
        if scores[i] <= 0:
            continue
        doc_id = ws.company._ids[i]
        lines = ws.company.docs[doc_id].splitlines()
        title = lines[0].lstrip("# ").strip() if lines else doc_id
        meta = next((x for x in lines[1:4] if x.strip()), "")[:90]  # type, status, date if any
        hits.append(f"- {doc_id}: {title}" + (f" ({meta})" if meta else ""))
    return "Matching documents:\n" + ("\n".join(hits) if hits else "(none)")


def read_doc(ws: Workspace, args: dict) -> str:
    doc_id = str(args.get("doc_id", "")).removesuffix(".md")
    if doc_id not in ws.company.docs:
        raise ToolError(f"No document '{doc_id}'. Use search_docs first.")
    text = ws.company.docs[doc_id]
    ws.read_texts[doc_id] = text
    if ws.company.masked.get(doc_id):
        ws.masked[doc_id] = ws.company.masked[doc_id]
    return text[:2500]


def read_flag(ws: Workspace, args: dict) -> str:
    feature = str(args.get("feature", ""))
    if not ws.company.flags_text:
        raise ToolError("This company has no flag export.")
    try:
        reading = read_growthbook(ws.company.flags_text, feature)
    except FlagError as e:
        raise ToolError(str(e)) from e
    from ceteris.redact import mask  # noqa: PLC0415

    m = mask(reading.doc.text)
    if m.count:
        ws.masked[f"flag:{feature}"] = m.count
    ws.read_texts[f"flag:{feature}"] = m.text
    ws.flag_drafts[feature] = reading.draft
    return f"{m.text}\n{reading.draft.explanation}"


_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,40}$")


def run_query(ws: Workspace, args: dict) -> str:
    """Runs one read-only SELECT and keeps the result here. The LLM sees only its shape."""
    name, sql = str(args.get("name", "")), str(args.get("sql", ""))
    if not _NAME.match(name):
        raise ToolError("Give the result a short name (letters, digits, underscores).")
    if not ws.free_sql:
        raise ToolError(
            "run_query is off: describe the table with propose_table and code writes the SQL "
            "(an expert can turn the AI's own SQL on in config.toml, [agent] free_sql = true)."
        )
    try:
        res = ws.company.db.run(sql)
    except SqlError as e:
        raise ToolError(str(e)) from e
    ws.tables[name] = res.df
    ws.table_requests.pop(name, None)
    ws.queries.append((name, res.sql))
    return _shape(name, res.df)


def _shape(name: str, df: pd.DataFrame) -> str:
    cols = []
    for c in df.columns:
        kind = "number" if pd.api.types.is_numeric_dtype(df[c]) else "text"
        info = f"{c} ({kind}, {df[c].nunique():,} distinct, {int(df[c].isna().sum())} empty"
        # Category labels ("treatment", "IN") are needed to write the next query. Only for text
        # columns with few labels over many rows, so no individual's value can show; never numbers.
        if kind == "text" and df[c].nunique() <= MAX_LABELS and len(df) >= MIN_ROWS_FOR_LABELS:
            labels = sorted(str(v) for v in df[c].dropna().unique())
            info += "; labels: " + ", ".join(labels)
        cols.append(info + ")")
    return f"Stored '{name}': {len(df):,} rows. Columns: " + "; ".join(cols)


def propose_table(ws: Workspace, args: dict) -> str:
    """ADR-032: the agent describes the analysis table; code writes, runs and checks the SQL. The table
    is accepted only when it is usable: one row per unit, both groups present, an outcome that varies."""
    name = str(args.pop("name", "") or "analysis")
    if not _NAME.match(name):
        raise ToolError("Give the table a short name (letters, digits, underscores).")
    body = args.get("request", args)
    try:
        req = TableRequest.model_validate(body)
    except ValueError as e:
        raise ToolError(f"The table request doesn't fit the form: {_plain_errors(e)}") from e
    with ws.company.db._connect() as con:
        compiled = compile_table(req, schema_of(con))
    if not compiled.ok:
        raise ToolError(
            "; ".join(f"{p.field}: {p.message}" for p in compiled.problems if p.fatal) + "."
        )
    try:
        res = ws.company.db.run(compiled.sql, params=compiled.params)
    except SqlError as e:
        raise ToolError(str(e)) from e
    df = res.df
    n_on = int((df[TREATED] == 1).sum())
    unusable = []
    if n_on == 0:
        unusable.append("nobody in the table got the change (check the feature name and values)")
    if n_on == len(df):
        unusable.append("everybody in the table got the change, so there is no comparison group")
    if df[req.outcome.name].nunique() < 2:
        unusable.append(
            f"'{req.outcome.name}' is the same for everyone (check the window and filters)"
        )
    if unusable:
        raise ToolError("The table was built but can't be analysed: " + "; ".join(unusable) + ".")
    ws.tables[name] = df
    ws.table_requests[name] = req
    ws.queries.append((name, display_sql(compiled)))
    return (
        _shape(name, df)
        + f". {n_on:,} got the change and {len(df) - n_on:,} didn't. The column for who got it is "
        f"'{TREATED}'; the outcome is '{req.outcome.name}'."
    )


def _plain_errors(e: ValueError) -> str:
    errs = getattr(e, "errors", lambda: [])()
    if not errs:
        return str(e)[:300]
    return "; ".join(
        f"{'.'.join(map(str, x.get('loc', ())))}: {x.get('msg', '')}" for x in errs[:6]
    )


def overlap(ws: Workspace, args: dict) -> str:
    """Other launches reaching the same units within OVERLAP_DAYS of this one (deterministic)."""
    t = str(args.get("table", ""))
    unit, feat, when = (
        str(args.get(k, "")) for k in ("unit_column", "feature_column", "date_column")
    )
    feature = str(args.get("feature", ""))
    tables = ws.company.db.tables()
    if t not in tables or not {unit, feat, when} <= set(tables[t]):
        raise ToolError("Give the exposure table and its unit, feature and date column names.")
    with ws.company.db._connect() as con:
        df = pd.read_sql_query(
            f'select "{unit}" as u, "{feat}" as f, "{when}" as d from "{t}"', con
        )
    mine = df[df.f == feature]
    if mine.empty:
        raise ToolError(f"No exposures for '{feature}' in {t}.")
    start = pd.to_datetime(mine.d).min()
    users = set(mine.u)
    lines = []
    for other, g in df[df.f != feature].groupby("f"):
        gap = abs((pd.to_datetime(g.d).min() - start).days)
        shared = len(users & set(g.u)) / len(users)
        if gap <= OVERLAP_DAYS and shared > 0:
            lines.append(
                f"- '{other}' started {gap} days apart and reached {shared:.0%} of the units "
                f"exposed to '{feature}'"
            )
    ws.overlaps = lines
    if not lines:
        return f"No other launch in {t} reached the same units within {OVERLAP_DAYS} days."
    return (
        f"Overlapping launches for '{feature}':\n"
        + "\n".join(lines)
        + "\nAn overlapping launch can be mistaken for this one's effect. If its exposure isn't "
        "caused by this launch, add an indicator for it as a covariate."
    )


def _plain(s: str) -> str:
    """Words only: formatting marks (backticks, asterisks) and spacing don't count as a change."""
    return " ".join(s.replace("`", "").replace("*", "").split())


def _as_list(x) -> list[str]:
    if isinstance(x, str):
        return [s.strip() for s in x.split(",") if s.strip()]
    return [str(s) for s in (x or [])]


def _flag_rule(ws: Workspace, feature: str) -> tuple[str, float | None, tuple[str, ...]]:
    """What a read flag says: (rollout type, stated split, attributes it targets). Empty if unread."""
    flag = ws.flag_drafts.get(feature)
    if flag is None:
        return "", None, ()
    kind = flag.story.assignment_type
    split = None
    try:
        feats = json.loads(ws.company.flags_text)
        rules = feats.get("features", feats)[feature].get("rules", [])
        for r in rules:
            if "variations" in r:
                w = r.get("weights") or [1 / len(r["variations"])] * len(r["variations"])
                split = float(w[-1]) * float(r.get("coverage", 1))
            elif "force" in r and r.get("coverage", 1) < 1:
                split = float(r["coverage"])
    except (ValueError, KeyError, TypeError):
        pass
    if kind == "targeted":  # a forced rule on attributes: the whole group got it on a date
        return "staggered", None, tuple(flag.story.selection_on)
    return kind, split, ()


def _unit_column(df: pd.DataFrame, given: str) -> str:
    """The column with one row per unit: the one named if it's a column, else the table's id column."""
    if given in df.columns:
        return given
    ids = [c for c in df.columns if str(c).lower() == "id" or str(c).lower().endswith("_id")]
    return str(ids[0]) if ids else given


def build_spec(ws: Workspace, args: dict) -> tuple[AnalysisSpec, list[SpecProblem]]:
    """The agent's choices as an AnalysisSpec; the flag, when read, decides the rollout type."""
    name = str(args.get("dataset", ""))
    if name not in ws.tables:
        raise ToolError(f"No stored table '{name}'. Stored: {', '.join(ws.tables) or 'none'}.")
    kind = str(args.get("rollout_type", ""))
    if kind not in ("randomized", "opt_in", "targeted", "staggered", "unknown"):
        raise ToolError("rollout_type must be randomized, opt_in, targeted, staggered or unknown.")
    notes: list[SpecProblem] = []
    feature = str(args.get("feature", ""))
    named_a_column = feature in map(str, ws.tables[name].columns) or feature == args.get(
        "treatment"
    )
    if feature not in ws.flag_drafts and len(ws.flag_drafts) == 1 and named_a_column:
        # The agent named a column instead of the launch (seen in dev round 1); one flag was read,
        # so that's the launch. Recorded under "Assumed, not checked".
        only = next(iter(ws.flag_drafts))
        notes.append(
            SpecProblem(
                "feature", f"'{feature}' isn't a flag; used the one flag read, '{only}'", False
            )
        )
        feature = only
    flag_kind, split, flag_attrs = _flag_rule(ws, feature)
    if flag_kind and flag_kind != kind:
        notes.append(
            SpecProblem(
                "rollout_type",
                f"set to '{flag_kind}' from the flag's rule (agent said '{kind}')",
                False,
            )
        )
        kind = flag_kind
    drivers = _as_list(args.get("drivers"))
    group_by: tuple[str, ...] = ()
    if kind == "staggered":
        # The attributes that define the group can't be adjusted for (nobody inside it was left out).
        group_by = tuple(dict.fromkeys([*drivers, *flag_attrs]))
        drivers = []
    sql = next((s for n, s in reversed(ws.queries) if n == name), "")
    with ws.company.db._connect() as con:
        covs = tuple(infer_timing(con, sql, c) for c in _as_list(args.get("covariates")))
    window = args.get("outcome_window") or ("", "")
    try:
        spec = AnalysisSpec(
            question=ws.question,
            feature=feature,
            dataset_sql=sql,
            unit=_unit_column(ws.tables[name], str(args.get("unit", ""))),
            treatment=str(args.get("treatment", "")),
            outcome=str(args.get("outcome", "")),
            estimand="ATE" if kind == "randomized" else str(args.get("estimand", "ATT")),
            outcome_window=(str(window[0]), str(window[1])) if len(window) == 2 else ("", ""),
            launch_date=str(args.get("launch_date", "")),
            rollout_type=kind,
            stated_split=split,
            group=str(args.get("group", "") or ""),
            baseline=str(args.get("baseline", "") or ""),
            pre_baseline=str(args.get("pre_baseline", "") or ""),
            drivers=tuple(drivers),
            group_defined_by=group_by,
            covariates=covs,
            evidence_source=str(args.get("evidence_source", ""))
            .removeprefix("doc:")
            .removeprefix("docs/"),
            evidence_quote=str(args.get("evidence_quote", "")),
        )
    except ValueError as e:
        raise ToolError(str(e)) from e
    return spec, notes


def run_spec(ws: Workspace, spec: AnalysisSpec, provider, llm_report: bool) -> RunResult:
    """The fixed pipeline on a validated spec. With llm_report=False it makes no model call."""
    df = ws.tables[ws.spec_table]
    q = CausalQuestion(
        treatment=spec.treatment,
        outcome=spec.outcome,
        unit=spec.unit.removesuffix("_id").replace("user", "customer")
        or "unit",  # a word, not a column
        estimand=spec.estimand,
        baseline=spec.baseline,
        pre_baseline=spec.pre_baseline,
        group=spec.group,
    )
    ev = (
        (Evidence(source="text", url_or_path=spec.evidence_source, quote=spec.evidence_quote),)
        if spec.rollout_type != "unknown"
        else ()
    )
    story = RolloutStory(
        assignment_type=spec.rollout_type,
        evidence=ev,
        selection_on=spec.drivers,
        stated_split=spec.stated_split,
    )
    missing = tuple(
        d for d in spec.drivers if d.lower() not in {str(c).lower() for c in df.columns}
    )
    draft = RolloutDraft(story, "set by the agent", (), missing, 1, 0, 0)
    docs = [
        SourceDoc("flags" if k.startswith("flag:") else "text", "notes", k, k, v)
        for k, v in ws.read_texts.items()
    ]
    inputs = AskInputs(
        question=spec.question,
        df=df,
        notes=docs,
        data_name=f"agent query '{ws.spec_table}'",
        flag=draft,
        baseline=spec.baseline,
        pre_baseline=spec.pre_baseline,
        preset_question=q,
        preset_covariates=[c.column for c in spec.covariates],
        llm_report=llm_report,
        placebo_where=(
            "the number from before the launch was used to compare the groups instead"
            if any(c.kind == "before_launch" for c in spec.covariates)
            else "the table has a number from before the launch, but this check doesn't use it here"
            if spec.baseline
            else "the table had no number measured before the change to test on"
        ),
    )
    return ask(inputs, provider, AutoAccept(), ws.trace)


def _overlap_notes(ws: Workspace, spec: AnalysisSpec) -> list[SpecProblem]:
    """Overlap detection always runs (handoff T4), on any table that logs feature exposures. A feature
    that isn't in that log (an email or push campaign) simply has no overlap data."""
    if not spec.feature:
        return []
    log = _log_of(ws.company)
    if not log:
        return []
    ws.overlaps = []  # never reuse lines left over from an earlier overlap call on another feature
    try:
        overlap(
            ws,
            {"table": log["table"], "unit_column": log["unit"], "feature_column": log["feature"],
             "date_column": log["date"], "feature": spec.feature},
        )  # fmt: skip
    except ToolError:
        return []
    covered = " ".join(c.column.lower() for c in spec.covariates)
    out = []
    for line in ws.overlaps:
        other = line.split("'")[1] if "'" in line else ""
        words = {w for w in other.lower().split("_") if len(w) >= 3}
        if other and not any(w in covered for w in words):
            out.append(
                SpecProblem(
                    "covariates",
                    f"another launch overlaps and isn't adjusted for: {line.strip('- ')}",
                    False,
                )
            )
    return out


NOT_TREATED = ("control", "off", "false", "0")


def _unit_key(v) -> str:
    """One spelling per id: 17, 17.0 and "17" all become "17"; text ids stay as they are."""
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v).strip()


def _exposure_problem(ws: Workspace, spec: AnalysisSpec, df: pd.DataFrame) -> SpecProblem | None:
    """The treatment column must agree with the exposure log, when the feature is in one (ADR-029).

    Found in held-out eval 2: a treatment built from order rows inside a GROUP BY meant "in the market
    *and* had a recent order" (728 of 6,186 exposed customers marked as getting it), and every check
    passed. Comparing with the log catches that and any other mislabelled table. A feature that isn't
    in the log (an email or SMS campaign) isn't checked."""
    if not spec.feature or spec.treatment not in df.columns or spec.unit not in df.columns:
        return None
    log = _log_of(ws.company)
    if not log:
        return None
    table = log["table"]
    ex = (spec.table_request or {}).get("exposure") or {}
    if ex.get("source") == "exposure_table" and ex.get("table") == table:
        return None  # compiled from this very log (ADR-032): they agree by construction
    until = spec.outcome_window[1] or "9999-12-31"
    controls = tuple(str(c).lower() for c in (log.get("control_values") or NOT_TREATED))
    arm = (
        f' and lower("{log["variation"]}") not in ({",".join("?" * len(controls))})'
        if log["variation"]
        else ""
    )
    with ws.company.db._connect() as con:
        rows = con.execute(
            f'select "{log["unit"]}", min("{log["date"]}") from "{table}" where "{log["feature"]}" = ?'
            f'{arm} and "{log["date"]}" < ? group by "{log["unit"]}"',
            (spec.feature, *(controls if log["variation"] else ()), until),
        ).fetchall()
    if not rows:
        return None
    logged = {_unit_key(u) for u, _ in rows}  # ids may be numbers or text ("A17"): compare as text
    units = df[spec.unit].map(_unit_key)
    on = df[spec.treatment] == df[spec.treatment].max()  # the "got it" value: 1 / True / larger
    marked = set(units[on])
    present = set(units)
    expected = logged & present
    if not expected:
        return SpecProblem(
            "treatment",
            f"none of the units the exposure log ('{table}') lists as getting '{spec.feature}' are in "
            "the table",
            True,
        )
    missed = len(expected - marked) / len(expected)
    extra = len(marked - logged) / max(len(marked), 1)
    if missed <= 0.1 and extra <= 0.1:
        return None
    first, last = min(d for _, d in rows), max(d for _, d in rows)
    return SpecProblem(
        "treatment",
        f"'{spec.treatment}' disagrees with the exposure log: '{table}' lists {len(expected):,} units in "
        f"this table as getting '{spec.feature}' (first seen {first} to {last}), but "
        f"'{spec.treatment}' marks {len(marked):,} as getting it, {len(marked & logged):,} of them in the "
        "log. Build the treatment from the exposure log, one row per unit (never from event rows), and "
        "drop or count units that got it later in the window",
        True,
    )


def verdict_text(res: RunResult) -> str:
    v = res.verdict
    if v is None:
        return f"No analysis: {res.error}"
    checks = ", ".join(f"{c.name}={c.status}" for c in v.checks)
    if v.label == "refused":
        return f"Refused: {v.refusal.reason}. Checks: {checks or 'none ran'}."
    e = v.estimate
    return (
        f"Answer: {e.value:.4g} ({e.estimand}), 95% range {e.ci_low:.4g} to {e.ci_high:.4g}; n = "
        f"{e.n_treated:,} got it, {e.n_control:,} didn't. Method: {v.method.method}. Checks: {checks}."
    )


def analyze(ws: Workspace, args: dict) -> str:
    """Builds the AnalysisSpec, validates it in code, and runs the fixed pipeline (handoff T4)."""
    spec, notes = build_spec(ws, args)
    if spec.rollout_type != "unknown":
        text = ws.read_texts.get(spec.evidence_source.removesuffix(".md"))
        if text is None:
            raise ToolError(
                f"evidence_source '{spec.evidence_source}' hasn't been read. Read a document or flag "
                f"first; read so far: {', '.join(ws.read_texts) or 'nothing'}."
            )
        if _plain(spec.evidence_quote) not in _plain(text):
            raise ToolError("evidence_quote must be copied word for word from evidence_source.")
    name = str(args.get("dataset", ""))
    problems = validate_spec(spec, ws.tables[name])
    if not any(p.fatal for p in problems):
        exposure = _exposure_problem(ws, spec, ws.tables[name])
        problems += [exposure] if exposure else []
    fatal = [p for p in problems if p.fatal]
    if fatal:
        raise ToolError("; ".join(f"{p.field}: {p.message}" for p in fatal) + ".")
    ws.spec_table = name
    try:
        res = run_spec(ws, spec, ws.provider, llm_report=True)
    except Exception as e:  # noqa: BLE001 - report any pipeline error to the agent
        raise ToolError(f"{type(e).__name__}: {e}"[:400]) from e
    ws.spec, ws.result = spec, res
    ws.problems = [*notes, *problems, *_overlap_notes(ws, spec)]
    ws.analysis_args = {
        **spec.model_dump(mode="json"),
        "covariates": [c.column for c in spec.covariates],
    }
    return verdict_text(res)


class _NoModel:
    """A provider that refuses every call: re-running an edited spec must not use the model."""

    model = "none"

    def complete(self, system, prompt, schema):
        raise RuntimeError("re-running an edited analysis must not call the model")


def rerun(ws: Workspace, spec: AnalysisSpec) -> tuple[RunResult | None, list[SpecProblem]]:
    """Re-run the pipeline on a person-edited spec, in code only. Returns (result, problems)."""
    if ws.spec_table not in ws.tables:
        return None, [SpecProblem("dataset", "the analysis table is no longer loaded", True)]
    old = ws.table_requests.get(ws.spec_table)
    if spec.table_request is not None and (
        old is None or spec.table_request != old.model_dump(mode="json")
    ):
        from ceteris.agent.stages import recompile  # noqa: PLC0415 - stages imports this module

        spec, problems = recompile(ws, spec)
        if spec is None:
            return None, problems
    problems = validate_spec(spec, ws.tables[ws.spec_table])
    if not any(p.fatal for p in problems):
        exposure = _exposure_problem(ws, spec, ws.tables[ws.spec_table])
        problems += [exposure] if exposure else []
    if any(p.fatal for p in problems):
        return None, problems
    res = run_spec(ws, spec, _NoModel(), llm_report=False)
    ws.spec, ws.result = spec, res
    ws.problems = [*problems, *_overlap_notes(ws, spec)]
    ws.analysis_args = {
        **spec.model_dump(mode="json"),
        "covariates": [c.column for c in spec.covariates],
    }
    return res, ws.problems


TOOLS = {
    "list_tables": (list_tables, "{}", "List tables with row counts and columns."),
    "describe_table": (describe_table, '{"table": "..."}', "Column meanings for one table."),
    "search_docs": (
        search_docs,
        '{"query": "..."}',
        "Keyword search over tickets, wiki pages, Slack messages and dashboards.",
    ),
    "read_doc": (read_doc, '{"doc_id": "..."}', "Read one ticket, page, message or dashboard."),
    "search_logs": (
        search_logs,
        '{"pattern": "...", "start": "YYYY-MM-DD", "end": "YYYY-MM-DD"}',
        "Count server log lines matching a pattern per day (ids masked), e.g. errors or outages.",
    ),
    "read_flag": (read_flag, '{"feature": "..."}', "Read a feature flag's targeting rules."),
    "run_query": (
        run_query,
        '{"name": "...", "sql": "select ..."}',
        "Run one read-only SELECT; the result is stored under the name. You see only its shape.",
    ),
    "propose_table": (
        propose_table,
        '{"name": "analysis", "request": {<TableRequest>}}',
        "Describe the analysis table; code writes and runs the SQL and returns its shape.",
    ),
    "overlap": (
        overlap,
        '{"table": "...", "unit_column": "...", "feature_column": "...", "date_column": "...", '
        '"feature": "..."}',
        "Find other launches that reached the same units at about the same time.",
    ),
    "analyze": (
        analyze,
        '{"dataset": "...", "feature": "...", "unit": "<column with one row per unit>", "treatment": "...", '
        '"outcome": "...", "estimand": "ATE|ATT", "rollout_type": "randomized|opt_in|targeted|staggered|unknown", '
        '"evidence_source": "doc id or flag:<key>", "evidence_quote": "...", "drivers": [...], '
        '"covariates": [...], "baseline": "", "pre_baseline": "", "group": "<column naming launch groups>", '
        '"launch_date": "YYYY-MM-DD", "outcome_window": ["YYYY-MM-DD", "YYYY-MM-DD"]}',
        "Run the fixed causal pipeline on a stored table. Code checks your choices first.",
    ),
    "finish": (None, '{"summary": "..."}', "Stop and hand over to the report."),
}


def call(ws: Workspace, tool: str, args_json: str) -> str:
    try:
        args = json.loads(args_json or "{}")
        if not isinstance(args, dict):
            raise ValueError
    except ValueError:
        return "Error: args_json must be a JSON object."
    fn = TOOLS[tool][0]
    try:
        return fn(ws, args)
    except ToolError as e:
        return f"Error: {e}"


__all__ = ["Company", "Workspace", "TOOLS", "call", "check_select_only"]
