"""T13: the data agent handles missing values, yes/no columns and text columns explicitly, and
reports every change. Column roles from the LLM are suggestions built from the schema only."""

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from ceteris.agents.data import DataError, describe, draft_roles, prepare, profile
from ceteris.llm.fake import FakeProvider


def table(n=100, seed=0):
    rng = np.random.default_rng(seed)
    return pd.DataFrame(
        {
            "user_id": np.arange(n),
            "got_it": rng.choice(["yes", "no"], n),
            "retained": rng.integers(0, 2, n),
            "tenure": rng.normal(size=n),
            "plan": rng.choice(["free", "pro", "team"], n),
            "city": [f"city{i}" for i in rng.integers(0, 60, n)],
            "is_mobile": rng.choice([True, False], n),
            "country": ["IN"] * n,
            "spend_after": rng.normal(size=n),
        }
    )


def test_profile_flags_ids_constants_and_wide_text():
    p = {c.name: c for c in profile(table())}
    assert p["user_id"].id_like and p["user_id"].unusable_reason.startswith("an ID")
    assert p["country"].constant
    assert p["city"].wide_text and not p["plan"].wide_text
    assert not p["tenure"].id_like  # unique floats are measurements, not IDs
    assert p["is_mobile"].type == "boolean"


def test_small_tables_are_not_all_ids():
    p = {c.name: c for c in profile(table(n=5))}
    assert not p["user_id"].id_like


def test_yes_no_treatment_is_coerced_and_reported():
    out = prepare(table(), "got_it", "retained", ["tenure"])
    assert set(out.df["got_it"]) == {0, 1}
    assert any("1 = 'yes' and 0 = 'no'" in c for c in out.report.coercions)


def test_yes_no_outcome_is_coerced_and_reported():
    df = table()
    df["retained"] = np.where(df["retained"] == 1, "Yes", "No")
    out = prepare(df, "got_it", "retained")
    assert set(out.df["retained"]) == {0, 1}
    assert any("'retained' was read as 1 = 'Yes'" in c for c in out.report.coercions)


def test_boolean_treatment_and_covariate_become_0_1():
    df = table()
    df["got_it"] = df["got_it"] == "yes"
    out = prepare(df, "got_it", "retained", ["is_mobile"])
    assert out.df["got_it"].dtype.kind == "i" and out.df["is_mobile"].dtype.kind == "i"
    assert len(out.report.coercions) == 2


def test_ambiguous_treatment_values_are_refused():
    df = table()
    df["got_it"] = df["got_it"].map({"yes": "red", "no": "blue"})
    with pytest.raises(DataError, match="got the change"):
        prepare(df, "got_it", "retained")


def test_treatment_needs_two_values():
    df = table()
    df["got_it"] = "yes"
    with pytest.raises(DataError, match="exactly 2 values"):
        prepare(df, "got_it", "retained")


def test_text_outcome_is_refused_plainly():
    with pytest.raises(DataError, match="must be a number or a yes/no"):
        prepare(table(), "got_it", "plan")


def test_unusable_covariates_are_excluded_and_listed_not_dropped_silently():
    out = prepare(table(), "got_it", "retained", ["tenure", "plan", "city", "user_id", "country"])
    assert out.covariates == ("tenure", "plan")
    listed = " ".join(out.report.excluded_columns)
    for c in ("city", "user_id", "country"):
        assert f"'{c}'" in listed
    assert len(out.df) == 100


def test_unusable_driver_is_refused_not_excluded():
    with pytest.raises(DataError, match="decided who got the change"):
        prepare(table(), "got_it", "retained", ["tenure"], selection_on=["city"])


def test_driver_columns_are_always_adjusted_for():
    out = prepare(table(), "got_it", "retained", [], selection_on=["tenure", "not_a_column"])
    assert out.covariates == ("tenure",)


def test_missing_values_are_refused_by_default_with_counts():
    df = table()
    df.loc[:9, "tenure"] = np.nan
    with pytest.raises(DataError, match=r"10 of 100 rows.*'tenure' \(10\)"):
        prepare(df, "got_it", "retained", ["tenure"])


def test_missing_values_error_keeps_the_phrase_the_ui_keys_on():
    from ceteris.agents.data import DROP_ROWS_HINT

    df = table()
    df.loc[:2, "tenure"] = np.nan
    with pytest.raises(DataError) as e:
        prepare(df, "got_it", "retained", ["tenure"])
    assert DROP_ROWS_HINT in str(e.value)
    js = (Path(__file__).parents[2] / "src/ceteris/web/static/app.js").read_text()
    assert f"/{DROP_ROWS_HINT}/" in js


def test_driver_cannot_also_be_the_placebo():
    with pytest.raises(DataError, match="can't also be the placebo"):
        prepare(
            table(), "got_it", "retained", [], selection_on=["tenure"], placebo_outcome="tenure"
        )


