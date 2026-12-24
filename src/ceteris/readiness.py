"""Data-readiness report (ADR-019): is this data enough to answer the question, before any estimate?

Runs after the person has confirmed the question, the rollout and the columns, and before the method
runs. Facts only, computed in code from the table (never sent to an LLM):

- group sizes and the smallest effect this many people could reliably show (80% power, 5% level);
- whether every named driver is a column;
- for a dated launch, whether a before-launch measurement of the outcome exists;
- missing values in the columns the analysis will use;
- overlap risk: how many people look almost certain to get (or not get) the change from the ticked
  traits alone, from a quick in-sample logistic fit. The real check runs later and can veto;
- when a use-case template was chosen (ADR-020), its minimum columns and the columns it says must
  not be adjusted for.

Statuses: "ok", "warn" (the run continues, read the note), "problem" (expect a refusal or a weak
answer), "n/a". Nothing here changes the method or the verdict; it explains them in advance.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

import numpy as np
import pandas as pd

from ceteris.checks._thresholds import OVERLAP_HIGH, OVERLAP_LOW, OVERLAP_MAX_SHARE
from ceteris.methods._common import Z_95, flexible_design

if TYPE_CHECKING:
    from ceteris.templates import Template

Z_80 = 0.8416212335729143  # one-sided 80% power quantile
POWER_MULT = Z_95 + Z_80  # about 2.80
SMALL_GROUP = 100  # below this per group, intervals are wide and the checks have little power
OVERLAP_SAMPLE = 100_000  # rows used for the quick overlap fit, to keep it fast on big tables


@dataclass
class Item:
    name: str
    status: str  # ok | warn | problem | n/a
    text: str

    def as_dict(self) -> dict:
        return {"name": self.name, "status": self.status, "text": self.text}


@dataclass
class Readiness:
    items: list[Item] = field(default_factory=list)
    n_treated: int | None = None
    n_control: int | None = None
    mde: float | None = None  # in outcome units
    sd: float | None = None  # outcome standard deviation (pooled over both groups)
    mean: float | None = None  # outcome average (turns a claimed % change into units, handoff T8)
    binary_outcome: bool = False

    def add(self, name: str, status: str, text: str) -> None:
        self.items.append(Item(name, status, text))

    @property
    def problems(self) -> list[Item]:
        return [i for i in self.items if i.status == "problem"]

    def lines(self) -> list[str]:
        mark = {"ok": "OK", "warn": "Check", "problem": "Problem", "n/a": "Not needed"}
        return [f"- **{mark[i.status]}: {i.name}.** {i.text}" for i in self.items]

    def as_dict(self) -> dict:
        return {
            "items": [i.as_dict() for i in self.items],
            "n_treated": self.n_treated,
            "n_control": self.n_control,
            "mde": self.mde,
            "sd": self.sd,
            "binary_outcome": self.binary_outcome,
        }


def fmt_effect(x: float, binary: bool) -> str:
    return f"{x * 100:.1f} percentage points" if binary else f"{x:,.4g}"


def minimum_detectable_effect(sd: float, n_treated: int, n_control: int) -> float:
    """Smallest true difference a two-sided 5%-level test detects 80% of the time (normal)."""
    return float(POWER_MULT * sd * np.sqrt(1 / n_treated + 1 / n_control))


def n_per_group_for(mde: float, sd: float) -> int:
    """People per group (equal split) a randomised test needs to detect `mde` at 80% power."""
    return int(np.ceil(2 * (POWER_MULT * sd / mde) ** 2))


def _sizes(r: Readiness, prepared: pd.DataFrame | None, treatment: str, outcome: str, err: str):
    if prepared is None:
        r.add("Group sizes", "problem", f"Couldn't count the groups: {err}")
        return
    t = prepared[treatment]
    n1, n0 = int((t == 1).sum()), int((t == 0).sum())
    r.n_treated, r.n_control = n1, n0
    y = prepared[outcome].astype(float)
    r.binary_outcome = set(pd.unique(y)) <= {0.0, 1.0}
    sd = float(y.std(ddof=1)) if len(y) > 1 else 0.0
    if min(n1, n0) == 0 or sd == 0:
        r.add(
            "Group sizes",
            "problem",
            f"{n1:,} got the change and {n0:,} didn't; the outcome "
            f"{'never varies' if sd == 0 else 'has one empty group'}, so nothing can be "
            "estimated.",
        )
        return
    r.sd = sd
    r.mean = float(y.mean())
    r.mde = minimum_detectable_effect(sd, n1, n0)
    text = (
        f"{n1:,} got the change and {n0:,} didn't. With groups this size, even a fair random "
        f"split would only reliably detect (80% of the time) an effect of about "
        f"{fmt_effect(r.mde, r.binary_outcome)} or more on '{outcome}'"
    )
    if r.binary_outcome:
        text += f" (the overall rate is {y.mean() * 100:.1f}%)"
    text += ". Adjusted comparisons of non-random rollouts usually need more."
    status = "warn" if min(n1, n0) < SMALL_GROUP else "ok"
    if status == "warn":
        text += f" Fewer than {SMALL_GROUP} in a group: ranges will be wide and checks weak."
    r.add("Group sizes and smallest detectable effect", status, text)


def _drivers(r: Readiness, columns: Sequence[str], drivers: Sequence[str], kind: str):
    if kind not in ("opt_in", "targeted"):
        r.add("What decided who got it", "n/a", "Not needed for this kind of rollout.")
        return
    if not drivers:
        r.add(
            "What decided who got it",
            "warn",
            "Nobody named what decided who got the change. If something did (activity, plan, "
            "region), Ceteris can't see it, and no check can detect a factor nobody named.",
        )
        return
    lower = {c.lower() for c in columns}
    missing = [d for d in drivers if d.lower() not in lower]
    if missing:
        r.add(
            "What decided who got it",
            "problem",
            f"Named as deciding who got it, but not a column: {', '.join(map(repr, missing))}. "
            "Without it the answer will be a refusal.",
        )
    else:
        listed = ", ".join(drivers)
        r.add("What decided who got it", "ok", f"Every named driver is a column: {listed}.")


def _baseline(r: Readiness, columns: Sequence[str], kind: str, baseline: str, pre: str):
    if kind != "staggered":
        r.add("Before-launch measurement", "n/a", "Only needed for a launch on a date.")
        return
    if not baseline or baseline not in columns:
        r.add(
            "Before-launch measurement",
            "problem",
            "A launch on a date needs the same outcome measured before the launch (a baseline "
            "column). None was given, so the answer will be a refusal.",
        )
    elif not pre or pre not in columns:
        r.add(
            "Before-launch measurement",
            "warn",
            f"'{baseline}' measures the outcome before the launch. There's no earlier measurement, "
            "so whether the groups were already drifting apart can't be checked.",
        )
    else:
        r.add(
            "Before-launch measurement",
            "ok",
            f"'{baseline}' and the earlier '{pre}' measure the outcome before the launch.",
        )


def _missing(r: Readiness, df: pd.DataFrame, used: Sequence[str]):
    present = [c for c in dict.fromkeys(used) if c in df.columns]
    share = df[present].isna().mean() if present else pd.Series(dtype=float)
    bad = share[share > 0].sort_values(ascending=False)
    if bad.empty:
        r.add("Missing values", "ok", "No empty cells in the columns the analysis uses.")
        return
    rows = float(df[present].isna().any(axis=1).mean())
    top = ", ".join(f"'{c}' {s:.1%}" for c, s in bad.head(5).items())
    r.add(
        "Missing values",
        "warn" if rows < 0.2 else "problem",
        f"{rows:.1%} of rows have an empty cell in a used column ({top}). Ceteris refuses unless "
        "you choose to drop those rows, and dropping them can bias the answer if emptiness is "
        "related to the change.",
    )


def _overlap(
    r: Readiness,
    prepared: pd.DataFrame | None,
    treatment: str,
    covs: Sequence[str],
    kind: str,
    estimand: str,
):
    if kind not in ("opt_in", "targeted") or not covs or prepared is None:
        r.add("Overlap risk", "n/a", "Only assessed for targeted or opt-in rollouts with traits.")
        return
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler

    from ceteris.checks.overlap import overlap_check

    d = prepared
    if len(d) > OVERLAP_SAMPLE:
        d = d.sample(OVERLAP_SAMPLE, random_state=0)
    t = d[treatment].to_numpy(dtype=float)
    try:
        x = np.hstack([p.to_numpy(dtype=float) for p in flexible_design(d, list(covs))])
        e = make_pipeline(StandardScaler(), LogisticRegression(max_iter=1000)).fit(x, t)
        p = e.predict_proba(x)[:, 1]
    except Exception as ex:  # noqa: BLE001 - a pre-check must never stop the run
        r.add("Overlap risk", "warn", f"Couldn't assess ({type(ex).__name__}).")
        return
    # Same rule as the real check, for the same estimand: for ATT only treated people with no
    # comparable control count, so a big pool of unlike controls is not a problem.
    share = float(overlap_check(p, t, estimand).metric)  # type: ignore[arg-type]
    status = "problem" if share > OVERLAP_MAX_SHARE else "warn" if share > 0.02 else "ok"
    who = (
        "of the people who got the change look almost certain to get it (chance above "
        f"{OVERLAP_HIGH:.0%})"
        if estimand == "ATT"
        else "of people look almost certain to get, or not get, the change (chance below "
        f"{OVERLAP_LOW:.0%} or above {OVERLAP_HIGH:.0%})"
    )
    r.add(
        "Overlap risk",
        status,
        f"From the ticked traits alone, {share:.1%} {who}. "
        + (
            "Those people have nobody comparable in the other group; expect the overlap check "
            "to refuse."
            if status == "problem"
            else "The full overlap check runs with the analysis."
        ),
    )


def build_readiness(
    df: pd.DataFrame,
    treatment: str,
    outcome: str,
    assignment_type: str,
    drivers: Sequence[str],
    covariates: Sequence[str],
    prepared: pd.DataFrame | None = None,
    prepare_error: str = "",
    baseline: str = "",
    pre_baseline: str = "",
    template: Template | None = None,
    estimand: str = "ATE",
) -> Readiness:
    """`df` is the table as given; `prepared` is it after the data step (treatment coded 0/1,
    complete rows), or None if the data step refused (then `prepare_error` says why)."""
    r = Readiness()
    cols = [str(c) for c in df.columns]
    _sizes(r, prepared, treatment, outcome, prepare_error)
    _drivers(r, cols, drivers, assignment_type)
    _baseline(r, cols, assignment_type, baseline, pre_baseline)
    used = [treatment, outcome, *covariates, *[d for d in drivers if d in cols]]
    used += [b for b in (baseline, pre_baseline) if b]
    _missing(r, df, used)
    _overlap(r, prepared, treatment, covariates, assignment_type, estimand)
    if template is not None:
        template.check(r, cols, covariates)
    return r
