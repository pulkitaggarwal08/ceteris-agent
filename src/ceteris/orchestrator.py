"""Fixed pipeline (ADR-001, ADR-011): question, rollout, data, method/estimate/checks, report.

Plain Python, in a fixed order. LLM agents only draft; a Checkpoints object decides: a person in
the CLI, scripted in tests, or AutoAccept for unattended runs (labelled wherever it surfaces).
Every step goes into the Trace. When a step fails, the run continues the honest way: the rollout
becomes "unknown" (so the answer is a refusal), or the template report is used.
"""

import time
from dataclasses import dataclass, field
from typing import Protocol

import pandas as pd

from ceteris.agents.data import DataError, RolesDraft, describe, draft_roles, prepare
from ceteris.agents.question import QuestionAgentError, QuestionDraft, column_schema, draft_question
from ceteris.agents.report import draft_report, render_markdown, template_paragraph
from ceteris.agents.rollout import RolloutAgentError, RolloutDraft, draft_rollout_docs
from ceteris.connectors import SourceDoc
from ceteris.core import analyze
from ceteris.coverage import Coverage, build_coverage
from ceteris.llm.provider import Provider
from ceteris.readiness import Readiness, build_readiness
from ceteris.readout import build_readout
from ceteris.refusal import explain_refusal
from ceteris.schema import CausalQuestion, RolloutStory, Verdict
from ceteris.templates import get as get_template
from ceteris.trace import Trace, dataset_fingerprint, sha256_text

AUTO = "accepted automatically, not checked by a person"


class AskError(RuntimeError):
    """The run can't continue without a person (for example no question could be drafted)."""


class Checkpoints(Protocol):
    def question(
        self, draft: QuestionDraft | None, error: str, columns: list[dict]
    ) -> CausalQuestion: ...

    def rollout(self, draft: RolloutDraft | None, error: str) -> RolloutStory: ...

    def covariates(
        self, proposed: list[str], roles: RolesDraft | None, candidates: list[str]
    ) -> tuple[list[str], bool]:
        """Return (covariates, confirmed_measured_before_the_change)."""
        ...


class AutoAccept:
    """Unattended runs (`--yes`, the e2e eval). Takes every draft as it is; never invents one."""

    how = AUTO

    def question(self, draft, error, columns):
        if draft is None:
            raise AskError(f"no question could be drafted ({error}); run without --yes")
        return draft.question

    def rollout(self, draft, error):
        if draft is None:
            return RolloutStory(assignment_type="unknown")
        return draft.story

    def covariates(self, proposed, roles, candidates):
        return list(proposed), bool(proposed)


@dataclass
class AskInputs:
    question: str
    df: pd.DataFrame
    notes: list[SourceDoc] = field(default_factory=list)
    descriptions: dict[str, str] | None = None
    placebo: str | None = None
    placebo_where: str = (
        "choose one with --placebo"  # how the reader can give the placebo test a number
    )
    missing: str = "refuse"
    seed: int = 0
    llm_report: bool = True
    data_name: str = "the data file"
    flag: RolloutDraft | None = None  # ADR-017: rollout read from flag rules, no LLM
    baseline: str = ""  # ADR-014: the outcome measured before a dated launch
    pre_baseline: str = ""
    template: str = ""  # ADR-020: use-case template whose columns the readiness report checks
    treated_value: str | None = None  # ADR-051: which value of the change column got the change
    # ADR-021 (agent mode): choices already made by the agent; the matching LLM step is skipped.
    preset_question: CausalQuestion | None = None
    preset_covariates: list[str] | None = None


@dataclass
class RunResult:
    question: CausalQuestion | None
    story: RolloutStory | None
    verdict: Verdict | None
    readout: dict | None
    markdown: str
    trace: Trace
    error: str = ""
    coverage: Coverage | None = None
    readiness: Readiness | None = None


def readiness_markdown(r: Readiness) -> str:
    return "\n## Is the data ready?\n\n" + "\n".join(r.lines()) + "\n"


def _evidence_lines(story: RolloutStory, docs: list[SourceDoc]) -> list[str]:
    by_url = {d.url: d for d in docs}
    out = []
    for e in story.evidence:
        d = by_url.get(e.url_or_path)
        if e.source == "github":
            where = f"cited from {e.url_or_path}"
        elif d is not None and d.source == "flags":
            where = f"read from the flag's rules ({e.url_or_path})"
        elif d is not None:
            where = f"from your notes ({e.url_or_path})"
        else:
            where = "stated by you, not cited from a document"
        out.append(f'"{e.quote}" ({where})')
    if not story.evidence:
        out.append(f"Rollout type '{story.assignment_type}' has no supporting quote.")
    if story.selection_on:
        out.append("What decided who got it: " + ", ".join(story.selection_on))
    return out


def _progress(checkpoints: Checkpoints, provider: Provider, message: str) -> None:
    """A line while the AI works (ADR-056), so the screen isn't blank for half a minute."""
    show = getattr(checkpoints, "progress", None)
    if show and getattr(provider, "available", True):
        show(message)


