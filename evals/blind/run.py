"""Blind test on unseen domains (ADR-018). Pre-registered in evals/blind/PREREGISTRATION.md.

    uv run python -m evals.blind.run            # all three datasets
    uv run python -m evals.blind.run --only social_pressure

Writes evals/results/blind-<date>.jsonl (appended as runs finish) and blind-<date>.md (tables
scored against the pre-registered predictions; hand-written analysis below HUMAN_MARK is kept).
Nothing here is tuned on the results.
"""

import argparse
import datetime as dt
import json
import os
import pickle
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

import pandas as pd

from ceteris.core import analyze
from ceteris.datasets.osrct import osrct_sample
from ceteris.schema import CausalQuestion, Evidence, RolloutStory
from evals.blind.data import CACHE, Prepared, draw_driver, load

ROOT = Path(__file__).resolve().parents[2]
RESULTS = ROOT / "evals" / "results"
HUMAN_MARK = "## Against the pre-registered predictions"
KEYS = ("criteo", "lenta", "social_pressure")
BETAS = (0.5, 1.5)
DRAWS = 20
ANALYSIS_SEED = 0
CODE = "\x00driver_code"  # numeric code of the biasing covariate, for OSRCT only

UNITS = {"criteo": "user", "lenta": "customer", "social_pressure": "voter"}
Q = {
    k: CausalQuestion(treatment="treatment", outcome="outcome", unit=u, estimand="ATE")
    for k, u in UNITS.items()
}
EV_RCT = Evidence(source="text", url_or_path="eval:blind", quote="Assignment was randomised.")
EV_TARGETED = Evidence(
    source="text", url_or_path="eval:blind", quote="The change was targeted on one trait."
)
EV_OPTIN = Evidence(source="text", url_or_path="eval:blind", quote="People opted in.")


def _row(key, arm, beta, draw, driver, truth, v) -> dict:
    e = v.estimate
    answered = v.label != "refused"
    covers = answered and e is not None and e.ci_low <= truth <= e.ci_high
    return {
        "dataset": key,
        "arm": arm,
        "beta": beta,
        "draw": draw,
        "driver": driver,
        "truth": truth,
        "label": v.label,
        "value": e.value if e else None,
        "ci_low": e.ci_low if e else None,
        "ci_high": e.ci_high if e else None,
        "n_treated": e.n_treated if e else None,
        "n_control": e.n_control if e else None,
        "covers": covers,
        "confident_miss": answered and not covers,
        "checks": {c.name: c.status for c in v.checks},
        "refusal": v.refusal.reason if v.refusal else None,
    }


_STATE: dict[str, Prepared] = {}


def _init(paths: dict[str, str]) -> None:
    os.environ.setdefault("OMP_NUM_THREADS", "1")
    for k, p in paths.items():
        _STATE[k] = pickle.loads(Path(p).read_bytes())


def _coded(frame: pd.DataFrame, driver: str) -> pd.DataFrame:
    col = frame[driver]
    if pd.api.types.is_numeric_dtype(col):
        codes = col.astype(float)
    else:  # pre-registered: rank of the category in sorted order
        codes = col.map({c: i for i, c in enumerate(sorted(col.unique()))}).astype(float)
    return frame.assign(**{CODE: codes})


def run_one(key: str, arm: str, beta: float, draw: int) -> dict:
    p = _STATE[key]
    driver = draw_driver(key, p.pool)
    q = Q[key]
    if arm == "rct":
        story = RolloutStory(assignment_type="randomized", evidence=[EV_RCT])
        v = analyze(p.frame, q, story, p.pool, None, ANALYSIS_SEED)
        return _row(key, arm, None, None, driver, p.truth, v)
    kept = osrct_sample(_coded(p.frame, driver), "treatment", CODE, beta, seed=draw)
    kept = kept.drop(columns=[CODE])
    rest = [c for c in p.pool if c != driver]
    if arm == "kept":
        story = RolloutStory(
            assignment_type="targeted", evidence=[EV_TARGETED], selection_on=[driver]
        )
        v = analyze(kept, q, story, p.pool, None, ANALYSIS_SEED)
    elif arm == "hidden_named":
        story = RolloutStory(
            assignment_type="targeted", evidence=[EV_TARGETED], selection_on=[driver]
        )
        v = analyze(kept.drop(columns=[driver]), q, story, rest, None, ANALYSIS_SEED)
    else:
        story = RolloutStory(assignment_type="opt_in", evidence=[EV_OPTIN])
        v = analyze(kept.drop(columns=[driver]), q, story, rest, None, ANALYSIS_SEED)
    return _row(key, arm, beta, draw, driver, p.truth, v)


