"""Score the rollout agent against the owner's labels (T11).

    uv run python -m evals.rollout.score            # needs labels.csv filled in
    uv run python -m evals.rollout.score --check    # only validates the labels

Writes evals/results/rollout-<date>.jsonl (per item) and .md (summary). The agent sees only each
item's text plus a two-column placeholder table; it never sees the labels.
"""

import argparse
import csv
import datetime as dt
import json
from collections import Counter
from pathlib import Path

import pandas as pd

from ceteris.agents.rollout import RolloutAgentError, draft_rollout
from ceteris.config import load_config
from ceteris.llm.settings import make_provider

HERE = Path(__file__).parent
ROOT = HERE.parents[1]
TYPES = {"randomized", "opt_in", "targeted", "staggered", "unknown"}
PLACEHOLDER = pd.DataFrame({"got_change": [0, 1], "outcome": [0.0, 1.0]})


def load_labels(path: Path = HERE / "labels.csv") -> list[dict]:
    with open(path, newline="") as fh:
        rows = list(csv.DictReader(fh))
    problems = []
    for r in rows:
        t = r["assignment_type"].strip().lower()
        if t not in TYPES:
            problems.append(
                f"{r['id']}: assignment_type '{r['assignment_type']}' is not one of {sorted(TYPES)}"
            )
        r["assignment_type"] = t
        r["drivers"] = [d.strip() for d in r["drivers"].split(";") if d.strip()]
        r["confidence"] = r["confidence"].strip().lower() or "sure"
    if problems:
        raise SystemExit("Labels need fixing:\n  " + "\n  ".join(problems))
    return rows


def score(rows: list[dict]) -> dict:
    """rows carry label fields plus `pred_type`, `pred_drivers`, `error`."""
    n = len(rows)
    ok = [r for r in rows if not r["error"]]
    acc = sum(r["pred_type"] == r["assignment_type"] for r in ok) / n
    has = [r for r in rows if r["drivers"]]
    none = [r for r in rows if not r["drivers"]]
    return {
        "n": n,
        "errors": sum(bool(r["error"]) for r in rows),
        "accuracy": acc,
        "accuracy_sure": _acc([r for r in rows if r["confidence"] == "sure"]),
        "randomized_recall": _acc([r for r in rows if r["assignment_type"] == "randomized"]),
        "driver_named_when_labelled": (
            sum(bool(r["pred_drivers"]) for r in has) / len(has) if has else None
        ),
        "driver_invented_when_none": (
            sum(bool(r["pred_drivers"]) for r in none) / len(none) if none else None
        ),
        "confusions": Counter(
            f"{r['assignment_type']} -> {r['pred_type'] or 'error'}"
            for r in rows
            if r["pred_type"] != r["assignment_type"]
        ),
    }


def _acc(rs: list[dict]) -> float | None:
    return sum(r["pred_type"] == r["assignment_type"] for r in rs) / len(rs) if rs else None


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    labels = load_labels()
    with open(HERE / "items.jsonl") as fh:
        items = {(o := json.loads(line))["id"]: o for line in fh}
    print(f"{len(labels)} labelled items OK")
    if args.check:
        return
    cfg = load_config(ROOT / "config.toml").llm
    provider = make_provider(
        cfg.provider, cfg.model, fallback=cfg.fallback, fallback_model=cfg.fallback_model
    )
    rows = []
    for lab in labels:
        item = items[lab["id"]]
        rec = {**lab, "pred_type": None, "pred_drivers": [], "quotes": [], "error": None}
        try:
            d = draft_rollout(provider, item["text"], PLACEHOLDER, treatment="got_change")
            rec.update(
                pred_type=d.story.assignment_type,
                pred_drivers=list(d.story.selection_on),
                quotes=[e.quote for e in d.story.evidence],
            )
        except (RolloutAgentError, Exception) as e:  # noqa: BLE001 - record and keep scoring
            rec["error"] = f"{type(e).__name__}: {e}"[:300]
        rows.append(rec)
        print(lab["id"], lab["assignment_type"], "->", rec["pred_type"] or rec["error"])
    s = score(rows)
    out = ROOT / "evals" / "results"
    out.mkdir(exist_ok=True)
    stamp = dt.date.today().isoformat()
    (out / f"rollout-{stamp}.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n")
    lines = [f"# Rollout agent eval {stamp}", "", f"Model {cfg.model}, prompt rollout.md v1.", ""]
    lines += [f"- {k}: {v}" for k, v in s.items() if k != "confusions"]
    lines += ["", "Confusions (label -> prediction):"] + [
        f"- {k}: {v}" for k, v in s["confusions"].most_common()
    ]
    (out / f"rollout-{stamp}.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
