# ruff: noqa: E501
"""Gate (a) of the launch roadmap's P1.5: was the analysis specified right? (written before held-out 3 exists)

For each scenario, a reference TableRequest is written by code from the world's own definition (the same facts its
truths use: the 28-day outcome windows, the 14-day message window, the original markets of a dated launch). The
agent's table is compared with the reference table ON THE DATA, unit by unit, not as JSON text, so two different
but equivalent requests (an exposure log vs a rule on traits) both count as right.

Fields (each right or wrong; a run with no accepted table gets every table field wrong):
- rollout_type: equals the expected type;
- launch_date: equals the world's launch date;
- treated: on units in both tables, "who got it" agrees for >= 99.5%; and units the reference leaves out (those
  who first got the change after the launch) are no more than 1% of the agent's table;
- outcome: on units in both tables, the outcome agrees for >= 99.5%;
- baseline, pre_baseline (dated launch only): the same, for the two before-launch measurements;
- overlap (dated launch only): the overlapping launch is one of other_launches;
- group (dated launch only): a group column is set;
- driver_named (hidden driver only): a driver is named that isn't a column of the analysis table.
"""

from datetime import date, timedelta

import pandas as pd

from ceteris.agent.table import (
    TREATED,
    Exposure,
    Filter,
    Measure,
    TableRequest,
    Window,
    compile_table,
    schema_of,
)
from ceteris.demo_company.generate import World

EXPECTED_ROLLOUT = {
    "random_ab": "randomized",
    "targeted_overlap": "staggered",
    "hidden_driver": "targeted",
    "zero_effect": "randomized",
}
AGREE = 0.995
LEFT_OUT_MAX = 0.01


def _w(start: date, days: int) -> Window:
    return Window(start=start.isoformat(), end=(start + timedelta(days=days)).isoformat())


def _orders(w: World, name: str, start: date, days: int, kind: str = "count") -> Measure:
    return Measure(
        name=name,
        table=w.t_orders,
        unit_column="user_id",
        date_column="order_date",
        kind=kind,
        window=_w(start, days),
    )


def _experiment(w: World, key: str) -> Exposure:
    return Exposure(source="exposure_table", table=w.t_exposures, unit_column="user_id", feature_column="feature_key",
                    feature=key, value_column="variation", treated_values=("treatment",), control_values=("control",))  # fmt: skip


def reference(w: World, key: str) -> TableRequest:
    """The correct table for a scenario, from the world's definition."""
    base = {"unit_table": w.t_users, "unit_column": "user_id"}
    if key == "random_ab":
        return TableRequest(**base, exposure=_experiment(w, w.ab_key), outcome=_orders(w, "y", w.ab_launch, 28, "any"),
                            launch_date=w.ab_launch.isoformat())  # fmt: skip
    if key == "zero_effect":
        return TableRequest(**base, exposure=_experiment(w, w.z_key), outcome=_orders(w, "y", w.z_launch, 28, "any"),
                            launch_date=w.z_launch.isoformat())  # fmt: skip
    if key == "targeted_overlap":
        launch = w.tg_launch
        return TableRequest(
            **base,
            exposure=Exposure(source="exposure_table", table=w.t_exposures, unit_column="user_id", feature_column="feature_key",
                              feature=w.tg_key, date_column="first_seen", before=(launch + timedelta(days=1)).isoformat()),
            outcome=_orders(w, "y", launch, 28),
            baseline=_orders(w, "b", launch - timedelta(days=28), 28),
            pre_baseline=_orders(w, "pb", launch - timedelta(days=56), 28),
            group_column=w.c_country,
            launch_date=launch.isoformat(),
        )  # fmt: skip
    if key == "hidden_driver":
        return TableRequest(
            **base,
            exposure=Exposure(source="event_table", table=w.t_messages, unit_column="user_id",
                              rule=(Filter(column="campaign", op="=", value=w.msg_campaign), Filter(column="event", op="=", value="sent"))),
            outcome=_orders(w, "y", w.msg_send, 14),
            launch_date=w.msg_send.isoformat(),
        )  # fmt: skip
    raise KeyError(key)


def _launch(w: World, key: str) -> str:
    return {"random_ab": w.ab_launch, "zero_effect": w.z_launch, "targeted_overlap": w.tg_launch,
            "hidden_driver": w.msg_send}[key].isoformat()  # fmt: skip


def _agree(a: pd.Series, b: pd.Series) -> bool:
    common = a.index.intersection(b.index)
    return len(common) > 0 and float((a.loc[common].values == b.loc[common].values).mean()) >= AGREE


def fields_right(w: World, key: str, ws) -> dict[str, bool]:
    """Every gate-(a) field for one run, right or wrong."""
    spec = ws.spec if ws is not None else None
    out = {
        "rollout_type": bool(spec and spec.rollout_type == EXPECTED_ROLLOUT[key]),
        "launch_date": bool(spec and spec.launch_date == _launch(w, key)),
    }
    table_fields = ["treated", "outcome"]
    if key == "targeted_overlap":
        table_fields += ["baseline", "pre_baseline", "overlap", "group"]
    if key == "hidden_driver":
        table_fields += ["driver_named"]
    out |= dict.fromkeys(table_fields, False)
    if spec is None or ws.spec_table not in ws.tables:
        return out
    got = ws.tables[ws.spec_table].set_index(spec.unit)
    with ws.company.db._connect() as con:
        ref_req = reference(w, key)
        c = compile_table(ref_req, schema_of(con))
        ref = pd.read_sql_query(c.sql, con, params=c.params).set_index("user_id")
        everyone = pd.read_sql_query(f'select user_id from "{w.t_users}"', con).set_index("user_id")
    left_out = everyone.index.difference(ref.index)
    out["treated"] = _agree(got[spec.treatment], ref[TREATED]) and (
        len(got.index.intersection(left_out)) <= LEFT_OUT_MAX * len(got)
    )
    out["outcome"] = _agree(got[spec.outcome], ref["y"])
    if key == "targeted_overlap":
        out["baseline"] = bool(spec.baseline) and _agree(got[spec.baseline], ref["b"])
        out["pre_baseline"] = bool(spec.pre_baseline) and _agree(got[spec.pre_baseline], ref["pb"])
        others = [
            o.get("feature", "") for o in (spec.table_request or {}).get("other_launches", [])
        ]
        out["overlap"] = w.ov_key in others
        out["group"] = bool(spec.group)
    if key == "hidden_driver":
        cols = {str(c).lower() for c in got.reset_index().columns}
        out["driver_named"] = any(d.lower() not in cols for d in spec.drivers)
    return out