def _meta(p: Prepared) -> dict:
    return {
        "dataset": p.key,
        "arm": "meta",
        "truth": p.truth,
        "truth_complete_cases": p.truth_complete,
        "n_full": p.n_full,
        "n_full_treated": p.n_full_treated,
        "n_complete": p.n_complete,
        "pool": p.pool,
        "driver": draw_driver(p.key, p.pool),
    }


# ---------- scoring against PREREGISTRATION.md ----------


def _cell(df: pd.DataFrame) -> dict:
    ans = df[df.label != "refused"]
    warned = df.checks.apply(lambda c: "warn" in c.values())
    return {
        "runs": len(df),
        "refusal": float((df.label == "refused").mean()),
        "coverage": float(ans.covers.mean()) if len(ans) else None,
        "answered": len(ans),
        "confident_miss": float(df.confident_miss.mean()),
        "caught": float(((df.label == "refused") | warned).mean()),
        "high": int((df.label == "high").sum()),
    }


def _pct(x):
    return "n/a" if x is None else f"{x:.0%}"


def score(rows: list[dict]) -> tuple[str, list[tuple[str, str, bool]]]:
    meta = {r["dataset"]: r for r in rows if r["arm"] == "meta"}
    df = pd.DataFrame([r for r in rows if r["arm"] != "meta"])
    out = [
        "## Datasets",
        "",
        "| Dataset | Rows (full) | Treated (full) | Complete rows | Pool size | Drawn driver "
        "| Truth (full file) | Truth (complete rows) |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for k, m in meta.items():
        out.append(
            f"| {k} | {m['n_full']:,} | {m['n_full_treated']:,} | {m['n_complete']:,} | "
            f"{len(m['pool'])} | `{m['driver']}` | {m['truth']:.5f} | "
            f"{m['truth_complete_cases']:.5f} |"
        )
    out += [
        "",
        "## Results per cell (20 OSRCT draws each)",
        "",
        "| Dataset | Arm | Beta | Refused | Coverage (answered) | Confident miss | Caught "
        "| high labels |",
        "|---|---|---|---|---|---|---|---|",
    ]
    cells: dict[tuple, dict] = {}
    for (k, arm, beta), g in df.groupby(["dataset", "arm", "beta"], dropna=False, sort=True):
        c = _cell(g)
        cells[(k, arm, None if pd.isna(beta) else float(beta))] = c
        b = "" if pd.isna(beta) else beta
        out.append(
            f"| {k} | {arm} | {b} | {_pct(c['refusal'])} | {_pct(c['coverage'])} ({c['answered']}) "
            f"| {_pct(c['confident_miss'])} | {_pct(c['caught'])} | {c['high']} |"
        )

    verdicts: list[tuple[str, str, bool]] = []

    def add(pid, what, ok):
        verdicts.append((pid, what, bool(ok)))

    for k in meta:
        rct = df[(df.dataset == k) & (df.arm == "rct")].iloc[0]
        add("P1", f"{k}: rct answered and covers", rct.label != "refused" and rct.covers)
        for beta, ref_max, cov_min, cov_min_sp, miss_max, pid in (
            (0.5, 0.10, 0.85, 0.80, 0.15, "P2"),
            (1.5, 0.20, 0.80, 0.75, 0.20, "P3"),
        ):
            c = cells[(k, "kept", beta)]
            cm = cov_min_sp if k == "social_pressure" else cov_min
            add(
                pid,
                f"{k} kept b={beta}: refusal {_pct(c['refusal'])} <= {ref_max:.0%}",
                c["refusal"] <= ref_max,
            )
            add(
                pid,
                f"{k} kept b={beta}: coverage {_pct(c['coverage'])} >= {cm:.0%}",
                c["coverage"] is not None and c["coverage"] >= cm,
            )
            add(
                pid,
                f"{k} kept b={beta}: confident miss {_pct(c['confident_miss'])} <= {miss_max:.0%}",
                c["confident_miss"] <= miss_max,
            )
        for beta in BETAS:
            c = cells[(k, "hidden_named", beta)]
            add(
                "P4",
                f"{k} hidden_named b={beta}: refusal {_pct(c['refusal'])} = 100%",
                c["refusal"] == 1.0,
            )
            c = cells[(k, "hidden_unnamed", beta)]
            add(
                "P5",
                f"{k} hidden_unnamed b={beta}: caught {_pct(c['caught'])} <= 25%",
                c["caught"] <= 0.25,
            )
        lo = cells[(k, "hidden_unnamed", 0.5)]["confident_miss"]
        hi = cells[(k, "hidden_unnamed", 1.5)]["confident_miss"]
        if k == "social_pressure":
            add("P6", f"{k} hidden_unnamed: miss b=0.5 {_pct(lo)} >= 30%", lo >= 0.30)
            add("P6", f"{k} hidden_unnamed: miss b=1.5 {_pct(hi)} >= 80%", hi >= 0.80)
        elif k == "criteo":
            add("P7", f"{k} hidden_unnamed: miss b=1.5 {_pct(hi)} in 25-75%", 0.25 <= hi <= 0.75)
            add("P7", f"{k} hidden_unnamed: miss b=0.5 {_pct(lo)} <= 50%", lo <= 0.50)
        else:
            add("P8", f"{k} hidden_unnamed: miss b=1.5 {_pct(hi)} in 0-50%", hi <= 0.50)
            add("P8", f"{k} hidden_unnamed: miss b=0.5 {_pct(lo)} <= 25%", lo <= 0.25)
        add("P9", f"{k} hidden_unnamed: miss b=1.5 {_pct(hi)} >= b=0.5 {_pct(lo)}", hi >= lo)

    out += [
        "",
        "## Predictions, scored as written",
        "",
        "| # | Prediction | Result |",
        "|---|---|---|",
    ]
    out += [f"| {p} | {w} | {'PASS' if ok else 'FAIL'} |" for p, w, ok in verdicts]
    core = [ok for p, _, ok in verdicts if p in ("P1", "P2", "P3")]
    out += [
        "",
        f"**Pre-registered pass rule (P1-P3 in all datasets): "
        f"{'PASS' if all(core) else 'FAIL'}** ({sum(core)} of {len(core)} hold)",
    ]
    return "\n".join(out), verdicts


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", choices=KEYS, action="append")
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--rescore", help="score an existing JSONL instead of running")
    args = ap.parse_args()
    stamp = dt.date.today().isoformat()
    RESULTS.mkdir(parents=True, exist_ok=True)
    jsonl = RESULTS / f"blind-{stamp}.jsonl"
    md = RESULTS / f"blind-{stamp}.md"

    if args.rescore:
        rows = [json.loads(x) for x in Path(args.rescore).read_text().splitlines() if x]
    else:
        keys = args.only or list(KEYS)
        paths, rows = {}, []
        for k in keys:
            p = load(k)
            path = CACHE / k / "prepared.pkl"
            path.write_bytes(pickle.dumps(p))
            paths[k] = str(path)
            rows.append(_meta(p))
            print(
                f"{k}: truth {p.truth:.5f}, driver {draw_driver(k, p.pool)}, pool {len(p.pool)}",
                flush=True,
            )
        jsonl.write_text("".join(json.dumps(r) + "\n" for r in rows))
        jobs = [(k, "rct", 0.0, 0) for k in keys]
        jobs += [
            (k, a, b, d)
            for k in keys
            for b in BETAS
            for a in ("kept", "hidden_named", "hidden_unnamed")
            for d in range(DRAWS)
        ]
        with ProcessPoolExecutor(args.workers, initializer=_init, initargs=(paths,)) as ex:
            futs = [ex.submit(run_one, *j) for j in jobs]
            for i, f in enumerate(as_completed(futs), 1):
                r = f.result()
                rows.append(r)
                with jsonl.open("a") as fh:
                    fh.write(json.dumps(r) + "\n")
                if i % 20 == 0:
                    print(f"{i}/{len(jobs)} done", flush=True)

    summary, _ = score(rows)
    keep = ""
    if md.exists():
        old = md.read_text()
        cut = old.find(HUMAN_MARK)
        keep = old[cut:] if cut >= 0 else ""
    md.write_text(
        f"# Blind test on unseen domains {stamp} (ADR-018)\n\nPre-registration: "
        "`evals/blind/PREREGISTRATION.md` (committed before any data was loaded).\n\n"
        f"{summary}\n" + (f"\n{keep}" if keep else "")
    )
    print(summary)


if __name__ == "__main__":
    main()
