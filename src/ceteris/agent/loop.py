# ruff: noqa: E501  (long user-facing messages and tool signatures)
"""Agent mode (ADR-021), as fixed stages (launch roadmap D-B, ADR-033).

find the launch → settle the rollout → define the table → analyse (code) → explain. Each stage offers only its
own tools and has its own step budget; code moves to the next stage when it has checked what the stage must
produce. The model never calls the analysis and can't finish before it ran: "finished without analysing" and
"claimed a result that never ran" are impossible states, not things to detect. If a stage runs out of steps the
run ends with "no analysis: could not <goal>", what was found, and the last error.

Each turn the model returns one JSON action {reason, tool, args_json}; code runs the tool and appends a short
observation. The final report is the pipeline's own report plus a code-written account of every step.
"""

import contextlib
import json
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from ceteris.agent import stages
from ceteris.agent.table import TableRequest
from ceteris.agent.tools import (
    TOOLS,
    Company,
    ToolError,
    Workspace,
    describe_table,
    list_tables,
    overlap,
    verdict_text,
)
from ceteris.agents.report import fence, numbers_in
from ceteris.llm.provider import (
    MAX_PROMPT_CHARS,
    OffStageToolError,
    Provider,
    StepReply,
    ToolSpec,
    complete_step,
)
from ceteris.trace import Trace

PROMPTS = Path(__file__).parents[1] / "prompts"
OBS_CHARS = 900  # each observation shown to the LLM is cut to this
HISTORY_CHARS = 11_000  # older observations are shortened to keep the prompt under the size cap
RETRY_WAITS = (5, 20)  # seconds to wait before each retry of a failed model call
# When no analysis ran, a note that says what the pipeline or analysis did is false by construction.
CLAIMS_PIPELINE = re.compile(
    r"\b(pipeline|analysis|ceteris)\b[^.]*\b(refus\w*|reject\w*|found|show\w*|conclud\w*)"
    r"|\b(refus\w*|reject\w*)\b[^.]*\b(pipeline|analysis)\b",
    re.IGNORECASE,
)
SAYS_NONE_RAN = re.compile(
    r"\bno analysis\b|\b(wasn't|was not|never|didn't|did not) (run|ran)\b", re.IGNORECASE
)


def claims_pipeline(note: str) -> bool:
    """True if a sentence says what the pipeline did. Sentences that say no analysis ran (what the
    prompt asks for) are allowed."""
    return any(
        CLAIMS_PIPELINE.search(s) and not SAYS_NONE_RAN.search(s)
        for s in re.split(r"(?<=[.;!?])\s+", note)
    )


STAGE_TOOLS = {
    "found_launch": (
        stages.found_launch,
        '{"feature": "<flag key or campaign name>", "launch_date": "YYYY-MM-DD", "source": "<doc id or flag:<key>>"}',
        "Record what changed and when, citing a source you read. Ends this stage.",
    ),
    "propose_rollout": (
        stages.propose_rollout,
        '{"rollout_type": "randomized|opt_in|targeted|staggered|unknown", "evidence_source": "<doc id or flag:<key>>", '
        '"evidence_quote": "<copied word for word>", "drivers": ["<what decided who got it>"]}',
        "Record how people got the change. Ends this stage.",
    ),
    "propose_table": (
        stages.define_table,
        '{"name": "analysis", "request": {<TableRequest, see the example>}}',
        "Describe the analysis table; code writes the SQL, runs it and checks it. Ends this stage when accepted.",
    ),
    "use_query_table": (
        stages.use_query_table,
        '{"dataset": "<stored name>", "unit": "...", "treatment": "...", "outcome": "...", "covariates": [...], '
        '"baseline": "", "pre_baseline": "", "group": "", "outcome_window": ["YYYY-MM-DD", "YYYY-MM-DD"]}',
        "Expert mode: use a table you built with run_query. Ends this stage when accepted.",
    ),
}
ALL_TOOLS = {**TOOLS, **STAGE_TOOLS}


def _s(**props) -> dict:
    """An object schema whose properties are all required strings unless given as a dict."""
    out = {
        k: (v if isinstance(v, dict) else {"type": "string", "description": v})
        for k, v in props.items()
    }
    return {"type": "object", "properties": out, "required": list(out)}


