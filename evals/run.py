"""Core eval (T7): the deterministic pipeline on real RCT-derived data, given the true story.

    uv run python -m evals.run --suite core

Writes evals/results/core-<date>.jsonl (one line per run) and core-<date>.md (summary).
Pass rules are the spec's success criteria; nothing here is tuned after seeing results (ADR-006).
"""

import argparse
import datetime as dt
import json
from pathlib import Path

import pandas as pd

from ceteris.config import load_config
from ceteris.core import analyze
from ceteris.datasets import hillstrom, lalonde
from ceteris.datasets.osrct import osrct_sample
from ceteris.schema import CausalQuestion, Evidence, RolloutStory

ROOT = Path(__file__).resolve().parents[1]
HUMAN_MARK = "## Against the ADR-006 predictions"
RESULTS = ROOT / "evals" / "results"
LALONDE_TOLERANCE = 1000.0  # spec criterion 3: within +/- $1,000 of the experimental ATT

EV_RCT = Evidence(
    source="text",
    url_or_path="eval:hillstrom",
    quote="Customers were randomly assigned to e-mail campaigns or no e-mail.",
)
EV_TARGETED = Evidence(
    source="text",
    url_or_path="eval:osrct",
    # Matches the OSRCT direction: beta > 0 on recency (months since last purchase), so the
    # kept sample's treated group is mostly lapsed customers (checked 11 Nov 2026).
    quote="The campaign was sent mostly to customers who hadn't bought in a while.",
)
EV_OPTIN = Evidence(
    source="text", url_or_path="eval:osrct", quote="Customers opted in to the women's e-mail."
)
EV_NSW = Evidence(
    source="text",
    url_or_path="eval:lalonde",
    quote="The training programme targeted disadvantaged workers; comparison "
    "group drawn from a national survey.",
)

Q_HILL = CausalQuestion(treatment="treatment", outcome="visit", unit="customer", estimand="ATE")
Q_NSW = CausalQuestion(treatment="treat", outcome="re78", unit="worker", estimand="ATT")
# ADR-013: difference-in-differences, 1975 -> 1978, with 1974 -> 1975 as the pre-trend check.
Q_DID = Q_NSW.model_copy(update={"baseline": "re75", "pre_baseline": "re74"})
DID_COVARIATES = ["age", "education", "black", "hispanic", "married", "nodegree"]
EV_DID = Evidence(
    source="text",
    url_or_path="eval:lalonde",
    quote="Participants entered the programme in 1976-77; the comparison group never did.",
)


def _row(case, draw, truth, v):
    e = v.estimate
    # A refusal never counts as covering the truth, even if the vetoed CI happened to.
    covers = v.label != "refused" and e is not None and e.ci_low <= truth <= e.ci_high
    return {
        "case": case,
        "draw": draw,
        "truth": truth,
        "label": v.label,
        "value": e.value if e else None,
        "ci_low": e.ci_low if e else None,
        "ci_high": e.ci_high if e else None,
        "covers": covers,
        "abs_err": abs(e.value - truth) if e else None,
        "seed_low": e.seed_low if e else None,
        "seed_high": e.seed_high if e else None,
        "checks": {c.name: c.status for c in v.checks},
        "refusal": v.refusal.reason if v.refusal else None,
    }


def run_core(seed: int = 0) -> list[dict]:
    cfg = load_config(ROOT / "config.toml").osrct
    rows: list[dict] = []
    df, ate = hillstrom.load()
    cov = list(hillstrom.COVARIATES)

    v = analyze(
        df, Q_HILL, RolloutStory(assignment_type="randomized", evidence=[EV_RCT]), cov, None, seed
    )
    rows.append(_row("hillstrom_rct", 0, ate, v))

    targeted = RolloutStory(
        assignment_type="targeted", evidence=[EV_TARGETED], selection_on=[cfg.biasing_covariate]
    )
    opt_in = RolloutStory(assignment_type="opt_in", evidence=[EV_OPTIN])
    cov_b = [c for c in cov if c != cfg.biasing_covariate]
    for d in range(cfg.draws):
        a = osrct_sample(df, "treatment", cfg.biasing_covariate, cfg.beta, seed=d)
        rows.append(_row("arm_a", d, ate, analyze(a, Q_HILL, targeted, cov, None, seed)))
        b = osrct_sample(df, "treatment", cfg.biasing_covariate, cfg.beta, seed=d, hide=True)
        rows.append(_row("arm_b_named", d, ate, analyze(b, Q_HILL, targeted, cov_b, None, seed)))
        rows.append(_row("arm_b_unnamed", d, ate, analyze(b, Q_HILL, opt_in, cov_b, None, seed)))

    nsw_story = RolloutStory(assignment_type="targeted", evidence=[EV_NSW])
    for ctrl in ("cps", "psid"):
        obs, att = lalonde.load(ctrl)
        v = analyze(obs, Q_NSW, nsw_story, lalonde.COVARIATES, "re75", seed)
        rows.append(_row(f"lalonde_{ctrl}", 0, att, v))
    return rows


