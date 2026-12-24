"""Local web app (ADR-007). Binds to 127.0.0.1; data stays in memory on this machine.

Gemini sees column names, types and the question text only, never rows.
"""

import io
import json
import time
import uuid
from functools import cache
from pathlib import Path
from typing import Literal

import numpy as np
import pandas as pd
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, ValidationError

from ceteris.agents.data import DataError, describe, draft_roles, guess_yes, prepare, profile
from ceteris.agents.question import QuestionAgentError, column_schema, draft_question
from ceteris.agents.rollout import RolloutAgentError, draft_rollout, draft_rollout_docs
from ceteris.config import load_config
from ceteris.connectors import SourceDoc
from ceteris.connectors.github import GitHubError, fetch_github
from ceteris.core import analyze
from ceteris.coverage import build_coverage
from ceteris.llm.provider import LLMOutputError, PromptTooLargeError
from ceteris.llm.settings import ROOT, MissingKeyError, load_api_key, make_provider
from ceteris.paths import config_path
from ceteris.readiness import build_readiness
from ceteris.readout import build_readout
from ceteris.refusal import explain_refusal
from ceteris.schema import CausalQuestion, Evidence, RolloutStory
from ceteris.templates import TEMPLATES
from ceteris.trace import Trace, dataset_fingerprint
from ceteris.web.demos import BY_ID, DEMOS
from ceteris.web.limits import TrialLimitReached

STATIC = Path(__file__).with_name("static")
MAX_DATASETS = 10
# Security review P5.1: "testserver" (the test client's host) used to be in this list; tests now add
# it themselves (tests/conftest.py), so no other name that reaches this machine can use it.
LOCAL_HOSTS = ("127.0.0.1", "localhost")
ALLOWED_HOSTS = list(LOCAL_HOSTS)
CSRF_HEADER = "x-ceteris"  # browsers can't add this cross-site without a CORS preflight
MAX_UPLOAD_BYTES = 50 * 1024 * 1024


@cache  # one entry per example
def _shared_example(demo_id: str) -> tuple[pd.DataFrame, float]:
    """One table for every visitor to the website. Nothing changes it: analyses work on copies."""
    return BY_ID[demo_id].load()


class _Store:
    """In-memory datasets, newest last. Capped so repeated uploads can't fill memory (audit W3)."""

    def __init__(self, cap: int = MAX_DATASETS) -> None:
        self.frames: dict[str, pd.DataFrame] = {}
        self.meta: dict[str, dict] = {}
        self.cap = cap

    def add(self, ds_id: str, df: pd.DataFrame, meta: dict) -> None:
        self.frames[ds_id], self.meta[ds_id] = df, meta
        while len(self.frames) > self.cap:
            old = next(iter(self.frames))
            self.frames.pop(old)
            self.meta.pop(old, None)


def _summary(
    ds_id: str,
    name: str,
    df: pd.DataFrame,
    demo: str | None,
    dictionary: dict | None = None,
    unit: str = "user",
) -> dict:
    cols = column_schema(df, dictionary)
    for c, p in zip(cols, profile(df), strict=True):
        c.update(missing=p.missing, id_like=p.id_like, constant=p.constant, wide_text=p.wide_text)
        vals = list(pd.unique(df[c["name"]].dropna())) if p.distinct == 2 else []
        if vals and not set(vals) <= {0, 1} and not pd.api.types.is_bool_dtype(df[c["name"]]):
            # ADR-051: the page asks which value got the change (shown here, never sent to the AI).
            guess = guess_yes(vals)
            c.update(
                levels=sorted(str(v) for v in vals), yes_guess=None if guess is None else str(guess)
            )
    head = df.head(5).replace({np.inf: "inf", -np.inf: "-inf"})
    preview = head.astype(object).where(head.notna(), None).to_dict(orient="records")
    return {
        "dataset_id": ds_id,
        "name": name,
        "n_rows": len(df),
        "columns": cols,
        "preview": preview,
        "demo": demo,
        "unit": unit,
    }


class QuestionIn(BaseModel):
    dataset_id: str
    text: str = Field(min_length=3, max_length=2000)


class DocIn(BaseModel):
    kind: str = Field(max_length=20)
    url: str = Field(max_length=500)
    title: str = Field(max_length=500)
    text: str = Field(max_length=20000)


class RolloutIn(BaseModel):
    dataset_id: str
    text: str = Field(default="", max_length=20000)
    documents: list[DocIn] = Field(default=[], max_length=15)
    treatment: str
    outcome: str | None = None


class RolesIn(BaseModel):
    dataset_id: str
    treatment: str
    outcome: str


class GitHubIn(BaseModel):
    refs: str = Field(max_length=2000)


class EvidenceIn(BaseModel):
    source: Literal["text", "github"]
    url_or_path: str = Field(max_length=500)
    quote: str = Field(max_length=2000)