def _inline(schema: dict) -> dict:
    """Pydantic's JSON schema with $refs inlined and `X | None` turned into optional X, the subset
    every provider's function declarations accept (ADR-035)."""
    defs = schema.get("$defs", {})

    def walk(x):
        if isinstance(x, dict):
            if "$ref" in x:
                return walk(defs[x["$ref"].split("/")[-1]])
            if "anyOf" in x:
                options = [o for o in x["anyOf"] if o.get("type") != "null"]
                if len(options) == 1:
                    return walk(options[0])
                return {"description": "a text or number value, or a list of them for 'in'"}
            return {k: walk(v) for k, v in x.items() if k not in ("$defs", "title", "default")}
        if isinstance(x, list):
            return [walk(v) for v in x]
        return x

    return walk(schema)


_LIST = {"type": "array", "items": {"type": "string"}}
TOOL_PARAMS = {
    "list_tables": _s(),
    "describe_table": _s(table="table name"),
    "search_docs": _s(query="words to search for"),
    "read_doc": _s(doc_id="document id, e.g. ticket-118"),
    "search_logs": _s(pattern="text to count in log lines", start="YYYY-MM-DD", end="YYYY-MM-DD"),
    "read_flag": _s(feature="flag key"),
    "found_launch": _s(feature="flag key or campaign name", launch_date="YYYY-MM-DD",
                       source="the document id or flag:<key> you read that says so"),
    "propose_rollout": _s(
        rollout_type={"type": "string", "enum": ["randomized", "opt_in", "targeted", "staggered", "unknown"]},
        evidence_source="document id or flag:<key>", evidence_quote="a sentence copied word for word from it",
        drivers={**_LIST, "description": "what decided who got it, in the documents' words"},
    ),
    "propose_table": _s(name="a short name for the table",
                        request={**_inline(TableRequest.model_json_schema()), "description": "the table request"}),
    "run_query": _s(name="a short name", sql="one read-only SELECT"),
    "use_query_table": {"type": "object", "properties": {
        "dataset": {"type": "string"}, "unit": {"type": "string"}, "treatment": {"type": "string"},
        "outcome": {"type": "string"}, "covariates": _LIST, "baseline": {"type": "string"},
        "pre_baseline": {"type": "string"}, "group": {"type": "string"}, "outcome_window": _LIST},
        "required": ["dataset", "unit", "treatment", "outcome"]},
    "finish": _s(summary="a short summary for a product manager, with no numbers"),
}  # fmt: skip


def tool_spec(name: str) -> ToolSpec:
    """The function declaration for a tool, with an optional one-sentence `reason` (ADR-035)."""
    params = TOOL_PARAMS.get(name) or {"type": "object", "properties": {}}
    props = {"reason": {"type": "string", "description": "why this step, in one short sentence"},
             **params.get("properties", {})}  # fmt: skip
    # `reason` is optional: Groq validates arguments server-side and rejects a call that omits a
    # required one (seen live 15 Nov); it only feeds the progress text.
    schema = {"type": "object", "properties": props, "required": list(params.get("required", []))}
    return ToolSpec(name, ALL_TOOLS[name][2], schema)


@dataclass(frozen=True)
class Stage:
    name: str
    tools: tuple[str, ...]
    budget: int
    goal: str  # "could not <goal>"
    done: object  # Workspace -> bool


STAGES = (
    Stage("find", ("search_docs", "read_doc", "read_flag", "search_logs", "found_launch"), 8,
          "find the launch and its date", lambda ws: ws.launch is not None),
    Stage("rollout", ("read_flag", "read_doc", "propose_rollout"), 4,
          "settle how people got the change", lambda ws: ws.rollout is not None),
    Stage("table", ("describe_table", "propose_table"), 6,
          "define the analysis table", lambda ws: ws.spec is not None),
)  # fmt: skip
EXPERT_TABLE_TOOLS = ("run_query", "use_query_table")
EXPLAIN = Stage("explain", ("finish",), 1, "explain the result", lambda ws: True)

ToolName = Literal[
    "list_tables",
    "describe_table",
    "search_docs",
    "read_doc",
    "search_logs",
    "read_flag",
    "run_query",
    "overlap",
    "analyze",
    "found_launch",
    "propose_rollout",
    "propose_table",
    "use_query_table",
    "finish",
]


class AgentStep(BaseModel):  # the JSON-action shape; tests script steps with it
    reason: str = Field(max_length=400)
    tool: ToolName
    args_json: str = Field(max_length=8000)  # a TableRequest with windows and launches is ~2,000