def test_missing_values_in_unused_columns_do_not_matter():
    df = table()
    df.loc[:9, "spend_after"] = np.nan
    out = prepare(df, "got_it", "retained", ["tenure"])
    assert out.report.n_rows_used == 100 and not out.report.dropped_reasons


def test_dropping_rows_is_explicit_and_reported():
    df = table()
    df.loc[:9, "tenure"] = np.nan
    df.loc[5:14, "retained"] = np.nan
    out = prepare(df, "got_it", "retained", ["tenure"], missing="drop_rows")
    assert out.report.n_rows_in == 100 and out.report.n_rows_used == 85
    assert "Dropped 15 of 100 rows (15.0%)" in out.report.dropped_reasons[0]
    assert "'retained' (10)" in out.report.dropped_reasons[0]
    assert not out.df.isna().any().any()


def test_placebo_kept_and_must_be_numeric():
    out = prepare(table(), "got_it", "retained", ["tenure"], placebo_outcome="spend_after")
    assert "spend_after" in out.df.columns and "spend_after" not in out.covariates
    with pytest.raises(DataError, match="placebo"):
        prepare(table(), "got_it", "retained", placebo_outcome="plan")


def test_unknown_and_same_columns():
    with pytest.raises(DataError, match="not a column"):
        prepare(table(), "got_it", "nope")
    with pytest.raises(DataError, match="different columns"):
        prepare(table(), "retained", "retained")


def test_describe_never_empty():
    out = prepare(table(), "retained", "tenure")
    assert describe(out.report) == ["Used all 100 rows as they were; nothing was changed."]


# ---------- column roles ----------


def roles_reply(items):
    return json.dumps({"columns": [{"name": n, "role": r, "reason": "x"} for n, r in items]})


def test_roles_from_schema_only_and_mapped_to_real_columns():
    fake = FakeProvider(
        [
            roles_reply(
                [
                    ("Tenure", "before"),
                    ("spend_after", "after"),
                    ("user_id", "id"),
                    ("made_up", "before"),
                    ("tenure", "after"),  # duplicate: the first answer wins
                ]
            )
        ]
    )
    d = draft_roles(fake, table(), "got_it", "retained")
    assert d.roles["tenure"] == "before" and d.roles["spend_after"] == "after"
    assert d.roles["user_id"] == "id" and d.roles["plan"] == "unclear"  # left out -> unclear
    assert "got_it" not in d.roles and "retained" not in d.roles
    assert d.unknown_names == ("made_up",)
    prompt = fake.calls[0]["prompt"]
    assert "free" not in prompt and "city12" not in prompt  # no row values


def test_roles_use_descriptions():
    fake = FakeProvider([roles_reply([])])
    draft_roles(fake, table(), "got_it", "retained", {"tenure": "days since signup"})
    assert "days since signup" in fake.calls[0]["prompt"]


# ----- ADR-051: the person says which value got the change -----
def _labelled(a, b, n=100):
    df = table(n)
    df["got_it"] = df["got_it"].map({"yes": a, "no": b})
    return df


def test_control_and_test_are_read_without_asking():
    out = prepare(_labelled("test", "control"), "got_it", "retained")
    assert set(out.df["got_it"]) == {0, 1}
    assert any("1 = 'test' and 0 = 'control'" in c for c in out.report.coercions)


def test_one_known_no_word_makes_the_other_value_yes():
    out = prepare(_labelled("new_checkout", "holdout"), "got_it", "retained")
    assert any("1 = 'new_checkout' and 0 = 'holdout'" in c for c in out.report.coercions)


def test_unclear_labels_say_how_to_choose():
    with pytest.raises(DataError, match="--treated-value") as e:
        prepare(_labelled("gate_40", "gate_30"), "got_it", "retained")
    assert "'gate_30'" in str(e.value) and "got the change" in str(e.value)


def test_the_persons_choice_decides_and_is_reported():
    df = _labelled("gate_40", "gate_30")
    out = prepare(df, "got_it", "retained", treated_value="gate_40")
    assert (out.df["got_it"] == (df["got_it"] == "gate_40").astype(int)).all()
    assert any("chosen by you" in c and "1 = 'gate_40'" in c for c in out.report.coercions)
    # The choice also overrides a guess, e.g. when 'control' really got the change.
    out = prepare(_labelled("test", "control"), "got_it", "retained", treated_value="control")
    assert any("1 = 'control'" in c for c in out.report.coercions)


def test_a_choice_that_isnt_a_value_is_refused():
    with pytest.raises(DataError, match="isn't one of"):
        prepare(_labelled("gate_40", "gate_30"), "got_it", "retained", treated_value="gate_50")