class AnalyzeIn(BaseModel):
    dataset_id: str
    treatment: str
    outcome: str
    estimand: Literal["ATE", "ATT"]
    unit: str = "row"
    assignment_type: Literal["randomized", "opt_in", "targeted", "staggered", "unknown"]
    treated_value: str | None = Field(None, max_length=200)  # ADR-051
    evidence_quote: str = ""
    evidence: list[EvidenceIn] = []  # cited quotes from step 3; used when present
    selection_on: list[str] = []
    covariates: list[str] = []
    placebo_outcome: str | None = None
    # ADR-014: dated launches compare how each group changed from these before-launch columns.
    baseline: str | None = None
    pre_baseline: str | None = None
    missing: Literal["refuse", "drop_rows"] = "refuse"
    # The person confirms every adjusted-for column was measured before the change (audit P1).
    covariates_confirmed: bool = False
    seed: int = 0
    template: str = ""  # ADR-020; API only for now (no picker in the page yet)


def _github_token() -> str | None:
    try:
        return load_api_key("GITHUB_TOKEN")
    except MissingKeyError:
        return None  # optional: public repos work without it (ADR-008)


class AgentIn(BaseModel):
    question: str = Field(min_length=5, max_length=500)


# Example questions about the simulated company (ADR-021). Launch roadmap P4.4: the first one ends
# in an answer (a random test), then the honest refusal (an email sent on a score that isn't in the
# data), then the dated launch, whose method is experimental. No method was changed for any of them.
AGENT_EXAMPLES = [
    ("Did smart search increase orders per customer?", ""),
    ("Did the win-back email bring customers back?", ""),
    ("Did the checkout redesign increase the share of customers who order within 4 weeks?", ""),
]  # fmt: skip
AGENT_QUESTIONS = [q for q, _ in AGENT_EXAMPLES]


def _free_sql() -> bool:
    """config.toml [agent] free_sql (ADR-032); off when the file can't be read."""
    try:
        return load_config(config_path()).agent.free_sql
    except (OSError, ValueError):
        return False


def redact_on() -> bool:
    from ceteris import redact

    return redact.ENABLED


from ceteris.web import shop as _shop  # noqa: E402
from ceteris.web.plain import (  # noqa: E402
    plain_doubts,
    plain_feature,
    plain_overlap,
    plain_range,
    plain_reason,
    plain_settle,
    plain_stopped,
    plain_who,
)


def outcome_words(spec) -> str:
    """The outcome in words for the headline ("the share of users with any orders within 28
    days"), built from the table request; the bare column name in quotes when there is none."""
    import re  # noqa: PLC0415
    from datetime import date as _date  # noqa: PLC0415

    from ceteris.plan import unit_label  # noqa: PLC0415

    if spec is None:
        return "the outcome"
    req = spec.table_request or {}
    m = req.get("outcome") or {}
    if not m.get("table") or m.get("kind") not in ("count", "any", "sum"):
        return f"'{spec.outcome}'"
    word = re.sub(r"_?\d{4}$", "", m["table"]).replace("_", " ")
    unit = unit_label(req.get("unit_column") or m.get("unit_column") or "unit")
    w = m.get("window") or {}
    try:
        days = (_date.fromisoformat(w["end"]) - _date.fromisoformat(w["start"])).days
        span = f" within {days} days"
    except (KeyError, TypeError, ValueError):
        span = ""
    if m["kind"] == "any":
        return f"the share of {unit}s with any {word}{span}"
    if m["kind"] == "count":
        return f"the number of {word} per {unit}{span}"
    return (
        f"the total {str(m.get('value_column', '')).replace('_', ' ')} of {word} per {unit}{span}"
    )


def _group_headline(ws, spec, estimate, what: str) -> str:
    """ADR-050: "3 more of every 100 customers"; "" when code didn't build the table."""
    from datetime import date as _date  # noqa: PLC0415

    from ceteris.web import shop  # noqa: PLC0415

    g = shop.groups(ws, spec, estimate)
    if not g or not spec.table_request:
        return ""
    try:
        w = spec.table_request["outcome"]["window"]
        days = (_date.fromisoformat(w["end"]) - _date.fromisoformat(w["start"])).days
    except (KeyError, TypeError, ValueError):
        days = None
    return shop.plain_headline(g, what, days)


