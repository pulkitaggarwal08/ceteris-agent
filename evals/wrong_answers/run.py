# ruff: noqa: E501
"""Does the page ever give a confident answer that is false? (ADR-062)

    OMP_NUM_THREADS=1 uv run python -m evals.wrong_answers.run --runs 300 --seed 62

SIMULATION. Every file is made up with a known true effect and goes through `ceteris.web.check.answer`, the function
the site calls. Pass marks were written in ADR-062 before this ran. Writes evals/results/wrong-answers-<date>.{json,md}.
"""

import argparse
import datetime as dt
import json
import re
import warnings
from collections import Counter
from multiprocessing import Pool
from pathlib import Path

import numpy as np
import pandas as pd

from ceteris.web import check

RESULTS = Path(__file__).resolve().parents[1] / "results"


def sig(z):
    return 1 / (1 + np.exp(-z))


def pick(rng, n, share):
    t = np.zeros(n, int)
    t[rng.choice(n, max(5, int(round(n * share))), replace=False)] = 1
    return t


# ---------- a random split ----------


def random_split(kind, n, share, lift=0.0):
    def make(rng):
        t = pick(rng, n, share)
        if kind == "yes_no_1pct" or kind == "yes_no_10pct":
            p = 0.01 if kind == "yes_no_1pct" else 0.1
            y, true = (rng.random(n) < p * (1 + lift * t)).astype(int), 100 * p * lift
        elif kind == "spend":  # most buy nothing, a few buy a lot
            y = np.where(rng.random(n) < 0.08, rng.lognormal(3, 1, n), 0) * (1 + lift * t)
            true = 0.08 * np.exp(3.5) * lift
        elif kind == "orders":  # counts with a long tail
            y, true = rng.negative_binomial(0.4, 0.4 / (0.4 + 1.5 * (1 + lift * t))), 1.5 * lift
        elif kind == "huge_tail":
            y, true = rng.pareto(2.6, n) * 10 * (1 + lift * t), 10 / 1.6 * lift
        else:
            y, true = rng.normal(50, 10, n) + 50 * lift * t, 50 * lift
        return pd.DataFrame({"got": t, "y": np.round(y, 4)}), {"how": "randomized"}, true

    return make


# ---------- somebody decided ----------


def decided(kind, n, effect=0.0, out="amount"):
    def make(rng):
        age, visits = rng.normal(40, 10, n), rng.gamma(2, 3, n)
        plan = rng.choice(["free", "basic", "pro"], n, p=[0.6, 0.3, 0.1])
        u, extra, by = (age - 40) / 10, {}, ["visits", "plan"]
        lin = -1 + 0.2 * (visits - 6) + (plan == "pro")
        base = 0.3 * visits + 2 * (plan == "pro")
        if kind == "both_ends":
            lin, base, by = -0.9 + 0.45 * u**2, 0.7 * u**2, ["age"]
        elif kind == "middle":
            lin, base, by = 0.4 - 0.6 * u**2, -0.8 * u**2, ["age"]
        elif kind == "wave":
            lin, base, by = -0.4 + np.sin(2 * u), 1.2 * np.sin(2 * u), ["age"]
        elif kind == "region_number":
            r = rng.integers(1, 7, n)
            m = np.array([0, 1.5, -1, 2, -0.5, 0.5, -1.5])[r]
            lin, base, by, extra = 0.6 * m - 0.6, m, ["region"], {"region": r}
        elif kind == "past_spend":
            past = rng.lognormal(3, 1.2, n)
            lin, base, by, extra = (
                -0.5 + 0.7 * (np.log(past) - 3),
                np.log(past),
                ["past_spend"],
                {"past_spend": past.round(2)},
            )
        elif kind == "product":  # who got it depends on two things together
            v = (visits - 6) / 4
            lin, base, by = -0.6 + 0.9 * u * v, 1.2 * u * v, ["age", "visits"]
        elif kind == "few_got_it":
            lin = lin - 2.4
        elif kind == "most_got_it":
            lin = 2.7 + 0.05 * (visits - 6)
        t = (rng.random(n) < sig(lin)).astype(int)
        if out == "yes_no":
            z = -1.6 + 0.6 * (base - base.mean())
            p0, p1 = sig(z), sig(z + effect)
            y, true = (
                (rng.random(n) < np.where(t, p1, p0)).astype(int),
                100 * (p1 - p0)[t == 1].mean(),
            )
        elif out == "spend":
            p, m = sig(-2 + 0.4 * (base - base.mean())), np.exp(2.5 + 0.2 * (base - base.mean()))
            y = np.where(rng.random(n) < p, m * rng.lognormal(0, 1, n), 0) * (1 + effect * t)
            true = (p * m * np.exp(0.5) * effect)[t == 1].mean()
        else:
            y, true = 5 + base + effect * t + rng.normal(0, 1.5, n), effect
        df = pd.DataFrame(
            {
                "got": t,
                "age": age.round(1),
                "visits": visits.round(2),
                "plan": plan,
                "y": np.round(y, 4),
            }
            | extra
        )
        traits = [c for c in ("age", "plan") if c not in by]
        return (
            df,
            {"how": "targeted", "decided_by": by, "traits": traits, "known_before": True},
            true,
        )

    return make