@dataclass
class Step:
    reason: str
    tool: str
    args_json: str
    observation: str
    seconds: float
    stage: str = ""
    native: bool = False  # ADR-035: the provider's own tool calling chose this step


@dataclass
class AgentResult:
    question: str
    steps: list[Step] = field(default_factory=list)
    summary: str = ""
    markdown: str = ""
    workspace: Workspace | None = None
    stopped: str = ""  # why it stopped, if not by finishing every stage
    stage: str = ""  # the last stage reached
    input_tokens: int = 0
    output_tokens: int = 0


def _catalog(names) -> str:
    return "\n".join(f"- {n} {ALL_TOOLS[n][1]}: {ALL_TOOLS[n][2]}" for n in names)


def _history(steps: list[Step], budget: int = HISTORY_CHARS) -> str:
    """The step transcript, guaranteed to fit `budget` characters: the newest steps stay in full,
    older ones are shortened, then cut harder, then dropped (with a note saying how many)."""
    parts = [
        f"[{i}] {s.tool} {s.args_json[:600]}\n=> {s.observation[:OBS_CHARS]}"
        for i, s in enumerate(steps, 1)
    ]
    for keep in (200, 80):
        for i in range(max(0, len(parts) - 3)):
            if sum(map(len, parts)) <= budget:
                break
            if len(parts[i]) > keep:
                parts[i] = parts[i][:keep] + " …(shortened)"
    dropped = 0
    while len(parts) > 1 and sum(map(len, parts)) + 2 * len(parts) + 40 > budget:
        parts.pop(0)
        dropped += 1
    if parts and len(parts[0]) + 40 > budget:
        parts[0] = parts[0][: max(0, budget - 60)] + " …(shortened)"
    head = [f"({dropped} earlier steps not shown)"] if dropped else []
    return "\n\n".join(head + parts)


def _overview(ws: Workspace, company: Company) -> str:
    titles = [f"- {k}: {v.splitlines()[0].lstrip('# ').strip()}" for k, v in company.docs.items()]
    if len(titles) > 40:  # an enterprise: say what exists, list only dashboards and wiki pages
        kinds = {
            "tickets": sum(k.startswith("ENG-") for k in company.docs),
            "Slack messages": sum(k.startswith("slack-") for k in company.docs),
            "dashboards": sum(k.startswith("dashboard-") for k in company.docs),
        }
        kinds["wiki pages and notes"] = len(company.docs) - sum(kinds.values())
        keep = [x for x in titles if not x.startswith(("- ENG-", "- slack-"))]
        titles = [
            ", ".join(f"{n} {k}" for k, n in kinds.items()) + f", {len(company.logs)} log files. "
            "Use search_docs to find tickets and messages.",
            *keep,
        ]
    described = [
        describe_table(ws, {"table": t}) for t in company.db.tables() if not t.startswith("_")
    ]
    return (
        list_tables(ws, {})
        + "\n\n"
        + "\n\n".join(described)
        + "\n\nDocuments:\n"
        + "\n".join(titles)
    )


def _established(ws: Workspace) -> str:
    """What finished stages established, as checked by code."""
    lines = []
    if ws.launch:
        lines.append(
            f"- The change: '{ws.launch['feature']}', launched {ws.launch['launch_date']} (source {ws.launch['source']})."
        )
    if ws.rollout:
        r = ws.rollout
        line = f"- How people got it: {r['rollout_type']}"
        line += f"; decided by {', '.join(r['drivers'])}" if r["drivers"] else ""
        line += (
            f"; group defined by {', '.join(r['group_defined_by'])} (don't adjust for these)"
            if r["group_defined_by"]
            else ""
        )
        if r.get("stated_split") is not None:
            line += f"; stated split {r['stated_split']:g}"
        lines.append(line + ".")
    if ws.overlaps:
        lines.append(
            "- Other launches that reached the same units (add each as an other_launches entry unless this launch caused it):"
        )
        lines += [f"  {x}" for x in ws.overlaps]
    return "\n".join(lines) or "(nothing yet)"


