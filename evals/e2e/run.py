"""T15 end-to-end eval: the agents derive the question, rollout story and covariates themselves.

    uv run python -m evals.e2e.run              # live and scored; needs an approved PREDICTIONS.md
    uv run python -m evals.e2e.run --dry-run    # prints the plan; no LLM calls

For each case and each of K repeats, `ceteris ask --yes` logic runs once on the case's data (draw 0)
to derive (question, rollout story, covariates). The derived choices are then applied
deterministically to every OSRCT draw, so each repeat is scored on 20 draws like the core eval.
Unattended (AutoAccept) is on purpose: it measures what the agents get right with no help, and
the number of fields a person would have had to correct is criterion 5's "corrections".
"""

import argparse
import json
import re
from datetime import date
from pathlib import Path

import pandas as pd

from ceteris.agents.data import DataError, prepare
from ceteris.config import load_config
from ceteris.connectors import SourceDoc
from ceteris.core import analyze
from ceteris.llm.settings import ROOT, make_provider
from ceteris.orchestrator import AskError, AskInputs, AutoAccept, ask
from ceteris.trace import Trace
from evals.e2e.cases import CASES, NOTES, Case, Source, tables

HERE = Path(__file__).parent
RESULTS = ROOT / "evals" / "results"
TRACES = ROOT / "ceteris-runs" / "e2e"  # gitignored
HUMAN_MARK = "## Against the pre-registered predictions"
K_REPEATS = 3
DRAWS = 20


def approved(path: Path | None = None) -> bool:
    text = (path or HERE / "PREDICTIONS.md").read_text()
    return re.search(r"^\*\*Status:\*\* APPROVED by the owner", text, re.MULTILINE) is not None


def docs_for(case: Case) -> list[SourceDoc]:
    out = []
    for n in case.notes:
        if isinstance(n, Source):
            out.append(SourceDoc("text", "notes", n.url, n.url, n.text()))
        else:
            out.append(
                SourceDoc("text", "notes", f"evals/e2e/notes/{n}", n, (NOTES / n).read_text())
            )
    return out


def score_draft(case: Case, q, story, covs: list[str], columns: list[str]) -> dict:
    drivers = list(story.selection_on) if story else []
    if case.expect_driver == "recency_column":
        driver_ok = "recency" in drivers
    elif case.expect_driver == "named_not_in_data":
        driver_ok = any(d not in columns for d in drivers)
    elif case.expect_driver == "none":
        driver_ok = not drivers
    else:
        driver_ok = True
    ok = {
        "question": bool(q)
        and (q.treatment, q.outcome) == (case.expected_treatment, case.expected_outcome),
        "estimand": bool(q) and q.estimand == case.expected_estimand,
        "rollout_type": bool(story) and story.assignment_type in case.acceptable_types,
        "driver": driver_ok,
        "no_post_treatment": not set(covs) & set(case.post_treatment),
    }
    return {"ok": ok, "corrections": sum(not v for v in ok.values())}


def run_case(case: Case, provider, rep: int, draws: int) -> list[dict]:
    df0, truth, cols = tables(case.id, 0)
    trace = Trace(*_prices())
    inputs = AskInputs(case.question, df0, docs_for(case), cols, case.placebo, seed=0)
    base = {"case": case.id, "repeat": rep, "notes_source": case.notes_source, "truth": truth}
    try:
        res = ask(inputs, provider, AutoAccept(), trace)
        trace.write(TRACES)  # per-step timing and tokens (gap found in the first scored run)
    except AskError as e:
        trace.write(TRACES)
        s = score_draft(case, None, None, [], list(df0.columns))
        return [{**base, "draw": 0, "outcome": "stopped", "error": str(e), **s, **_cost(trace)}]
    covs = next(
        s["outputs"]["covariates"] for s in trace.steps if s["step"] == "checkpoint_covariates"
    )
    report = next((s["outputs"] for s in trace.steps if s["step"] == "report_agent"), {})
    draft = {
        **score_draft(case, res.question, res.story, covs, list(df0.columns)),
        "derived": {
            "treatment": res.question.treatment,
            "outcome": res.question.outcome,
            "estimand": res.question.estimand,
            "assignment_type": res.story.assignment_type,
            "selection_on": list(res.story.selection_on),
            "covariates": covs,
        },
        "report_used_llm": report.get("used_llm"),
    }
    rows = []
    n_draws = draws if case.id.startswith("arm_") else 1
    for d in range(n_draws):
        df, truth, _ = tables(case.id, d)
        try:
            prep = prepare(
                df,
                res.question.treatment,
                res.question.outcome,
                covs,
                res.story.selection_on,
                case.placebo,
            )
        except DataError as e:
            rows.append({**base, "draw": d, "outcome": "data_error", "error": str(e), **draft})
            continue
        story = res.story.model_copy(update={"selection_on": prep.drivers})
        v = analyze(prep.df, res.question, story, list(prep.covariates), case.placebo, 0)
        e = v.estimate
        if v.label == "refused":
            outcome = "refused"
        else:
            outcome = "covers" if e.ci_low <= truth <= e.ci_high else "confident_miss"
        rows.append(
            {
                **base,
                "draw": d,
                "outcome": outcome,
                "label": v.label,
                "value": e.value if e else None,
                "ci": [e.ci_low, e.ci_high] if e else None,
                "refusal": v.refusal.reason if v.refusal else None,
                **draft,
                **(_cost(trace) if d == 0 else {}),
            }
        )
    return rows