# ---------- some groups, on a date ----------


def dated(groups, got, each, drift, effect=0.0):
    def make(rng):
        g = np.repeat(np.arange(groups), each)
        t = (g < got).astype(int)
        plan = rng.choice(["free", "pro"], len(g))
        level = rng.normal(20, 3, groups)[g] + rng.normal(0, 4, len(g)) + 3 * (plan == "pro")
        s1, s2 = rng.normal(0, drift, groups)[g], rng.normal(0, drift, groups)[g]
        noise = lambda: rng.normal(0, 2, len(g))  # noqa: E731
        df = pd.DataFrame({"got": t, "city": [f"c{i:02d}" for i in g], "plan": plan, "earlier": level + noise(),
                           "before": level + s1 + noise(), "y": level + s1 + s2 + effect * t + noise()}).round(3)  # fmt: skip
        return (
            df,
            {
                "how": "staggered",
                "before": "before",
                "before_that": "earlier",
                "group": "city",
                "traits": ["plan"],
                "known_before": True,
            },
            effect,
        )

    return make


# ---------- everybody ----------


def everybody(kind, weeks, effect=0.0, compare=False, shared=0.0):
    def make(rng):
        n, launch = weeks * 7 + 28, weeks * 7
        z = np.arange(n)
        log = np.array([0, 0.05, 0.05, 0, 0.1, -0.2, -0.25])[z % 7] + rng.normal(0, 0.08, n)
        if kind == "growing":
            log = log + 0.002 * z
        elif kind == "wandering":
            step = rng.normal(0, 0.06, n)
            w = np.zeros(n)
            for i in range(1, n):
                w[i] = 0.8 * w[i - 1] + step[i]
            log = log + w
        elif kind == "spike_before":
            log[launch - 7 : launch] += 0.8
        after = z >= launch
        df = pd.DataFrame({"day": pd.date_range("2025-01-06", periods=n).strftime("%Y-%m-%d"),
                           "orders": (200 * np.exp(log) * (1 + effect * after) * (1 + shared * after)).round(2)})  # fmt: skip
        a = {
            "how": "everybody",
            "when": "day",
            "number": "orders",
            "launched": df.day[launch],
            "finished": True,
        }
        if compare:
            df["other"] = (150 * np.exp(rng.normal(0, 0.08, n)) * (1 + shared * after)).round(2)
            a["compare"] = "other"
        return df, a, 100 * effect

    return make


CELLS = {
    # name: (generator, group in the report)
    **{f"random, {k}, {n:,} people, {s:.0%} got it": (random_split(k, n, s), "random")
       for k in ("yes_no_1pct", "yes_no_10pct", "spend", "orders", "huge_tail") for n, s in ((1000, 0.05), (10_000, 0.03))},
    "random, plain amounts, 20 people, 50% got it": (random_split("plain", 20, 0.5), "random"),
    "random, spend, 2,000 people, 50% got it": (random_split("spend", 2000, 0.5), "random"),
    "random, spend, 5,000 people, 10% got it, real effect +60%": (random_split("spend", 5000, 0.1, 0.6), "random"),
    "random, yes_no_10pct, 5,000 people, 10% got it, real effect +50%": (random_split("yes_no_10pct", 5000, 0.1, 0.5), "random"),
    "random, plain amounts, 500 people, 20% got it, real effect +5%": (random_split("plain", 500, 0.2, 0.05), "random"),
    **{f"decided, {k}, 2,000 people": (decided(k, 2000), "decided")
       for k in ("ordinary", "both_ends", "middle", "wave", "region_number", "past_spend", "product", "few_got_it", "most_got_it")},
    "decided, ordinary, 300 people": (decided("ordinary", 300), "decided"),
    "decided, ordinary, yes/no, 2,000 people": (decided("ordinary", 2000, out="yes_no"), "decided"),
    "decided, ordinary, spend, 3,000 people": (decided("ordinary", 3000, out="spend"), "decided"),
    "decided, few_got_it, spend, 3,000 people": (decided("few_got_it", 3000, out="spend"), "decided"),
    **{f"decided, {k}, 2,000 people, real effect": (decided(k, 2000, 0.6), "decided")
       for k in ("ordinary", "both_ends", "region_number", "past_spend", "most_got_it")},
    "decided, ordinary, yes/no, 2,000 people, real effect": (decided("ordinary", 2000, 0.6, "yes_no"), "decided"),
    **{f"dated, {g} groups, {k} got it, drift {d}": (dated(g, k, 80, d), "dated") for g, k, d in ((7, 2, 0.4), (12, 3, 0.4), (30, 6, 0.4), (30, 6, 0.0), (12, 3, 1.0))},
    "dated, 12 groups, 3 got it, drift 0.4, real effect": (dated(12, 3, 80, 0.4, 2.0), "dated"),
    "dated, 30 groups, 6 got it, drift 0.4, real effect": (dated(30, 6, 80, 0.4, 1.2), "dated"),
    **{f"everybody, {k}, {w} weeks": (everybody(k, w), "everybody") for k in ("steady", "growing", "wandering", "spike_before") for w in (16, 40)},
    "everybody, steady, 40 weeks, real effect +20%": (everybody("steady", 40, 0.2), "everybody"),
    "everybody, steady, 40 weeks, a sale lifts both 40%, comparison given": (everybody("steady", 40, 0, True, 0.4), "everybody"),
    # A known limit, stated on the site: nothing in the file can tell this sale from the launch. No pass mark applies.
    "known limit: everybody, steady, 40 weeks, a sale lifts it 40%, no comparison": (everybody("steady", 40, 0, False, 0.4), "limit"),
}  # fmt: skip