def _find_overlaps(ws: Workspace) -> None:
    """Code runs overlap detection before the table stage (it is never the model's choice)."""
    feature = (ws.launch or {}).get("feature", "")
    log = getattr(ws.company, "_log", None)  # launch roadmap P3.3: from workspace.json or defaults
    ws.overlaps = []
    if feature and log:
        with contextlib.suppress(ToolError):  # no exposures for this feature: nothing overlaps
            overlap(ws, {"table": log["table"], "unit_column": log["unit"], "feature_column": log["feature"],
                         "date_column": log["date"], "feature": feature})  # fmt: skip


def _choose(provider, system, prompt, tools):
    out, err = None, ""
    specs = [tool_spec(n) for n in tools]
    for wait in (*RETRY_WAITS, None):  # timeouts and "high demand" 503s are usually brief
        try:
            return complete_step(provider, system, prompt, specs, also=tuple(ALL_TOOLS)), ""
        except OffStageToolError as e:  # a used-up step, not a failed model call
            return StepReply(e.tool, {}, "", 0, 0, True), ""
        except Exception as e:  # noqa: BLE001 - stop and report rather than guess
            err = f"{type(e).__name__}: {str(e)[:200]}"
            if wait is not None:
                time.sleep(wait)
    return out, err


def run_agent(
    question: str,
    company: Company,
    provider: Provider,
    trace: Trace | None = None,
    on_step=None,  # called with each Step as it finishes (the CLI prints progress)
    should_stop=None,  # returns True when the person cancelled (handoff T4/T7)
    free_sql: bool = False,  # config [agent] free_sql (ADR-032): expert SQL in the table stage
    on_stage=None,  # called with each stage's name as it starts (the page's "step N of stage X", P4.5)
) -> AgentResult:
    trace = trace or Trace()
    ws = Workspace(
        company=company, provider=provider, question=question, trace=trace, free_sql=free_sql
    )
    res = AgentResult(question=question, workspace=ws)
    common = (PROMPTS / "agent_common.md").read_text()
    overview = _overview(ws, company)

    def turn(stage: Stage, tools: tuple[str, ...]) -> Step | None:
        system = common + "\n\n" + (PROMPTS / f"agent_{stage.name}.md").read_text()
        fixed = f"Question: {question}\n\nConnected sources:\n{overview}\n\nEstablished so far:\n{_established(ws)}\n\n"
        if stage.name == "explain":
            fixed += f"Result from the pipeline (code):\n{verdict_text(ws.result)}\n\n"
        room = min(HISTORY_CHARS, MAX_PROMPT_CHARS - len(system) - len(fixed) - 300)
        if room < 1500:
            fixed = fixed[: max(800, len(fixed) - (1500 - room))] + "\n…(shortened)\n\n"
            room = 1500
        prompt = fixed + f"Steps so far:\n{_history(res.steps, room) or '(none)'}"
        t0 = time.time()
        out, err = _choose(provider, system, prompt, tools)
        if out is None:
            res.stopped = f"the model failed to choose a step {len(RETRY_WAITS) + 1} times ({err})"
            return None
        res.input_tokens += out.input_tokens
        res.output_tokens += out.output_tokens
        a = out
        args_json = json.dumps(a.arguments)
        if a.tool == "finish" and "finish" in tools:
            res.summary = str(a.arguments.get("summary", ""))
            obs = "(finished)"
        elif a.tool not in tools:  # code enforces the stage's tools; the step is used up
            obs = f"Error: '{a.tool}' isn't available while trying to {stage.goal}. Use one of: {', '.join(tools)}."
        else:
            obs = _call(ws, a.tool, a.arguments)
        step = Step(a.reason, a.tool, args_json, obs, time.time() - t0, stage.name, a.native)
        res.steps.append(step)
        if on_step:
            on_step(step)
        trace.step(
            f"agent_{stage.name}_{a.tool}",
            {"reason": a.reason, "args": args_json, "native_tool_call": a.native},
            {"observation": obs[:2000]},
            model=provider.model,
            input_tokens=out.input_tokens,
            output_tokens=out.output_tokens,
        )
        return step

    for stage in STAGES:
        res.stage = stage.name
        if on_stage is not None:
            on_stage(res.stage)
        if stage.name == "table":
            _find_overlaps(ws)
        tools = stage.tools + (EXPERT_TABLE_TOOLS if stage.name == "table" and free_sql else ())
        last_error = ""
        for _ in range(stage.budget):
            if should_stop is not None and should_stop():
                res.stopped = "the person cancelled the run"
                break
            step = turn(stage, tools)
            if step is None:
                break
            if step.observation.startswith("Error"):
                last_error = step.observation.removeprefix("Error: ")
            if stage.done(ws):
                break
        if stage.name == "rollout" and stage.done(ws):
            stages.check_rollout_reading(ws)
        if not stage.done(ws):
            if not res.stopped:
                res.stopped = f"no analysis: could not {stage.goal} in {stage.budget} steps" + (
                    f" (last error: {last_error[:300]})" if last_error else ""
                )
            res.markdown = render(res)
            return res
    res.stage = "analyse"
    if on_stage is not None:
        on_stage(res.stage)
    try:
        stages.analyse(ws)
    except Exception as e:  # noqa: BLE001 - a pipeline error ends the run, said plainly
        res.stopped = f"no analysis: the pipeline failed ({type(e).__name__}: {str(e)[:300]})"
        ws.result = None
        res.markdown = render(res)
        return res
    if ws.result is not None and ws.result.verdict is None:
        res.stopped = f"no analysis: {ws.result.error}"
    elif not (should_stop is not None and should_stop()):
        res.stage = "explain"
        if on_stage is not None:
            on_stage(res.stage)
        turn(EXPLAIN, EXPLAIN.tools)
    res.markdown = render(res)
    return res


