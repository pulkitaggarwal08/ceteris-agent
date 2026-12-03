# ruff: noqa: E501  (long user-facing messages)
"""The tools that end each stage of a run (launch roadmap D-B, ADR-033).

A run moves through fixed stages: find the launch → settle the rollout → define the table → analyse → explain.
Each stage ends only when code has checked what it must produce; the model never decides whether the analysis
ran. `analyse` is code, not a tool.
"""

import re
from datetime import date

from ceteris.agent.spec import AnalysisSpec, ColumnTiming, SpecProblem, validate_spec
from ceteris.agent.table import TREATED, TableRequest
from ceteris.agent.tools import (
    ToolError,
    Workspace,
    _exposure_problem,
    _flag_rule,
    _overlap_notes,
    _plain,
    build_spec,
    propose_table,
    read_doc,
    read_flag,
    run_spec,
)

ROLLOUT_TYPES = ("randomized", "opt_in", "targeted", "staggered", "unknown")


def found_launch(ws: Workspace, args: dict) -> str:
    """Stage 'find' ends here: what changed, when, and the source that says so."""
    feature = str(args.get("feature", "")).strip()
    when = str(args.get("launch_date", "")).strip()
    source = str(args.get("source", "")).strip().removesuffix(".md")
    if not feature:
        raise ToolError(
            "Name the change: its flag key, or the campaign or feature name the documents use."
        )
    try:
        date.fromisoformat(when)
    except ValueError as e:
        raise ToolError(f"launch_date '{when}' isn't a date written YYYY-MM-DD.") from e
    opened = ""
    if source not in ws.read_texts:
        # ADR-043: a cited source the model hasn't opened is opened here, and kept only if it states the
        # launch date. On 19 Nov the random-test run cited the release notes one step before reading them
        # and ran out of steps; this keeps "the source must say so" and saves that step.
        text = _open_cited(ws, source)
        if text is None:
            raise ToolError(
                f"source '{source}' hasn't been read. Read the document or flag that names the launch first; "
                f"read so far: {', '.join(ws.read_texts) or 'nothing'}."
            )
        if not mentions_date(text, date.fromisoformat(when)):
            raise ToolError(
                f"You hadn't read '{source}', so it was opened for you, but it doesn't mention {when}. "
                f"What it says:\n{text[:1500]}"
            )
        opened = f" ('{source}' was opened for you and gives that date.)"
    ws.launch = {"feature": feature, "launch_date": when, "source": source}
    return f"Recorded: '{feature}', launched {when}, from {source}.{opened}"


def mentions_date(text: str, d: date) -> bool:
    """True if `text` states `d`: as 2026-05-04, or with the month in words ("04 May", "May 4", "4 May 2026")."""
    if d.isoformat() in text:
        return True
    month = d.strftime("%B")
    mon = f"(?:{month}|{month[:3]})"
    day = f"0?{d.day}"
    pattern = (
        rf"(?<![\w]){day}(?:st|nd|rd|th)?[\s-]+{mon}\b|\b{mon}\.?\s+{day}(?:st|nd|rd|th)?(?!\d)"
    )
    return re.search(pattern, text, flags=re.IGNORECASE) is not None


def _open_cited(ws: Workspace, source: str) -> str | None:
    """Opens a cited document or flag exactly as read_doc/read_flag do; None if there is no such source."""
    try:
        if source.startswith("flag:"):
            read_flag(ws, {"feature": source.removeprefix("flag:")})
        else:
            read_doc(ws, {"doc_id": source})
    except ToolError:
        return None
    return ws.read_texts.get(source)


def propose_rollout(ws: Workspace, args: dict) -> str:
    """Stage 'rollout' ends here. The quote must be word for word; a read flag's rule decides the type."""
    kind = str(args.get("rollout_type", ""))
    if kind not in ROLLOUT_TYPES:
        raise ToolError(f"rollout_type must be one of: {', '.join(ROLLOUT_TYPES)}.")
    source = str(args.get("evidence_source", "")).strip().removeprefix("doc:").removesuffix(".md")
    quote = str(args.get("evidence_quote", ""))
    drivers = [str(d) for d in (args.get("drivers") or [])]
    notes: list[SpecProblem] = []
    if kind != "unknown":
        # ADR-044: as in found_launch (ADR-043), an unread source is opened here; the quote check below still
        # applies word for word. Dev round 4 (19 Nov) stalled once on a Slack message seen only as a snippet.
        text = ws.read_texts.get(source)
        if text is None:
            text = _open_cited(ws, source)
        if text is None:
            raise ToolError(
                f"evidence_source '{source}' hasn't been read; read so far: {', '.join(ws.read_texts) or 'nothing'}."
            )
        if not quote or _plain(quote) not in _plain(text):
            raise ToolError("evidence_quote must be copied word for word from evidence_source.")
    feature = (ws.launch or {}).get("feature", "")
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
    group_by: list[str] = []
    if kind == "staggered":  # the attributes that defined the group can't be adjusted for
        group_by = list(dict.fromkeys([*drivers, *flag_attrs]))
        drivers = []
    ws.rollout = {
        "rollout_type": kind,
        "evidence_source": source,
        "evidence_quote": quote,
        "drivers": drivers,
        "group_defined_by": group_by,
        "stated_split": split,
        "from_flag": bool(flag_kind),
    }
    ws.stage_notes += notes
    said = f"Recorded rollout: {kind}"
    said += f" (from the flag's rule; you said '{args.get('rollout_type')}')" if notes else ""
    if drivers:
        said += f"; decided by: {', '.join(drivers)}"
    if group_by:
        said += f"; the group was defined by {', '.join(group_by)} (not adjusted for)"
    return said + "."