def ask(inputs: AskInputs, provider: Provider, checkpoints: Checkpoints, trace: Trace) -> RunResult:
    df = inputs.df
    model = getattr(provider, "model", None)
    auto = isinstance(checkpoints, AutoAccept)
    trace.step(
        "inputs",
        {
            "question": inputs.question,
            "data": dataset_fingerprint(df),
            "notes": [
                {
                    "source": d.source,
                    "url": d.url,
                    "sha256": sha256_text(d.text),
                    "chars": len(d.text),
                }
                for d in inputs.notes
            ],
            "placebo": inputs.placebo,
            "missing": inputs.missing,
            "checkpoints": AUTO if auto else "person",
        },
    )

    # 1. Question
    t0, qd, err = time.time(), None, ""
    if inputs.preset_question is not None:
        qd = QuestionDraft(inputs.preset_question, "set by the agent", (), 1, 0, 0)
    else:
        _progress(checkpoints, provider, "Reading your question...")
        try:
            qd = draft_question(provider, inputs.question, df, inputs.descriptions)
        except (QuestionAgentError, Exception) as e:  # noqa: BLE001 - any failure goes to person
            err = f"{type(e).__name__}: {e}"[:300]
    trace.step(
        "question_agent",
        {"columns": column_schema(df, inputs.descriptions)},
        qd.question if qd else {"error": err},
        seconds=time.time() - t0,
        model=model,
        input_tokens=qd.input_tokens if qd else 0,
        output_tokens=qd.output_tokens if qd else 0,
    )
    q = checkpoints.question(qd, err, column_schema(df, inputs.descriptions))
    if inputs.baseline:  # given by the person on the command line, never drafted by the LLM
        q = CausalQuestion(
            **{**q.model_dump(), "baseline": inputs.baseline, "pre_baseline": inputs.pre_baseline}
        )
    trace.step("checkpoint_question", outputs=q, note=_how(checkpoints, qd and qd.question, q))

    # 2. Rollout
    t0, rd, err = time.time(), None, ""
    if inputs.flag is not None:
        rd = inputs.flag  # deterministic: the flag's own rules (ADR-017)
    elif inputs.notes:
        _progress(checkpoints, provider, "Reading your launch notes...")
        try:
            rd = draft_rollout_docs(
                provider, inputs.notes, df, q.treatment, q.outcome, inputs.descriptions
            )
        except (RolloutAgentError, Exception) as e:  # noqa: BLE001
            err = f"{type(e).__name__}: {e}"[:300]
    else:
        err = "no rollout notes or GitHub links were given"
    trace.step(
        "rollout_agent",
        {"documents": [d.url for d in inputs.notes]},
        {
            "story": rd.story,
            "explanation": rd.explanation,
            "ambiguities": rd.ambiguities,
            "missing_drivers": rd.missing_drivers,
        }
        if rd
        else {"error": err},
        seconds=time.time() - t0,
        model=model if inputs.notes and inputs.flag is None else None,
        input_tokens=rd.input_tokens if rd else 0,
        output_tokens=rd.output_tokens if rd else 0,
    )
    story = checkpoints.rollout(rd, err)
    trace.step("checkpoint_rollout", outputs=story, note=_how(checkpoints, rd and rd.story, story))
    named = list(dict.fromkeys([*story.selection_on, *(rd.missing_drivers if rd else [])]))
    cov = build_coverage(
        [str(c) for c in df.columns],
        len(df),
        named,
        story.assignment_type,
        [(d.source, d.title, d.url) for d in inputs.notes],
        inputs.data_name,
    )
    trace.step("coverage", outputs=cov.as_dict())
    cov_md = "\n## What Ceteris could see\n\n" + "\n".join(cov.lines()) + "\n"

    # 3. Data: column roles (suggestion) -> person confirms covariates -> prepare
    reserved = {q.treatment, q.outcome, inputs.placebo, q.baseline, q.pre_baseline, q.group}
    candidates = [str(c) for c in df.columns if c not in reserved]
    roles, t0, err = None, time.time(), ""
    if inputs.preset_covariates is not None:
        pass  # the agent chose them and declared them measured before the launch
    elif story.assignment_type in ("randomized", "opt_in", "targeted", "staggered"):
        _progress(checkpoints, provider, "Sorting your columns into before and after the change...")
        try:
            roles = draft_roles(provider, df, q.treatment, q.outcome, inputs.descriptions)
        except Exception as e:  # noqa: BLE001
            err = f"{type(e).__name__}: {e}"[:300]
    proposed = [c for c in candidates if roles and roles.roles.get(c) == "before"]
    trace.step(
        "data_roles_agent",
        outputs={"roles": roles.roles, "reasons": roles.reasons} if roles else {"error": err},
        seconds=time.time() - t0,
        model=model if roles else None,
        input_tokens=roles.input_tokens if roles else 0,
        output_tokens=roles.output_tokens if roles else 0,
    )
    if inputs.preset_covariates is not None:
        covs, confirmed = [c for c in inputs.preset_covariates if c in candidates], True
    elif story.assignment_type == "unknown":
        # ADR-056: no method can be justified, so don't ask the person to pick traits for nothing.
        covs, confirmed = [], False
    else:
        covs, confirmed = checkpoints.covariates(proposed, roles, candidates)
    trace.step(
        "checkpoint_covariates",
        outputs={"covariates": covs, "confirmed_before_change": confirmed},
        note=AUTO + " (from Gemini's column roles)" if auto else "person",
    )
    caveats = []
    if auto:
        caveats.append(
            "The question, rollout and adjusted-for columns were " + AUTO + ". Check them before "
            "acting on this answer."
        )
    if covs and not confirmed and story.assignment_type in ("opt_in", "targeted", "staggered"):
        raise AskError(
            "a fair comparison can only use traits known before the change. Run again and leave "
            "out anything measured after it"
        )

    try:
        prep = prepare(
            df,
            q.treatment,
            q.outcome,
            covs,
            story.selection_on,
            inputs.placebo,
            inputs.missing,  # type: ignore[arg-type]
            [b for b in (q.baseline, q.pre_baseline) if b],
            [q.group] if q.group else [],
            treated_value=inputs.treated_value,
        )
    except DataError as e:
        trace.step("prepare", outputs={"error": str(e)})
        ready = _readiness(inputs, q, story, named, covs, None, str(e))
        trace.step("readiness", outputs=ready.as_dict())
        md = f"# No analysis\n\n{e}\n" + readiness_markdown(ready) + cov_md
        return RunResult(q, story, None, None, md, trace, str(e), cov, ready)
    # ADR-019: is the data enough? Computed before the method runs; facts only, no LLM.
    ready = _readiness(inputs, q, story, named, list(prep.covariates), prep.df, "")
    trace.step("readiness", outputs=ready.as_dict())
    story = story.model_copy(update={"selection_on": prep.drivers})
    data_lines = describe(prep.report)
    trace.step("prepare", outputs={"covariates": prep.covariates, "report": prep.report})

    # 4-6. Method, estimate, checks (deterministic)
    show = getattr(checkpoints, "progress", None)
    if show:
        show("Computing the answer and running the checks...")
    t0 = time.time()
    verdict = analyze(prep.df, q, story, list(prep.covariates), inputs.placebo, inputs.seed)
    trace.step("analyze", outputs=verdict, seconds=time.time() - t0)

    # 7. Report: deterministic readout, plus fenced plain words
    binary = set(pd.unique(prep.df[q.outcome])) <= {0, 1}
    explanation = None
    if verdict.label == "refused":
        explanation = explain_refusal(
            verdict,
            q,
            story,
            ready,
            [str(c) for c in df.columns],
            named,
            rd.ambiguities if rd else (),
        )
        trace.step("refusal_explanation", outputs=explanation)
    readout = build_readout(
        verdict, q, binary, inputs.descriptions, prep.report, inputs.placebo_where, explanation
    )
    evidence = _evidence_lines(story, inputs.notes)
    plain, t0 = template_paragraph(readout), time.time()
    if inputs.llm_report:
        _progress(checkpoints, provider, "Writing the plain-words summary...")
        try:
            rep = draft_report(provider, verdict, readout, inputs.question, data_lines, evidence)
            plain = rep.plain_words
            trace.step(
                "report_agent",
                outputs={
                    "used_llm": rep.used_llm,
                    "violations": rep.violations,
                    "rejected_text": rep.rejected_text,
                },
                seconds=time.time() - t0,
                model=model,
                input_tokens=rep.input_tokens,
                output_tokens=rep.output_tokens,
                note="" if rep.used_llm else "fence rejected the text; template used",
            )
        except Exception as e:  # noqa: BLE001 - the template is always available
            trace.step("report_agent", outputs={"error": f"{type(e).__name__}: {e}"[:300]})
    md = render_markdown(readout, plain, data_lines, evidence, verdict.label, caveats)
    md += readiness_markdown(ready) + cov_md
    trace.step("report", outputs={"markdown": md})
    return RunResult(q, story, verdict, readout, md, trace, coverage=cov, readiness=ready)


def _readiness(inputs, q, story, named, covs, prepared, error) -> Readiness:
    return build_readiness(
        inputs.df,
        q.treatment,
        q.outcome,
        story.assignment_type,
        named,
        covs,
        prepared,
        error,
        q.baseline,
        q.pre_baseline,
        get_template(inputs.template) if inputs.template else None,
        q.estimand,
    )


def _how(cp: Checkpoints, drafted, final) -> str:
    if isinstance(cp, AutoAccept):
        return AUTO
    if drafted is None:
        return "entered by the person (no draft)"
    return "accepted by the person" if drafted == final else "edited by the person"