def _numbers(o: dict) -> tuple[float, float, float]:
    if o.get("mode") == "everybody":
        return o["value"], o["low"], o["high"]
    f = lambda s: float(s.replace(",", "").replace("+", ""))  # noqa: E731
    m = re.match(r"Most likely between (\S+) and (\S+?)(?: points)?\.$", o["range"])
    return f(o["effect"].removesuffix(" points")), f(m[1]), f(m[2])


def one(job):
    warnings.filterwarnings("ignore")
    i, name, run, seed = job
    df, a, true = CELLS[name][0](np.random.default_rng([seed, i, run]))
    a = {"change": "got", "result": "y"} | a if a["how"] != "everybody" else a
    try:
        o = check.answer(json.dumps(a).encode(), df.to_csv(index=False).encode())
    except check.CheckError as e:
        return name, "refused", str(e)[:100], None
    if o["kind"] == "refused" or o["headline"].startswith("No clear answer"):
        return name, "refused", o.get("why", o["headline"])[:100], None
    v, lo, hi = _numbers(o)
    return name, o["kind"], "", (true, v, lo - 1e-9 <= true <= hi + 1e-9)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", type=int, default=300)
    ap.add_argument("--seed", type=int, default=62)
    ap.add_argument("--jobs", type=int, default=7)
    ap.add_argument("--only", default="")
    ap.add_argument("--save", action="store_true")
    a = ap.parse_args()
    names = [n for n in CELLS if a.only in n]
    jobs = [(i, n, r, a.seed) for i, n in enumerate(CELLS) if n in names for r in range(a.runs)]
    with Pool(a.jobs) as pool:
        got = pool.map(one, jobs, chunksize=5)
    rows = []
    for n in names:
        mine = [g for g in got if g[0] == n]
        ans = [g for g in mine if g[1] != "refused"]
        clear = [g for g in ans if g[1] == "answer"]
        true = next((g[3][0] for g in ans), 0.0)
        real = "real effect" in n
        rows.append({
            "case": n, "path": CELLS[n][1], "runs": len(mine), "real_effect": real,
            "refused": 1 - len(ans) / len(mine),
            "clear": len(clear) / len(mine),
            "clear_of_answered": len(clear) / len(ans) if ans else None,
            "wrong_sign": sum(g[3][1] * true < 0 for g in clear) / len(mine) if real else None,
            "holds_truth": sum(g[3][2] for g in ans) / len(ans) if ans else None,
            "why_refused": Counter(g[2] for g in mine if g[1] == "refused").most_common(2),
        })  # fmt: skip
    pc = lambda x: "" if x is None else f"{x:.0%}" if x in (0, 1) else f"{x:.1%}"  # noqa: E731
    lines = [f"# Confident answers that are false: {dt.date.today()} (SIMULATION, ADR-062)", "",
             f"{a.runs} made-up files a row, seed {a.seed}, through the function the site calls.", "",
             "| Case | Refused | Clear answer | Clear, of answered | Wrong sign | Range holds the truth |", "|---|---|---|---|---|---|",
             *[f"| {r['case']} | {pc(r['refused'])} | {pc(r['clear'])} | {pc(r['clear_of_answered'])} | {pc(r['wrong_sign'])} | {pc(r['holds_truth'])} |" for r in rows]]  # fmt: skip
    print("\n".join(lines))
    for r in rows:
        if r["refused"] > 0.1:
            print(" refused:", r["case"], r["why_refused"])
    if a.save:
        stem = RESULTS / f"wrong-answers-{dt.date.today()}"
        stem.with_suffix(".json").write_text(json.dumps(rows, indent=1) + "\n")
        stem.with_suffix(".md").write_text("\n".join(lines) + "\n")


if __name__ == "__main__":
    main()