def spec_from_table(ws: Workspace, name: str) -> tuple[AnalysisSpec, list[SpecProblem]]:
    """The AnalysisSpec for a compiled table: every field from the stages, none typed by the model."""
    req: TableRequest = ws.table_requests[name]
    ro = ws.rollout or {}
    notes: list[SpecProblem] = []
    group_by = set(ro.get("group_defined_by", []))
    covs: list[ColumnTiming] = []
    for t in req.traits:
        if t == req.group_column:
            continue
        if t in group_by:
            notes.append(
                SpecProblem(
                    "covariates", f"'{t}' defined the launch group, so it isn't adjusted for", False
                )
            )
            continue
        covs.append(ColumnTiming(column=t, kind="static"))
    covs += [
        ColumnTiming(column=m.name, kind="before_launch", source_date_column=m.date_column)
        for m in req.trait_measures
    ]
    covs += [
        ColumnTiming(column=o.name or o.feature, kind="unverified") for o in req.other_launches
    ]
    found = (ws.launch or {}).get("launch_date", "")
    if found and found != req.launch_date:
        notes.append(
            SpecProblem(
                "launch_date",
                f"the table uses launch date {req.launch_date}; the documents said {found}",
                False,
            )
        )
    kind = ro.get("rollout_type", "unknown")
    spec = AnalysisSpec(
        question=ws.question,
        feature=(ws.launch or {}).get("feature", ""),
        dataset_sql=dict(ws.queries).get(name, ""),
        unit=req.unit_column,
        treatment=TREATED,
        outcome=req.outcome.name,
        estimand="ATE" if kind == "randomized" else "ATT",
        outcome_window=(req.outcome.window.start, req.outcome.window.end),
        launch_date=req.launch_date,
        rollout_type=kind,
        stated_split=ro.get("stated_split"),
        group=req.group_column,
        baseline=req.baseline.name if req.baseline else "",
        pre_baseline=req.pre_baseline.name if req.pre_baseline else "",
        drivers=tuple(ro.get("drivers", [])),
        group_defined_by=tuple(ro.get("group_defined_by", [])),
        covariates=tuple(covs),
        evidence_source=ro.get("evidence_source", ""),
        evidence_quote=ro.get("evidence_quote", ""),
        table_request=req.model_dump(mode="json"),
    )
    return spec, notes


def accept_table(ws: Workspace, spec: AnalysisSpec, name: str, notes: list[SpecProblem]) -> str:
    """The table stage succeeds only when the spec validates and the exposure log agrees."""
    df = ws.tables[name]
    problems = validate_spec(spec, df)
    if not any(p.fatal for p in problems):
        exposure = _exposure_problem(ws, spec, df)
        problems += [exposure] if exposure else []
    fatal = [p for p in problems if p.fatal]
    if fatal:
        ws.tables.pop(name, None)
        raise ToolError(
            "The table can't be analysed: "
            + "; ".join(f"{p.field}: {p.message}" for p in fatal)
            + "."
        )
    ws.spec, ws.spec_table = spec, name
    ws.stage_notes += [*notes, *problems]
    return "Table accepted. Code runs the analysis next."


def define_table(ws: Workspace, args: dict) -> str:
    """Stage 'table' ends here (ADR-032): compile, run, check usability, then validate as a spec."""
    name = str(args.get("name", "") or "analysis")
    ro = ws.rollout or {}
    body = args.get("request", args)
    if (
        ro.get("rollout_type") == "staggered"
        and isinstance(body, dict)
        and not body.get("group_column")
    ):
        # Without it the group check (ADR-023) can't run, and drift between groups would go untested.
        options = ", ".join(ro.get("group_defined_by", [])) or "the market or platform column"
        raise ToolError(
            "This launch went to whole groups on a date, so the table needs group_column: the column naming "
            f"each unit's group (for example {options}). Ceteris compares the result with ordinary "
            "differences between groups that didn't get it."
        )
    shape = propose_table(ws, dict(args))
    spec, notes = spec_from_table(ws, name)
    return shape + "\n" + accept_table(ws, spec, name, notes)