def _call(ws: Workspace, tool: str, args: dict) -> str:
    if "_unparsed" in args:
        return "Error: args_json must be a JSON object."
    try:
        return ALL_TOOLS[tool][0](ws, args)
    except ToolError as e:
        return f"Error: {e}"


def provenance(ws: Workspace) -> list[str]:
    """Where each part of the answer comes from, and who checked it. Written by code from what
    actually ran, so it can't claim a check that didn't happen."""
    s, v = ws.spec, ws.result.verdict
    unverified = [c.column for c in s.covariates if c.kind == "unverified"]
    compiled = s.table_request is not None  # ADR-032: code wrote the SQL from the AI's request
    exposure_checked = False
    log = getattr(ws.company, "_log", None)
    if s.feature and log:
        with ws.company.db._connect() as con:
            n = con.execute(
                f'select count(*) from "{log["table"]}" where "{log["feature"]}" = ?', (s.feature,)
            ).fetchone()[0]
        exposure_checked = n > 0
    rows = [
        (
            "Every number (estimate, range, group sizes)",
            "Computed by code from the analysis table",
            "Code. The AI can't write numbers into the report: a sentence with a number that isn't "
            "in "
            "the results is thrown away",
        ),
        ("Which method was used", "A fixed rule table, from the rollout type", "Code"),
        (
            "How people got the change",
            f"Read by the AI from '{s.evidence_source or 'nothing'}'",
            (
                "Code checked the quote appears word for word in that source. "
                + (
                    "The flag's rule decided the type"
                    if (ws.rollout or {}).get("from_flag")
                    else "A second, independent AI reading agreed the quote shows this"
                    if (ws.second_reading or {}).get("agree") is True
                    else "A second, independent AI reading DID NOT agree (see the open doubt)"
                    if (ws.second_reading or {}).get("agree") is False
                    else "Whether the quote means what the AI says is for you to judge"
                )
            )
            if s.rollout_type != "unknown"
            else "Not established",
        ),
        (
            "Who got it (the change column)",
            "Chosen by the AI from the sources; SQL written by code, shown below"
            if compiled
            else "Built by the AI's own SQL (expert mode), shown below",
            "Code: taken from the exposure log itself"
            if exposure_checked
            and ((s.table_request or {}).get("exposure") or {}).get("source") == "exposure_table"
            else "Code compared it with the exposure log"
            if exposure_checked
            else "Not checked: no exposure log covers this change",
        ),
        (
            "One row per unit",
            "The analysis table",
            "Code: true by construction"
            if compiled
            else "Code (a table that repeats units is rejected)",
        ),
        (
            "Traits measured before the launch",
            "Chosen by the AI",
            (
                (
                    "Code: every trait window ends by the launch, by construction"
                    if compiled
                    else "Code checked the dates in the SQL"
                )
                if s.covariates
                else "No traits were used"
            )
            + (f"; NOT verified for: {', '.join(unverified)}" if unverified else ""),
        ),
        (
            "Other launches at the same time",
            "Exposure log",
            "Code, always run"
            if ws.overlaps or exposure_checked
            else "Not checked: no exposure log",
        ),
        (
            "The checks",
            "Run on the analysis table",
            "Code: "
            + (
                ", ".join(f"{c.name} {c.status}" for c in v.checks)
                if v and v.checks
                else "none ran"
            ),
        ),
        (
            "The plain-words paragraph",
            "Worded by the AI from the results",
            "Code filter: no new numbers, no certainty words, no vetoed estimate",
        ),
    ]
    out = [
        "**Where each part of this answer comes from**",
        "",
        "| Part | Source | Checked by |",
        "|---|---|---|",
    ]
    return out + [f"| {a} | {b} | {c} |" for a, b, c in rows]


