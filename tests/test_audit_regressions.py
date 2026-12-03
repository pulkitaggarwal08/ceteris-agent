"""Regression tests for the 11 Nov 2026 independent audits (ADR-010). One test per finding that
was confirmed on the current code; the finding ID from the audit report is in each name."""

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from ceteris.agents.data import DataError, prepare
from ceteris.checks.sensitivity import sensitivity_check
from ceteris.core import analyze
from ceteris.llm.fake import FakeProvider
from ceteris.schema import CausalQuestion, Evidence, RolloutStory
from ceteris.web.app import MAX_DATASETS, create_app

H = {"x-ceteris": "1"}


def sig(x):
    return 1 / (1 + np.exp(-x))


def frame(n=600, conf=1.0, seed=0):
    rng = np.random.default_rng(seed)
    x = rng.normal(size=n)
    t = rng.binomial(1, sig(conf * x))
    return pd.DataFrame({"x": x, "t": t, "y": 1.0 * t + 2 * x + rng.normal(size=n)})


def client(fake=None):
    fake = fake or FakeProvider([])
    return TestClient(create_app(provider_factory=lambda: fake), headers=H), fake


def upload(c, df):
    r = c.post("/api/datasets/upload?filename=a.csv", content=df.to_csv(index=False).encode())
    assert r.status_code == 200, r.text
    return r.json()["dataset_id"]


def body(ds, **kw):
    b = dict(
        dataset_id=ds,
        treatment="t",
        outcome="y",
        estimand="ATE",
        assignment_type="opt_in",
        evidence_quote="Users opted in.",
        covariates=["x"],
        covariates_confirmed=True,
    )
    b.update(kw)
    return b


def test_f1_blank_treatment_is_never_coded_as_control():
    df = frame()
    df["t"] = np.where(df.t == 1, "yes", "no").astype(object)
    df.loc[:99, "t"] = np.nan
    with pytest.raises(DataError, match="'t' \\(100\\)"):
        prepare(df, "t", "y", ["x"])


def test_f2_numeric_treatment_with_blanks_is_a_400_not_a_500():
    c, _ = client()
    df = frame()
    df["t"] = df.t.astype(float)
    df.loc[:9, "t"] = np.nan
    r = c.post("/api/analyze", json=body(upload(c, df)))
    assert r.status_code == 400 and "empty cells" in r.json()["detail"]


def test_f3_infinite_values_upload_fine_and_are_refused_plainly():
    c, _ = client()
    df = frame()
    df.loc[2, "x"] = np.inf
    ds = upload(c, df)
    r = c.post("/api/analyze", json=body(ds))
    assert r.status_code == 400 and "infinite values" in r.json()["detail"]


def test_f5_driver_in_other_case_is_matched_not_called_missing():
    c, _ = client()
    r = c.post("/api/analyze", json=body(upload(c, frame()), covariates=[], selection_on=["X"]))
    out = r.json()
    assert r.status_code == 200, out
    assert out["verdict"]["label"] != "refused"
    assert any("matched to the column 'x'" in line for line in out["data_report"]["lines"])


@pytest.mark.parametrize("placebo", ["t", "y"])
def test_f7_placebo_cannot_be_the_change_or_the_outcome(placebo):
    with pytest.raises(DataError, match="placebo test needs"):
        prepare(frame(), "t", "y", ["x"], placebo_outcome=placebo)


def test_f8_tiny_group_gets_a_plain_message():
    df = frame()
    df["t"] = 0
    df.loc[:2, "t"] = 1
    with pytest.raises(DataError, match="Only 3 rows got the change"):
        prepare(df, "t", "y", ["x"])


def test_f9_constant_and_t_named_covariates_do_not_crash_sensitivity():
    df = frame()
    df["k"] = 1.0
    assert sensitivity_check(df, "t", "y", ["k"]).status == "unavailable"
    df["_t"] = df["x"] * 0.5 + np.random.default_rng(1).normal(size=len(df))
    assert sensitivity_check(df, "t", "y", ["x", "_t"]).status in ("pass", "warn")


def test_f10_too_wide_table_is_not_blamed_on_gemini_and_sends_nothing():
    c, fake = client()
    rng = np.random.default_rng(0)
    wide = pd.DataFrame(
        rng.normal(size=(3, 1500)), columns=[f"column_{i:04d}" for i in range(1500)]
    )
    r = c.post("/api/question", json={"dataset_id": upload(c, wide), "text": "did it work?"})
    assert r.status_code == 413 and "nothing was sent" in r.json()["detail"]
    assert fake.calls == []


def test_w1_other_host_names_are_refused():
    c, _ = client()
    assert c.get("/api/demos", headers={"host": "evil.example"}).status_code == 403
    assert c.get("/api/demos", headers={"host": "127.0.0.1:8765"}).status_code == 200


def test_w2_posts_without_the_custom_header_are_refused():
    c = TestClient(create_app(provider_factory=FakeProvider))
    r = c.post("/api/datasets/upload?filename=a.csv", content=b"a,b\n1,2\n")
    assert r.status_code == 403


def test_w3_dataset_store_is_capped():
    c, _ = client()
    ids = [upload(c, frame(n=50, seed=i)) for i in range(MAX_DATASETS + 2)]
    r = c.post("/api/analyze", json=body(ids[0]))
    assert r.status_code == 404  # the oldest was evicted
    assert c.post("/api/analyze", json=body(ids[-1])).status_code == 200


def test_a1_unchecked_random_claim_is_marked_not_silently_trusted():
    df = frame(conf=2.0)
    q = CausalQuestion(treatment="t", outcome="y", unit="user", estimand="ATE")
    story = RolloutStory(
        assignment_type="randomized",
        evidence=[Evidence(source="text", url_or_path="x", quote="Random 50%.")],
    )
    v = analyze(df, q, story, [], None, 0)
    balance = next(c for c in v.checks if c.name == "balance")
    assert balance.status == "unavailable" and v.label == "medium"


def test_b2_post_treatment_columns_need_explicit_confirmation():
    c, _ = client()
    ds = upload(c, frame())
    r = c.post("/api/analyze", json=body(ds, covariates_confirmed=False))
    assert r.status_code == 400 and "measured before the change" in r.json()["detail"]


def test_finding11_every_answer_states_the_hidden_driver_caveat():
    c, _ = client()
    # The reason is named (ADR-053: an unnamed reason now refuses before any answer).
    out = c.post("/api/analyze", json=body(upload(c, frame()), selection_on=["x"])).json()
    assert "No check can see a factor" in out["readout"]["confidence_reason"]
    assert "No check can see a factor" in out["readout"]["summary_text"]


def test_web_analysis_writes_a_trace_without_rows(tmp_path):
    import json

    c = TestClient(create_app(provider_factory=FakeProvider, trace_dir=tmp_path), headers=H)
    df = frame()
    out = c.post("/api/analyze", json=body(upload(c, df))).json()
    blob = (tmp_path / out["trace"]).read_text()
    assert json.loads(blob)["steps"][0]["inputs"]["data"]["rows"] == len(df)
    assert f"{df['x'].iloc[0]:.6f}"[:8] not in blob


def test_followup_randomized_uploads_also_confirm_column_timing():
    c, _ = client()
    ds = upload(c, frame())
    r = c.post(
        "/api/analyze",
        json=body(ds, assignment_type="randomized", covariates_confirmed=False),
    )
    assert r.status_code == 400 and "measured before the change" in r.json()["detail"]
    ok = c.post("/api/analyze", json=body(ds, assignment_type="randomized", covariates=[]))
    assert ok.status_code == 200  # no traits ticked, nothing to confirm
