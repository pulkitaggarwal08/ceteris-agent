# ruff: noqa: E501  (user-facing sentences)
"""Guardrail metrics (launch roadmap P4.3, ADR-038): up to three more outcomes, same table, no verdict.

After an answer, a person can ask how the same change moved other metrics (refunds, support emails). Each one is
analysed with the answer's own table request, only the outcome swapped (and, for a dated launch, its
before-launch windows, kept at the same dates). Same people, same comparison, same checks. Code only, no model
call. Nothing here changes the main verdict, and a guardrail whose checks failed shows no number, the same rule
as a refusal.
"""

from __future__ import annotations

import copy

from ceteris.agent.table import TREATED, Measure, compile_table, schema_of
from ceteris.connectors.sql import SqlError
from ceteris.trace import Trace

MAX_GUARDRAILS = 3
WORDS = {1: "One more metric was", 2: "Two more metrics were", 3: "Three more metrics were"}


def note(n: int) -> str:
    return f"{WORDS.get(n, f'{n} more metrics were')} checked; with several metrics, one can look significant by chance. No verdict is drawn from them."


def _swap(meas: Measure | None, name: str, upd: dict) -> Measure | None:
    """The same window (and so the same dates), another metric."""
    return None if meas is None else meas.model_copy(update={"name": name, **upd})


def check_guardrails(ws, metrics: list[dict]) -> dict:
    """`metrics`: [{table, kind, date_column, value_column?, label?}], at most three. Returns {note, results}."""
    from ceteris.agent.spec import validate_spec  # noqa: PLC0415
    from ceteris.agent.tools import _NoModel, run_spec  # noqa: PLC0415 - tools imports stages imports this

    req = ws.table_requests.get(ws.spec_table) if ws.spec is not None else None
    if req is None:
        raise ValueError(
            "Other metrics can only be checked on an answer built from an analysis table."
        )
    if not metrics or len(metrics) > MAX_GUARDRAILS:
        raise ValueError(f"Choose one to {MAX_GUARDRAILS} metrics.")
    spec = ws.spec
    with ws.company.db._connect() as con:
        schema = schema_of(con)
    results = []
    for i, m in enumerate(metrics):
        label = str(m.get("label") or f"{m.get('kind')} of {m.get('table')}")[:120]
        name = f"guardrail_{i + 1}"
        table = str(m.get("table", ""))
        unit_col = (
            req.outcome.unit_column
            if req.outcome.unit_column in schema.columns.get(table, {})
            else req.unit_column
        )

        upd = {"table": table, "kind": m.get("kind", "count"), "unit_column": unit_col, "where": (),
               "date_column": str(m.get("date_column", "")), "value_column": str(m.get("value_column", "") or "")}  # fmt: skip
        new = req.model_copy(update={"outcome": _swap(req.outcome, name, upd), "baseline": _swap(req.baseline, f"{name}_before", upd),
                                     "pre_baseline": _swap(req.pre_baseline, f"{name}_earlier", upd)})  # fmt: skip
        try:
            new = type(req).model_validate(new.model_dump())  # re-check the swapped fields' types
        except ValueError:
            results.append(
                {
                    "label": label,
                    "status": "error",
                    "text": "That metric doesn't fit the analysis table.",
                }
            )
            continue
        compiled = compile_table(new, schema)
        if not compiled.ok:
            results.append({"label": label, "status": "error",
                            "text": "; ".join(p.message for p in compiled.problems if p.fatal) + "."})  # fmt: skip
            continue
        try:
            df = ws.company.db.run(compiled.sql, params=compiled.params).df
        except SqlError as e:
            results.append({"label": label, "status": "error", "text": str(e)})
            continue
        if df[name].nunique() < 2:
            results.append(
                {
                    "label": label,
                    "status": "error",
                    "text": "It is the same for everyone in the window, so nothing can be measured.",
                }
            )
            continue
        gspec = spec.model_copy(update={
            "outcome": name, "baseline": f"{name}_before" if spec.baseline else "",
            "pre_baseline": f"{name}_earlier" if spec.pre_baseline else "", "table_request": new.model_dump(mode="json"),
        })  # fmt: skip
        problems = [p for p in validate_spec(gspec, df) if p.fatal]
        if problems:
            results.append(
                {"label": label, "status": "error", "text": "; ".join(p.message for p in problems)}
            )
            continue
        sub = copy.copy(ws)
        sub.tables = {**ws.tables, name: df}
        sub.spec_table, sub.trace = name, Trace()
        res = run_spec(sub, gspec, _NoModel(), llm_report=False)
        v, ro = res.verdict, res.readout or {}
        if v is None:
            results.append(
                {"label": label, "status": "error", "text": res.error or "The analysis didn't run."}
            )
        elif v.label == "refused":  # never show a vetoed number (audit 15b)
            results.append(
                {
                    "label": label,
                    "status": "no reading",
                    "text": f"No reliable reading: {v.refusal.reason}.",
                }
            )
        else:
            e = v.estimate
            results.append({"label": label, "status": "reading", "effect": ro.get("effect"), "range": ro.get("range", ""),
                            "estimate": {"value": e.value, "low": e.ci_low, "high": e.ci_high},
                            "n": int(len(df)), "treated": int((df[TREATED] == 1).sum())})  # fmt: skip
    return {"note": note(len(metrics)), "results": results}