def render(res: AgentResult) -> str:
    ws = res.workspace
    out: list[str] = []
    if ws is not None and ws.result is not None:
        out.append(ws.result.markdown.rstrip())
        sr = ws.second_reading
        if sr is not None and sr.get("agree") is False:
            out += ["", f"**Open doubt:** a second, independent reading of the quote did not agree that it shows "
                        f"'{ws.spec.rollout_type}'" + (f" ({sr['reason']})" if sr.get("reason") else "")
                        + ". The answer above assumes the first reading is right."]  # fmt: skip
    else:
        out += [
            "# No analysis",
            "",
            "The agent didn't complete an analysis"
            + (f": {res.stopped}." if res.stopped else ".")
            + " What it found is listed below.",
        ]
    out += ["", "## How the agent got here", "", f"**Question:** {res.question}", ""]
    if res.summary and (ws is None or ws.result is None):
        if numbers_in(res.summary):
            out += ["*(The agent's note was withheld: it had numbers that weren't checked.)*", ""]
        elif claims_pipeline(res.summary):  # held-out eval 2 (ADR-029)
            out += [
                "*(The agent's note was withheld: it described a result from the pipeline, but no "
                "analysis ran.)*",
                "",
            ]
        else:
            out += [f"**Agent's note (not checked by the pipeline):** {res.summary}", ""]
    if res.summary and ws is not None and ws.result is not None and ws.result.verdict is not None:
        # Numbers may come from the analysis, the documents it read, or its own stated choices.
        facts = " ".join(
            [
                (ws.result.readout or {}).get("summary_text", ""),
                *ws.read_texts.values(),
                json.dumps(ws.analysis_args or {}),
            ]
        )
        problems = fence(res.summary, facts, ws.result.verdict, ws.result.readout or {})
        if problems:
            out += ["*(The agent's own summary was withheld: " + "; ".join(problems) + ".)*", ""]
        else:
            out += [f"**Agent's summary:** {res.summary}", ""]
    if ws is not None and ws.result is not None and ws.spec is not None:
        out += provenance(ws) + [""]
    if ws is not None and ws.analysis_args:
        a = ws.analysis_args
        out += ["**Assumptions it made (check these):**"]
        for key, label in (
            ("feature", "Change analysed"),
            ("treatment", "Column for who got it"),
            ("outcome", "Outcome column"),
            ("rollout_type", "How people got it"),
            ("evidence_source", "Evidence from"),
            ("evidence_quote", "Quote"),
            ("drivers", "What decided who got it"),
            ("group_defined_by", "The launch group was defined by (not adjusted for)"),
            ("covariates", "Traits adjusted for"),
            ("stated_split", "Stated split (from the flag)"),
            ("group", "Column naming the launch groups"),
            ("baseline", "Outcome before the launch"),
            ("pre_baseline", "Earlier 'before' measurement"),
            ("launch_date", "Launch date"),
        ):
            if a.get(key):
                out.append(f"- {label}: {a[key]}")
        out.append("")
    if ws is not None and ws.problems:
        out += ["**Assumed, not checked:**"] + [f"- {p.message}" for p in ws.problems] + [""]
    if ws is not None and ws.overlaps:
        out += ["**Other launches that reached the same people:**"] + ws.overlaps + [""]
    if ws is not None and ws.queries:
        out += ["**Queries (read-only; written by code unless marked expert mode):**"]
        out += [f"- `{name}`:\n\n```sql\n{sql}\n```" for name, sql in ws.queries]
        out.append("")
    out += ["**Steps:**"]
    out += [f"{i}. `{s.tool}`: {s.reason}" for i, s in enumerate(res.steps, 1)]
    if res.stopped:
        out += ["", f"Stopped because {res.stopped}."]
    return "\n".join(out).rstrip() + "\n"