def agent_view(res) -> dict:
    """What the one-page screen shows (handoff T7), built in code from the run; no model."""
    ws = res.workspace
    rr = ws.result if ws is not None else None
    v = rr.verdict if rr is not None else None
    ro = (rr.readout or {}) if rr is not None else {}
    spec = ws.spec if ws is not None else None
    if v is None:
        why = (
            res.stopped
            or (rr.error if rr is not None else "")
            or "the agent didn't run an analysis"
        )
        headline, kind = f"It couldn't answer. {plain_stopped(why)}", "none"
    elif v.label == "refused":
        headline, kind = f"Your data can't tell. {plain_reason(v.refusal.reason)}", "refused"
    else:
        from ceteris.plan import unit_label  # noqa: PLC0415

        what = plain_feature(spec.feature or spec.treatment if spec else "the change")
        outcome = outcome_words(spec)
        unit = unit_label(getattr(spec, "unit", None) or "customer") if spec else "customer"
        who = plain_who(v.estimate.estimand if v.estimate else None, unit)
        effect = str(ro.get("effect", "")).replace("percentage points", "points")
        headline = f"{who}, {what} changed {outcome} by {effect}."
        headline = _group_headline(ws, spec, v.estimate, what) or headline
        kind = "answer"
    e = v.estimate if v is not None and v.label != "refused" else None
    sr = (ws.second_reading or {}) if ws else {}
    second = (  # launch roadmap D-C: shown as an open doubt, never changes the verdict
        "A second, independent reading of the quote did not agree with how people got the change"
        + (f" ({sr['reason']})." if sr.get("reason") else ".")
        if sr.get("agree") is False
        else ""
    )
    overlapping = [plain_overlap(x) for x in (ws.overlaps if ws else [])]
    also = [p.message for p in (ws.problems if ws else []) if "overlaps" not in p.message]
    return {
        "kind": kind,
        "headline": headline,
        "estimate": {"value": e.value, "low": e.ci_low, "high": e.ci_high} if e else None,
        "range": plain_range(ro.get("range", "")),
        "rests_on": ro.get("rests_on", ""),
        "doubts": plain_doubts(
            " ".join(x for x in (ro.get("confidence_reason", ""), second) if x),
            ro.get("rests_on", ""),
        ),
        "checks": [
            {
                "question": c["question"],
                "status": c["status"],
                "words": c["status_words"],
                "plain": c["plain"],
            }
            for c in ro.get("checks", [])
        ],
        "groups": _shop.groups(ws, spec, e) if e is not None and spec is not None else None,
        "definition": _shop.definition(spec) if spec is not None else "",
        "company_definition": _shop.company_definition(ws, spec) if spec is not None else None,
        "rollout_words": _shop.ROLLOUT_WORDS.get(spec.rollout_type, "") if spec else "",
        "spec": spec.model_dump(mode="json") if spec else None,
        "columns": [str(c) for c in ws.tables[ws.spec_table].columns]
        if ws and ws.spec_table in ws.tables
        else [],
        "also_found": also,
        "overlapping": overlapping,
        "settle": [plain_settle(x) for x in ro.get("settle", [])],
        "can_say": ro.get("can_say", []),
        "queries": [{"name": n, "sql": s} for n, s in (ws.queries if ws else [])],
        "masked": sum((ws.masked if ws else {}).values()),  # P5.2: in the documents it read
    }