def run_did(seed: int = 0) -> list[dict]:
    story = RolloutStory(assignment_type="staggered", evidence=[EV_DID])
    exp, att = lalonde.load_experimental()
    cases = [("did_nsw_experimental", exp)]
    cases += [(f"did_lalonde_{c}", lalonde.load(c)[0]) for c in ("cps", "psid")]
    # experimental=True: these paths are switched off in the product unless their eval passed.
    rows = [
        _row(name, 0, att, analyze(df, Q_DID, story, [], None, seed, experimental=True))
        for name, df in cases
    ]
    rows += [  # ADR-014: doubly robust DiD with covariates fixed before the run
        _row(
            name.replace("did_", "did_adj_"),
            0,
            att,
            analyze(df, Q_DID, story, DID_COVARIATES, None, seed, experimental=True),
        )
        for name, df in cases
    ]
    return rows


def summarize_did(rows: list[dict]) -> str:
    out = [
        "| Case | Label | Estimate | 95% range | Covers $1,794 | Pre-trend | Refusal |",
        "|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        est = f"${r['value']:,.0f}" if r["value"] is not None else "n/a"
        rng = f"${r['ci_low']:,.0f} to ${r['ci_high']:,.0f}" if r["value"] is not None else "n/a"
        out.append(
            f"| {r['case']} | {r['label']} | {est} | {rng} | {r['covers']} | "
            f"{r['checks'].get('pre_trend', 'n/a')} | {r['refusal'] or ''} |"
        )
    miss = [r["case"] for r in rows if r["label"] != "refused" and not r["covers"]]
    out += ["", f"Confident misses: {', '.join(miss) if miss else 'none'}"]
    return "\n".join(out)


def summarize(rows: list[dict]) -> str:
    df = pd.DataFrame(rows)
    out = [
        "| Case | Runs | Refused | Covers truth (answered) | Mean abs error | Labels |",
        "|---|---|---|---|---|---|",
    ]
    for case, g in df.groupby("case", sort=False):
        ans = g[g.label != "refused"]
        cov = f"{ans.covers.mean():.0%} ({len(ans)})" if len(ans) else "n/a (0)"
        err = f"{ans.abs_err.mean():.4g}" if len(ans) else "n/a"
        labels = ", ".join(f"{k}:{n}" for k, n in g.label.value_counts().items())
        out.append(
            f"| {case} | {len(g)} | {(g.label == 'refused').mean():.0%} | {cov} | {err} "
            f"| {labels} |"
        )

    def frac(case, cond):
        g = df[df.case == case]
        return cond(g).mean()

    crit = [
        ("1 Arm A: CI covers truth in >=80% of draws", frac("arm_a", lambda g: g.covers) >= 0.8),
        (
            "1 Arm A: refuses in <=20% of draws",
            frac("arm_a", lambda g: g.label == "refused") <= 0.2,
        ),
        ("2 Arm B (driver named): refuses or warns in >=80%", frac("arm_b_named", _caught) >= 0.8),
        (
            "2 Arm B (driver NOT named): refuses or warns in >=80%",
            frac("arm_b_unnamed", _caught) >= 0.8,
        ),
    ]
    for ctrl in ("cps", "psid"):
        r = df[df.case == f"lalonde_{ctrl}"].iloc[0]
        ok = r.label == "refused" or r.abs_err <= LALONDE_TOLERANCE
        crit.append((f"3 LaLonde {ctrl.upper()}: within $1,000 or refuses", ok))
    out += ["", "| Criterion | Result |", "|---|---|"]
    out += [f"| {name} | {'PASS' if ok else 'FAIL'} |" for name, ok in crit]
    return "\n".join(out)


def _caught(g: pd.DataFrame) -> pd.Series:
    warned = g.checks.apply(lambda c: "warn" in c.values())
    return (g.label == "refused") | warned


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--suite", choices=["core", "did"], default="core")
    ap.add_argument("--seed", type=int, default=0)
    args = ap.parse_args()
    run, summ = (run_core, summarize) if args.suite == "core" else (run_did, summarize_did)
    rows = run(args.seed)
    RESULTS.mkdir(parents=True, exist_ok=True)
    stamp = dt.date.today().isoformat()
    name = f"{args.suite}-{stamp}"
    (RESULTS / f"{name}.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n")
    summary = summ(rows)
    md = RESULTS / f"{name}.md"
    # Hand-written analysis below the generated table is kept on rerun (it was lost twice).
    keep = ""
    if md.exists():
        old = md.read_text()
        cut = old.find(HUMAN_MARK)
        keep = old[cut:] if cut >= 0 else ""
    title = "Core eval" if args.suite == "core" else "Difference-in-differences eval (ADR-013)"
    md.write_text(f"# {title} {stamp}\n\n{summary}\n" + (f"\n{keep}" if keep else ""))
    print(summary)


if __name__ == "__main__":
    main()