def use_query_table(ws: Workspace, args: dict) -> str:
    """Expert mode only (config [agent] free_sql): use a table the AI built with its own SQL."""
    if not ws.free_sql:
        raise ToolError("Expert SQL mode is off; use propose_table.")
    ro, launch = ws.rollout or {}, ws.launch or {}
    merged = {
        **args,
        "feature": launch.get("feature", ""),
        "rollout_type": ro.get("rollout_type", "unknown"),
        "evidence_source": ro.get("evidence_source", ""),
        "evidence_quote": ro.get("evidence_quote", ""),
        "drivers": ro.get("drivers", []) + ro.get("group_defined_by", []),
        "launch_date": args.get("launch_date") or launch.get("launch_date", ""),
    }
    spec, notes = build_spec(ws, merged)
    notes.append(
        SpecProblem(
            "dataset",
            "table written by the AI's own SQL (expert mode), not compiled by code",
            False,
        )
    )
    return accept_table(ws, spec, str(args.get("dataset", "")), notes)


def analyse(ws: Workspace) -> str:
    """Stage 'analyse': code, always, once the table stage succeeded."""
    spec = ws.spec
    res = run_spec(ws, spec, ws.provider, llm_report=True)
    ws.result = res
    ws.problems = [*ws.stage_notes, *_overlap_notes(ws, spec), *_undescribed(ws, spec)]
    ws.analysis_args = {
        **spec.model_dump(mode="json"),
        "covariates": [c.column for c in spec.covariates],
    }
    return res


def recompile(ws: Workspace, spec: AnalysisSpec) -> tuple[AnalysisSpec | None, list[SpecProblem]]:
    """A person changed the table request (a window, a trait): recompile and re-query, without the
    model. The request decides the table's columns; the person's other choices are kept."""
    name = ws.spec_table
    try:
        propose_table(ws, {"name": name, "request": spec.table_request})
    except ToolError as e:
        return None, [SpecProblem("table_request", str(e), True)]
    rebuilt, notes = spec_from_table(ws, name)
    keep = ("rollout_type", "evidence_source", "evidence_quote", "drivers", "group_defined_by",
            "stated_split", "edited_by_person", "feature", "question")  # fmt: skip
    return rebuilt.model_copy(update={k: getattr(spec, k) for k in keep}), notes


def check_rollout_reading(ws: Workspace) -> None:
    """D-C: unless a flag's rule decided it, a separate model call reads the quote and says whether it
    supports the rollout type. Disagreement doesn't block; it becomes an open doubt."""
    ro = ws.rollout or {}
    if (
        ro.get("from_flag")
        or ro.get("rollout_type") in (None, "unknown")
        or not ro.get("evidence_quote")
    ):
        return
    from ceteris.agents.rollout import second_reading  # noqa: PLC0415

    agree, reason = second_reading(ws.provider, ro["evidence_quote"], ro["rollout_type"])
    ws.second_reading = {"agree": agree, "reason": reason}
    if agree is not True:
        why = f": {reason}" if reason else ""
        ws.stage_notes.append(
            SpecProblem(
                "rollout_type",
                f"a second, independent reading of the quote did not confirm '{ro['rollout_type']}'{why}"
                if agree is False
                else f"the quote's meaning wasn't double-checked ({reason})",
                False,
            )
        )


def _undescribed(ws: Workspace, spec: AnalysisSpec) -> list[SpecProblem]:
    """Launch roadmap P3.2: on your own data, columns the analysis used that nobody described."""
    if not (ws.company.folder / "workspace.json").exists() or not spec.table_request:
        return []
    from ceteris.workspace import dictionary_template  # noqa: PLC0415

    req = spec.table_request
    used = {
        (req["unit_table"], c)
        for c in [req["unit_column"], *req.get("traits", []), req.get("group_column") or ""]
        if c
    }
    for m in [
        req["outcome"],
        req.get("baseline"),
        req.get("pre_baseline"),
        *req.get("trait_measures", []),
    ]:
        if m:
            used |= {(m["table"], m["date_column"])} | (
                {(m["table"], m["value_column"])} if m.get("value_column") else set()
            )
    blank = sorted(
        f"{t}.{c}" for t, c in used if not dictionary_template(ws.company.folder).get(f"{t}.{c}")
    )
    if not blank:
        return []
    return [
        SpecProblem(
            "dictionary",
            f"no meaning was given for {', '.join(blank)}; the AI guessed from the names",
            False,
        )
    ]