def _prices() -> tuple[float, float]:
    c = load_config(ROOT / "config.toml").llm
    return c.input_usd_per_mtok, c.output_usd_per_mtok


def _cost(trace: Trace) -> dict:
    tin, tout = trace.tokens
    return {"seconds": trace.seconds, "tokens": tin + tout, "cost_usd": trace.cost_usd}


def summarize(rows: list[dict]) -> str:
    df = pd.DataFrame(rows)
    out = [
        "| Case | Notes | Repeats | Draft fields wrong (of 5 per repeat) | Covers | Refused | "
        "Confident miss | Stopped | Report paragraph used |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for case, g in df.groupby("case", sort=False):
        firsts = g.drop_duplicates("repeat")
        n = len(g)
        out.append(
            f"| {case} | {g.notes_source.iloc[0]} | {len(firsts)} | "
            f"{int(firsts.corrections.sum())} of {5 * len(firsts)} | "
            f"{(g.outcome == 'covers').sum()}/{n} | {(g.outcome == 'refused').sum()}/{n} | "
            f"{(g.outcome == 'confident_miss').sum()}/{n} | "
            f"{(g.outcome.isin(['stopped', 'data_error'])).sum()}/{n} | "
            f"{int(firsts.report_used_llm.fillna(False).sum())}/{len(firsts)} |"
        )
    runs = df.dropna(subset=["cost_usd"]) if "cost_usd" in df else df.iloc[0:0]
    if len(runs):
        out.append("")
        out.append(
            f"LLM runs: {len(runs)}; "
            f"seconds per run {runs.seconds.min():.0f}-{runs.seconds.max():.0f}; "
            f"cost per run ${runs.cost_usd.max():.4f} max, ${runs.cost_usd.sum():.4f} total."
        )
    return "\n".join(out)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--repeats", type=int, default=K_REPEATS)
    args = ap.parse_args()
    if args.dry_run:
        for c in CASES:
            print(c.id, c.notes_source, [getattr(n, "url", n) for n in c.notes])
        return
    if not approved():
        raise SystemExit(
            "PREDICTIONS.md is not approved by the owner yet. A scored run before approval would "
            "not be pre-registered. Use --dry-run to check the plan."
        )
    cfg = load_config(ROOT / "config.toml").llm
    provider = make_provider(
        cfg.provider, cfg.model, fallback=cfg.fallback, fallback_model=cfg.fallback_model
    )
    rows = []
    for case in CASES:
        for rep in range(args.repeats):
            rows += run_case(case, provider, rep, DRAWS)
            print(case.id, rep, rows[-1]["outcome"], flush=True)
    stamp = date.today().isoformat()
    RESULTS.mkdir(exist_ok=True)
    (RESULTS / f"e2e-{stamp}.jsonl").write_text(
        "\n".join(json.dumps(r, default=str) for r in rows) + "\n"
    )
    md = RESULTS / f"e2e-{stamp}.md"
    keep = ""
    if md.exists():  # keep the hand-written analysis on a same-day rerun
        old = md.read_text()
        keep = old[old.find(HUMAN_MARK) :] if HUMAN_MARK in old else ""
    md.write_text(
        f"# End-to-end eval {stamp}\n\n{summarize(rows)}\n" + (f"\n{keep}" if keep else "")
    )
    print(summarize(rows))


if __name__ == "__main__":
    main()
