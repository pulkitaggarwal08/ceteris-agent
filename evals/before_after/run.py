# ruff: noqa: E501, SIM905
"""python -m evals.before_after.run dev|held   (ADR-058; run 'held' once, after the method is frozen)"""

import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

from ceteris.methods.before_after import before_after
from evals.before_after.series import FAMILIES, real, simulated

DRAWS = 1500
EFFECTS = (0.0, 0.10, 0.20, -0.15)
OUT = Path(__file__).resolve().parents[1] / "results"


def _one(x, launch, effect):
    y = x.copy()
    y[launch:] *= 1 + effect
    return before_after(y, launch, 7)


def sim(args):
    part, fam = args
    rng = np.random.default_rng([{"dev": 1, "held": 2}[part], FAMILIES.index(fam)])
    moved, cover, found = 0, 0, 0
    for k in range(DRAWS):
        pre, post = int(rng.integers(12, 53)) * 7 + int(rng.integers(7)), int(rng.integers(14, 60))
        x = simulated(fam, rng, pre + post)
        moved += _one(x, pre, 0.0).beyond_usual
        eff = EFFECTS[1:][k % 3]
        r = _one(x, pre, eff)
        cover += r.low <= eff <= r.high
        r = _one(x, pre, 0.20)
        found += r.beyond_usual and r.change > 0
    return fam, {"false_moves": moved / DRAWS, "covers": cover / DRAWS, "finds_20": found / DRAWS}


def main(part: str) -> None:
    with ProcessPoolExecutor(5) as ex:
        out = {"simulated": dict(ex.map(sim, [(part, f) for f in FAMILIES]))}
    rng = np.random.default_rng([3, {"dev": 1, "held": 2}[part]])
    rows = []
    for name, x in real(part):
        for _ in range(6):  # six fake launch dates each, with 12 to 60 weeks of history
            launch = int(rng.integers(12 * 7, len(x) - 28))
            start = max(0, launch - int(rng.integers(12, 61)) * 7)
            r0, eff = _one(x[start:], launch - start, 0.0), EFFECTS[1:][int(rng.integers(3))]
            r = _one(x[start:], launch - start, eff)
            rows.append((name.split()[0], r0.beyond_usual, r.low <= eff <= r.high, r0.smallest))
    for src in ("npm", "wiki", "all"):
        s = [r for r in rows if src in ("all", r[0])]
        out[src] = {"cases": len(s), "false_moves": float(np.mean([r[1] for r in s])),
                    "covers": float(np.mean([r[2] for r in s])), "median_smallest": float(np.median([r[3] for r in s]))}  # fmt: skip
    f = OUT / f"before-after-{part}-2026-12-24.json"
    if part == "held" and f.exists():
        sys.exit(f"{f.name} exists: the held-out run happens once")
    f.write_text(json.dumps(out, indent=1))
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main(sys.argv[1])