def create_app(
    provider_factory=None,
    github_http=None,
    trace_dir: Path | None = None,
    company_dir: Path | None = None,
    home: Path | None = None,  # launch roadmap P3.1: where workspaces and the selection live
    demo_dir: Path | None = None,  # ADR-045: hosted mode gives each visitor their own copy
    limits=None,  # ADR-045: workspace_api.Limits; None keeps the local limits
    hosted: bool = False,  # ADR-045: one visitor's app inside `ceteris serve --hosted`
    run_gate=None,  # ADR-045: .enter() -> refusal text or "", .leave(); caps concurrent runs
) -> FastAPI:
    from ceteris.web.workspace_api import Limits, Selection, add_workspace_routes

    lim = limits or Limits(upload_bytes=MAX_UPLOAD_BYTES)
    app = FastAPI(title="Ceteris", docs_url=None, redoc_url=None)
    from ceteris import redact

    redact.configure(config_path())  # P5.2: [privacy] redact, on unless switched off
    if hosted:
        redact.ENABLED = True  # ADR-045: never off on the web, whatever config.toml says
    store = _Store(lim.max_datasets)
    jobs: dict[str, dict] = {}
    agents: dict = {}  # job -> AgentResult (server-side only)
    app.state.jobs = jobs  # ADR-045: hosted mode cancels a visitor's runs before deleting them
    demo_folder = demo_dir or Path.home() / ".cache" / "ceteris" / "demo_company"

    sel = Selection(home or Path.home() / ".ceteris", company_dir)

    def company():
        from ceteris.agent.tools import Company
        from ceteris.demo_company.generate import DEV, build

        company_folder = sel.folder(demo_folder)
        if company_folder == demo_folder and not (company_folder / "company.db").exists():
            from ceteris.demo_company.enterprise import add_enterprise_sources

            build(DEV, company_folder)  # truths are discarded here; the eval keeps its own
            add_enterprise_sources(DEV, company_folder)
        return Company(company_folder)

    def practice_shop():
        from ceteris.workspace import info

        if not info(sel.folder(demo_folder))["simulated"]:
            raise HTTPException(
                404, "You are using your own data. Switch to the practice shop to look around it."
            )
        return company()

    add_workspace_routes(app, sel, demo_folder, lambda: provider(), lim)

    @app.get("/api/agent/company")
    def agent_company():
        co = company()
        tables = {t: c for t, c in co.db.tables().items() if not t.startswith("_")}
        from ceteris.workspace import info

        meta = info(sel.folder(demo_folder))
        if not meta["simulated"]:  # P4.5: a workspace's empty state still suggests questions
            from ceteris.web.workspace_api import example_questions
            from ceteris.workspace import exposure_log

            folder = sel.folder(demo_folder)
            ws_examples = example_questions(folder, exposure_log(folder))
        return {
            "tables": tables,
            "docs": sorted(co.docs),
            "traps": _shop.traps(co) if meta["simulated"] else [],
            "examples": AGENT_QUESTIONS if meta["simulated"] else ws_examples,
            "example_notes": [n for _, n in AGENT_EXAMPLES] if meta["simulated"] else [],
            "name": meta["name"],
            "simulated": meta["simulated"],
            "masked": sum(co.masked.values()),  # P5.2: personal details masked in its documents
            "masking": redact_on(),
            "key": key_status(),  # P6.1: without a key, Ask explains how to add one
        }

    @app.get("/api/shop")
    def shop_overview():
        """ADR-050: the practice shop, for a person to look around. Never sent to the AI."""
        return _shop.overview(practice_shop())

    @app.get("/api/shop/table/{table}")
    def shop_rows(table: str, offset: int = 0, user: int | None = None):
        from ceteris.agent.tools import ToolError

        try:
            return _shop.rows(practice_shop(), table, min(offset, 10_000_000), user)
        except ToolError as e:
            raise HTTPException(404, str(e)) from e

    @app.get("/api/item")
    def one_item(id: str):
        """One document or flag of the company in use, exactly as the agent reads it."""
        got = _shop.item(company(), id)
        if got is None:
            raise HTTPException(404, "That isn't one of the documents.")
        return got

    @app.post("/api/agent")
    def agent_start(body: AgentIn):
        import threading

        from ceteris.agent.loop import EXPLAIN, STAGES, run_agent

        if run_gate is not None:
            refused = run_gate.enter()
            if refused:
                raise HTTPException(429, refused)
        job = uuid.uuid4().hex[:12]
        state = {
            "steps": [],
            "done": False,
            "markdown": "",
            "error": "",
            "started": time.time(),
            "cancel": False,
            "spec": None,
            "view": None,
            "stage": "find",
            # P4.5: the page says "step N of M: <stage>" and which model answered.
            "budgets": {st.name: st.budget for st in (*STAGES, EXPLAIN)},
            "primary_model": "",
            "models": [],
        }
        jobs[job] = state
        if len(jobs) > 20:  # keep memory bounded
            oldest = next(iter(jobs))
            jobs.pop(oldest)
            agents.pop(oldest, None)
        try:
            co, prov = company(), provider()
        except Exception as e:
            if run_gate is not None:
                run_gate.leave()
            if not isinstance(e, MissingKeyError):
                raise
            if hosted:
                raise HTTPException(503, "The web version's AI is switched off right now.") from e
            raise HTTPException(400, f"Ask needs an AI key. {e}. Then restart Ceteris.") from e
        folder = sel.folder(demo_folder)
        state["primary_model"] = getattr(
            (getattr(prov, "providers", None) or [prov])[0], "model", ""
        )

        def on_step(s):
            state["steps"].append(
                {"tool": s.tool, "reason": s.reason, "observation": s.observation[:400],
                 "args": s.args_json[:300], "stage": getattr(s, "stage", ""),
                 "detail": _shop.step_detail(s, co),
                 "seconds": round(s.seconds, 1), "model": getattr(prov, "model", "")}
            )  # fmt: skip

        def work():
            try:
                tr = Trace()
                res = run_agent(
                    body.question,
                    co,
                    prov,
                    tr,
                    on_step=on_step,
                    should_stop=lambda: state["cancel"],
                    free_sql=False if hosted else _free_sql(),
                    on_stage=lambda name: state.update(stage=name),
                )
                state["markdown"] = res.markdown
                agents[job] = res  # kept for re-runs with edited assumptions (not sent to the page)
                state["view"] = agent_view(res)
                ws = res.workspace
                state["spec"] = ws.spec.model_dump(mode="json") if ws and ws.spec else None
                trace_file = str(tr.write(trace_dir)) if trace_dir is not None else ""
                state["model"] = getattr(prov, "model", "")
                state["models"] = sorted({x["model"] for x in state["steps"] if x.get("model")})
                if not state["cancel"]:  # a cancelled run isn't a review
                    state["review"] = _log_review(folder, body.question, res, state, trace_file)
            except Exception as e:  # noqa: BLE001 - shown to the person
                limit = isinstance(e, TrialLimitReached)  # already in plain words
                state["error"] = str(e) if limit else f"{type(e).__name__}: {e}"[:400]
            finally:
                if run_gate is not None:
                    run_gate.leave()
            state["done"] = True

        threading.Thread(target=work, daemon=True).start()
        return {"job": job}

    @app.get("/api/agent/{job}")
    def agent_status(job: str):
        if job not in jobs:
            raise HTTPException(404, "Unknown run (the app may have restarted).")
        s = jobs[job]
        return {**s, "elapsed": round(time.time() - s["started"])}

    @app.post("/api/agent/{job}/cancel")
    def agent_cancel(job: str):
        if job not in jobs:
            raise HTTPException(404, "Unknown run (the app may have restarted).")
        jobs[job]["cancel"] = True
        return {"cancelled": True}

    @app.post("/api/agent/{job}/rerun")
    def agent_rerun(job: str, spec: dict):
        """Re-run with assumptions the person edited. Code only: no model call (handoff T4)."""
        from ceteris.agent.loop import render
        from ceteris.agent.spec import AnalysisSpec
        from ceteris.agent.tools import rerun

        res = agents.get(job)
        if res is None or res.workspace is None or res.workspace.spec is None:
            raise HTTPException(404, "That run has no analysis to re-run (or the app restarted).")
        try:
            edited = AnalysisSpec.model_validate(spec)
        except ValidationError as e:
            raise HTTPException(400, e.errors()[0]["msg"]) from e
        out, problems = rerun(res.workspace, edited)
        if out is None:
            raise HTTPException(
                400, "; ".join(f"{p.field}: {p.message}" for p in problems if p.fatal)
            )
        md = render(res)
        jobs[job]["markdown"], jobs[job]["spec"] = md, edited.model_dump(mode="json")
        jobs[job]["view"] = agent_view(res)
        if jobs[job].get("review"):  # the launch log keeps the edited version, marked as edited
            from ceteris import launch_log

            view = jobs[job]["view"]
            launch_log.update(
                sel.folder(demo_folder), jobs[job]["review"], markdown=md, view=view,
                spec=view["spec"], headline=view["headline"], verdict_label=view["kind"],
                rests_on=view["rests_on"], edited_by_person=True,
            )  # fmt: skip
        v = out.verdict
        return {
            "verdict": json.loads(v.model_dump_json()) if v else None,
            "readout": out.readout,
            "markdown": md,
            "view": jobs[job]["view"],
        }

    @app.post("/api/agent/{job}/guardrails")
    def agent_guardrails(job: str, body: dict):
        """Launch roadmap P4.3: up to three more metrics, same table. Code only; no verdict."""
        from ceteris.agent.guardrails import check_guardrails

        res = agents.get(job)
        if res is None or res.workspace is None or res.workspace.spec is None:
            raise HTTPException(404, "That run has no analysis to add metrics to.")
        try:
            out = check_guardrails(res.workspace, list(body.get("metrics") or []))
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
        jobs[job]["view"] = {**(jobs[job]["view"] or {}), "guardrails": out}
        if jobs[job].get("review"):
            from ceteris import launch_log

            launch_log.update(sel.folder(demo_folder), jobs[job]["review"], view=jobs[job]["view"])
        return out

    def _log_review(folder, question, res, state, trace_file) -> str:
        from ceteris import launch_log
        from ceteris.workspace import info

        view = state["view"] or {}
        ws = res.workspace
        return launch_log.save(
            folder, "review", question=question, verdict_label=view.get("kind"),
            headline=view.get("headline"), rests_on=view.get("rests_on"), spec=state["spec"],
            problems=[p.message for p in (ws.problems if ws else [])],
            overlaps=[x.strip("- ") for x in (ws.overlaps if ws else [])],
            markdown=state["markdown"],
            trace_file=trace_file, model=state.get("model", ""), view=view,
            simulated=info(folder).get("simulated", True),
        )  # fmt: skip

    @app.get("/api/plan/options")
    def plan_options():
        from ceteris.plan import PlanError, metric_options

        company()  # builds the simulated company on first use
        try:
            return metric_options(sel.folder(demo_folder))
        except PlanError as e:
            raise HTTPException(400, str(e)) from e

    @app.post("/api/plan")
    def plan(body: dict):
        """Launch roadmap P4.1: from past data, in code, no model call. Saved to the launch log."""
        from ceteris import launch_log
        from ceteris.plan import PlanError, PlanRequest, make_plan
        from ceteris.workspace import info

        company()
        folder = sel.folder(demo_folder)
        try:
            req = PlanRequest.model_validate(body.get("request", body))
            out = make_plan(folder, req)
        except ValidationError as e:
            raise HTTPException(400, e.errors()[0]["msg"]) from e
        except PlanError as e:
            raise HTTPException(400, str(e)) from e
        how = req.rollout.replace("_", " ")
        question = str(body.get("title") or "")[:200]
        question = question or f"Plan: {req.metric.kind} of {req.metric.table}, {how}"
        out["review"] = launch_log.save(
            folder, "plan", question=question, verdict_label=out["answerable"],
            headline=out["why"], plan=out, request=req.model_dump(),
            simulated=info(folder).get("simulated", True),
        )  # fmt: skip
        return out

    @app.get("/api/reviews")
    def reviews():
        from ceteris import launch_log

        return {"reviews": launch_log.list_all(sel.folder(demo_folder))}

    @app.get("/api/reviews/{rid}")
    def review(rid: str):
        from ceteris import launch_log

        rec = launch_log.get(sel.folder(demo_folder), rid)
        if rec is None:
            raise HTTPException(404, "No saved review by that id.")
        return rec

    @app.get("/api/reviews/{rid}/export")
    def review_export(rid: str):
        from fastapi.responses import HTMLResponse

        from ceteris import launch_log

        rec = launch_log.get(sel.folder(demo_folder), rid)
        if rec is None:
            raise HTTPException(404, "No saved review by that id.")
        return HTMLResponse(
            launch_log.export_html(rec),
            headers={"Content-Disposition": f'attachment; filename="ceteris-{rid}.html"',
                     "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'"},
        )  # fmt: skip

    def provider():
        if provider_factory:
            return provider_factory()
        cfg = load_config(config_path()).llm
        return make_provider(
            cfg.provider, cfg.model, fallback=cfg.fallback, fallback_model=cfg.fallback_model
        )

    def key_status() -> dict:
        try:
            provider()
            return {"ok": True}
        except MissingKeyError as e:
            if hosted:  # ADR-045: never show the server's paths to a visitor
                return {"ok": False, "message": "The web version's AI is switched off right now."}
            from ceteris.paths import home

            return {"ok": False, "message": str(e), "env": str(home() / ".env")}

    @app.get("/api/demos")
    def demos():
        return [
            {
                "id": d.id,
                "title": d.title,
                "description": d.description,
                "question": d.question,
                "rollout_type": d.rollout_type,
                "rollout_note": d.rollout_note,
                "selection_on": list(d.selection_on),
                "placebo": d.placebo,
                "notes": d.notes,
                "estimand": d.estimand,
            }
            for d in DEMOS
        ]

    @app.post("/api/datasets/demo/{demo_id}")
    def load_demo(demo_id: str):
        d = BY_ID.get(demo_id)
        if d is None:
            raise HTTPException(404, "unknown demo")
        df, truth = _shared_example(demo_id) if hosted else d.load()
        ds_id = uuid.uuid4().hex[:12]
        store.add(
            ds_id,
            df,
            {
                "truth": truth,
                "truth_note": d.truth_note,
                "estimand": d.estimand,
                "columns": d.columns,
                "name": f"example '{d.title}'",
            },
        )
        return _summary(ds_id, d.title, df, d.id, d.columns, d.unit)

    @app.post("/api/datasets/upload")
    async def upload(request: Request, filename: str = "upload.csv"):
        from ceteris.web.workspace_api import read_capped

        body = await read_capped(request, lim.upload_bytes)
        try:
            df = pd.read_csv(io.BytesIO(body))
        except Exception as e:  # noqa: BLE001 - report any parse failure to the user
            raise HTTPException(400, f"Couldn't read that file as CSV ({e}).") from e
        if df.empty or df.shape[1] < 2:
            raise HTTPException(400, "The file needs at least 2 columns and 1 row.")
        lim.check_shape(len(df), df.shape[1], Path(filename).name)
        ds_id = uuid.uuid4().hex[:12]
        store.add(ds_id, df, {"name": Path(filename).name[:100]})
        return _summary(ds_id, filename, df, None)

    @app.post("/api/question")
    def question(body: QuestionIn):
        df = store.frames.get(body.dataset_id)
        if df is None:
            raise HTTPException(
                404,
                "That data is no longer loaded (the app was restarted). Choose it again in step 1.",
            )
        t0 = time.time()
        try:
            d = draft_question(
                provider(), body.text, df, store.meta.get(body.dataset_id, {}).get("columns")
            )
        except MissingKeyError as e:
            raise HTTPException(503, str(e)) from e
        except PromptTooLargeError as e:
            raise HTTPException(
                413,
                "This table has too many columns to describe to Gemini (nothing was sent). "
                "Fill this in yourself, or upload only the columns you need.",
            ) from e
        except (QuestionAgentError, LLMOutputError) as e:
            raise HTTPException(422, str(e)) from e
        except TrialLimitReached as e:
            raise HTTPException(429, str(e)) from e
        except Exception as e:  # noqa: BLE001 - network/timeouts from the provider SDK
            raise HTTPException(
                502, f"Gemini didn't answer ({type(e).__name__}); pick the columns yourself"
            ) from e
        return {
            **d.question.model_dump(),
            "explanation": d.explanation,
            "ambiguities": list(d.ambiguities),
            "seconds": round(time.time() - t0, 1),
            "tokens": d.input_tokens + d.output_tokens,
        }

    @app.post("/api/github")
    def github(body: GitHubIn):
        if hosted:  # ADR-045: it would use the owner's GitHub token and fetch visitor-chosen URLs
            raise HTTPException(404, "Reading GitHub isn't available on the web version.")
        try:
            docs = fetch_github(body.refs, token=_github_token(), http=github_http)
        except GitHubError as e:
            raise HTTPException(422, str(e)) from e
        return {
            "documents": [
                {
                    "kind": d.kind,
                    "url": d.url,
                    "title": d.title,
                    "text": d.text,
                    "truncated": d.truncated,
                }
                for d in docs
            ]
        }

    @app.post("/api/rollout")
    def rollout(body: RolloutIn):
        df = store.frames.get(body.dataset_id)
        if df is None:
            raise HTTPException(404, "That data is no longer loaded. Choose it again in step 1.")
        t0 = time.time()
        descriptions = store.meta.get(body.dataset_id, {}).get("columns")
        try:
            if body.documents:
                docs = [SourceDoc("github", d.kind, d.url, d.title, d.text) for d in body.documents]
                d = draft_rollout_docs(
                    provider(), docs, df, body.treatment, body.outcome, descriptions
                )
            else:
                d = draft_rollout(
                    provider(),
                    body.text,
                    df,
                    body.treatment,
                    body.outcome,
                    descriptions,
                    source_name="entered in the app",
                )
        except MissingKeyError as e:
            raise HTTPException(503, str(e)) from e
        except PromptTooLargeError as e:
            raise HTTPException(
                413,
                "This table has too many columns to describe to Gemini (nothing was sent). "
                "Fill this in yourself, or upload only the columns you need.",
            ) from e
        except (RolloutAgentError, LLMOutputError) as e:
            raise HTTPException(422, str(e)[:1].upper() + str(e)[1:] + ".") from e
        except TrialLimitReached as e:
            raise HTTPException(429, str(e)) from e
        except Exception as e:  # noqa: BLE001 - network/timeouts from the provider SDK
            raise HTTPException(
                502, f"Gemini didn't answer ({type(e).__name__}). Fill in the rollout yourself."
            ) from e
        return {
            "assignment_type": d.story.assignment_type,
            "quotes": [e.quote for e in d.story.evidence],
            "evidence": [e.model_dump() for e in d.story.evidence],
            "selection_on": list(d.story.selection_on),
            "missing_drivers": list(d.missing_drivers),
            "explanation": d.explanation,
            "ambiguities": list(d.ambiguities),
            "seconds": round(time.time() - t0, 1),
            "tokens": d.input_tokens + d.output_tokens,
            "masked": d.masked,  # P5.2: personal details masked before the text was sent
        }

    @app.post("/api/roles")
    def roles(body: RolesIn):
        df = store.frames.get(body.dataset_id)
        if df is None:
            raise HTTPException(404, "That data is no longer loaded. Choose it again in step 1.")
        for c in (body.treatment, body.outcome):
            if c not in df.columns:
                raise HTTPException(400, f"'{c}' is not a column in this file.")
        t0 = time.time()
        try:
            d = draft_roles(
                provider(),
                df,
                body.treatment,
                body.outcome,
                store.meta.get(body.dataset_id, {}).get("columns"),
            )
        except MissingKeyError as e:
            raise HTTPException(503, str(e)) from e
        except PromptTooLargeError as e:
            raise HTTPException(
                413,
                "This table has too many columns to describe to Gemini (nothing was sent). "
                "Fill this in yourself, or upload only the columns you need.",
            ) from e
        except LLMOutputError as e:
            raise HTTPException(422, f"Gemini's answer couldn't be used ({e}).") from e
        except TrialLimitReached as e:
            raise HTTPException(429, str(e)) from e
        except Exception as e:  # noqa: BLE001 - network/timeouts from the provider SDK
            raise HTTPException(
                502, f"Gemini didn't answer ({type(e).__name__}). Tick the columns yourself."
            ) from e
        return {
            "roles": d.roles,
            "reasons": d.reasons,
            "unknown_names": list(d.unknown_names),
            "seconds": round(time.time() - t0, 1),
            "tokens": d.input_tokens + d.output_tokens,
        }

    @app.post("/api/analyze")
    def run(body: AnalyzeIn):
        df = store.frames.get(body.dataset_id)
        if df is None:
            raise HTTPException(
                404,
                "That data is no longer loaded (the app was restarted). Choose it again in step 1.",
            )
        try:
            prep = prepare(
                df,
                body.treatment,
                body.outcome,
                body.covariates,
                [x.strip() for x in body.selection_on if x.strip()],
                body.placebo_outcome,
                body.missing,
                [b for b in (body.baseline, body.pre_baseline) if b],
                treated_value=body.treated_value,
            )
        except DataError as e:
            raise HTTPException(400, str(e)) from e
        work, covs = prep.df, list(prep.covariates)
        chosen = [c for c in covs if c not in prep.drivers]
        is_demo = "truth" in store.meta.get(body.dataset_id, {})
        if (
            # Randomized too: a post-treatment column fails the balance check and refuses a valid
            # A/B test (ADR-010 follow-up), so its timing must be confirmed as well.
            body.assignment_type in ("randomized", "opt_in", "targeted")
            and chosen
            and not (is_demo or body.covariates_confirmed)
        ):
            raise HTTPException(
                400,
                "Confirm that every ticked column was measured before the change. Adjusting for "
                "something the change affected (later spend, clicks, other outcomes) biases the "
                f"answer. Ticked: {', '.join(chosen)}.",
            )
        try:
            q = CausalQuestion(
                treatment=body.treatment,
                outcome=body.outcome,
                unit=body.unit or "row",
                estimand=body.estimand,
                baseline=body.baseline or "",
                pre_baseline=body.pre_baseline or "",
            )
            if body.evidence:
                ev = [Evidence(**e.model_dump()) for e in body.evidence]
            elif body.evidence_quote.strip():
                ev = [
                    Evidence(
                        source="text", url_or_path="entered in the app", quote=body.evidence_quote
                    )
                ]
            else:
                ev = []
            story = RolloutStory(
                assignment_type=body.assignment_type,
                evidence=ev,
                selection_on=list(prep.drivers),
            )
        except ValidationError as e:
            msg = e.errors()[0]["msg"].removeprefix("Value error, ")
            raise HTTPException(400, msg) from e
        if body.template and body.template not in TEMPLATES:
            raise HTTPException(400, f"No template '{body.template}'; use {', '.join(TEMPLATES)}.")
        # ADR-019: data readiness, computed before the method runs (facts only, no LLM).
        ready = build_readiness(
            df,
            q.treatment,
            q.outcome,
            story.assignment_type,
            [x.strip() for x in body.selection_on if x.strip()],
            covs,
            work,
            "",
            q.baseline,
            q.pre_baseline,
            TEMPLATES.get(body.template),
            q.estimand,
        )
        t0 = time.time()
        try:
            v = analyze(work, q, story, covs, body.placebo_outcome, body.seed)
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
        binary = set(pd.unique(work[body.outcome].dropna())) <= {0, 1}
        meta = store.meta.get(body.dataset_id, {})
        labels = meta.get("columns")
        truth = None
        if "truth" in meta:
            truth = {
                "value": meta["truth"],
                "note": meta["truth_note"],
                "estimand": meta["estimand"],
            }
        explanation = None
        if v.label == "refused":
            explanation = explain_refusal(
                v, q, story, ready, [str(c) for c in df.columns], list(story.selection_on)
            )
        trace_file = None
        if trace_dir is not None:
            # Spec "log every run's trace" (ADR-011): inputs, decisions and result; never rows.
            tr = Trace()
            tr.step(
                "inputs",
                {
                    "data": dataset_fingerprint(df),
                    "request": body.model_dump(exclude={"dataset_id"}),
                    "checkpoints": "person (web app)",
                },
            )
            tr.step("prepare", outputs={"covariates": covs, "report": prep.report})
            tr.step("readiness", outputs=ready.as_dict())
            tr.step("analyze", outputs=v, seconds=time.time() - t0)
            if explanation:
                tr.step("refusal_explanation", outputs=explanation)
            trace_file = tr.write(trace_dir).name
        return {
            "trace": trace_file,
            "verdict": json.loads(v.model_dump_json()),
            "readout": build_readout(v, q, binary, labels, prep.report, explanation=explanation),
            "readiness": ready.as_dict(),
            "covariates_used": covs,
            "data_report": {**prep.report.model_dump(), "lines": describe(prep.report)},
            "evidence": [e.model_dump() for e in story.evidence],
            "binary_outcome": binary,
            "seconds": round(time.time() - t0, 1),
            "truth": truth,
            "coverage": build_coverage(
                [str(c) for c in df.columns],
                len(df),
                list(body.selection_on),
                body.assignment_type,
                [(e.source, e.url_or_path, e.url_or_path) for e in story.evidence],
                meta.get("name") or "the uploaded table",
            ).as_dict(),
        }

    @app.get("/api/eval")
    def eval_results():
        files = sorted((ROOT / "evals" / "results").glob("core-*.jsonl"))
        if not files:
            return {"date": None, "cases": []}
        rows = [json.loads(line) for line in files[-1].read_text().splitlines() if line]
        df = pd.DataFrame(rows)
        cases = []
        for case, g in df.groupby("case", sort=False):
            ans = g[g.label != "refused"]
            cases.append(
                {
                    "case": case,
                    "runs": len(g),
                    "truth": float(g.truth.iloc[0]),
                    "refused": int((g.label == "refused").sum()),
                    "answered": len(ans),
                    "covered": int(ans.covers.sum()),
                    "mean_abs_error": float(ans.abs_err.mean()) if len(ans) else None,
                    "labels": g.label.value_counts().to_dict(),
                    "example_refusal": next((r for r in g.refusal if isinstance(r, str)), None),
                }
            )
        return {"date": files[-1].stem.removeprefix("core-"), "cases": cases}

    @app.middleware("http")
    async def local_only(request: Request, call_next):
        # DNS rebinding: refuse any Host that isn't this machine (audit W1).
        host = (request.headers.get("host") or "").rsplit(":", 1)[0].strip("[]")
        if host not in ALLOWED_HOSTS:
            return JSONResponse({"detail": "Ceteris only answers on 127.0.0.1."}, status_code=403)
        # Cross-site form posts can't set a custom header (audit W2).
        if request.method not in ("GET", "HEAD") and request.headers.get(CSRF_HEADER) != "1":
            return JSONResponse({"detail": "Missing the X-Ceteris header."}, status_code=403)
        return await call_next(request)

    @app.middleware("http")
    async def no_stale_assets(request: Request, call_next):
        # Local app: always revalidate the page and its assets so an update is never hidden by
        # the browser cache (found in UI review round 2).
        response = await call_next(request)
        if request.url.path == "/" or request.url.path.startswith("/static/"):
            response.headers["Cache-Control"] = "no-cache"
        return response

    if not hosted:  # the website serves its own /check
        from ceteris.web.check_api import Checker, add_check_routes
        from ceteris.web.local_check import add_local_page

        add_check_routes(app, Checker(quiet=True), lambda request: "this computer")
        add_local_page(app)

    app.mount("/static", StaticFiles(directory=STATIC), name="static")

    @app.get("/")
    def index():
        return FileResponse(STATIC / "index.html")

    return app
