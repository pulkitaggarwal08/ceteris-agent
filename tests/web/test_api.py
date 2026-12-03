"""Web API: upload -> question -> analyze, including the refusal and bad-input paths."""

import json

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from ceteris.datasets.fetch import CACHE
from ceteris.llm.fake import FakeProvider
from ceteris.web.app import create_app


def sig(x):
    return 1 / (1 + np.exp(-x))


def csv(randomized=False, n=3000, seed=0, labels=("no", "yes")):
    rng = np.random.default_rng(seed)
    x1, x2 = rng.normal(size=(2, n))
    t = rng.binomial(1, np.full(n, 0.5) if randomized else sig(0.8 * x1))
    y = (rng.random(n) < sig(-1 + 0.5 * t + 0.5 * x1)).astype(int)
    df = pd.DataFrame(
        {
            "user_id": np.arange(n),
            "tenure": x1,
            "plan": np.where(x2 > 0, "pro", "free"),
            "got_feature": np.where(t == 1, labels[1], labels[0]),
            "retained": y,
        }
    )
    return df.to_csv(index=False).encode()


H = {"x-ceteris": "1"}


def client(responses=None):
    fake = FakeProvider(responses or [])
    return TestClient(create_app(provider_factory=lambda: fake), headers=H), fake


def upload(c, body):
    r = c.post("/api/datasets/upload?filename=test.csv", content=body)
    assert r.status_code == 200, r.text
    return r.json()


def test_upload_summarises_columns_and_flags_ids():
    c, _ = client()
    s = upload(c, csv())
    names = {col["name"]: col for col in s["columns"]}
    assert s["n_rows"] == 3000 and names["user_id"]["id_like"] and not names["tenure"]["id_like"]


def test_question_suggestion_uses_schema_only():
    reply = json.dumps(
        {
            "treatment": "got_feature",
            "outcome": "retained",
            "estimand": "ATT",
            "unit": "user",
            "explanation": "e",
            "ambiguities": [],
        }
    )
    c, fake = client([reply])
    s = upload(c, csv())
    r = c.post("/api/question", json={"dataset_id": s["dataset_id"], "text": "Did it help?"})
    assert r.status_code == 200 and r.json()["treatment"] == "got_feature"
    assert "pro" not in fake.calls[0]["prompt"]


def base(ds, **kw):
    b = {
        "dataset_id": ds,
        "treatment": "got_feature",
        "outcome": "retained",
        "estimand": "ATE",
        "unit": "user",
        "assignment_type": "randomized",
        "evidence_quote": "Random 50% rollout.",
        "selection_on": [],
        "covariates": ["tenure", "plan"],
        "placebo_outcome": None,
        "covariates_confirmed": True,
    }
    b.update(kw)
    return b


def test_randomized_answer_with_yes_no_treatment():
    c, _ = client()
    s = upload(c, csv(randomized=True))
    r = c.post("/api/analyze", json=base(s["dataset_id"]))
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["verdict"]["label"] in {"high", "medium"}
    assert any("1 = 'yes'" in line for line in out["data_report"]["lines"])
    assert out["data_report"]["n_rows_used"] == 3000
    assert out["binary_outcome"] and "percentage points" in out["readout"]["effect"]
    assert out["readout"]["summary_text"].startswith("Effect of got_feature on retained")


def test_refuses_when_named_driver_is_missing():
    c, _ = client()
    s = upload(c, csv())
    r = c.post(
        "/api/analyze",
        json=base(s["dataset_id"], assignment_type="targeted", selection_on=["last_active_days"]),
    )
    out = r.json()
    assert out["verdict"]["label"] == "refused"
    assert "last_active_days" in out["readout"]["body"] and out["readout"]["next_step"]


def test_non_random_claim_needs_evidence():
    c, _ = client()
    s = upload(c, csv())
    r = c.post(
        "/api/analyze", json=base(s["dataset_id"], assignment_type="opt_in", evidence_quote="")
    )
    assert r.status_code == 400 and "evidence" in r.json()["detail"]


def test_ambiguous_treatment_labels_are_rejected():
    c, _ = client()
    s = upload(c, csv(labels=("A", "B")))
    r = c.post("/api/analyze", json=base(s["dataset_id"]))
    assert r.status_code == 400 and "got the change" in r.json()["detail"]


def test_numeric_id_covariate_does_not_break_the_analysis():
    c, _ = client()
    s = upload(c, csv(randomized=True))
    r = c.post("/api/analyze", json=base(s["dataset_id"], covariates=["user_id", "tenure"]))
    assert r.status_code == 200  # numeric id is allowed (user unticks it in the UI by default)


def test_index_and_eval_endpoints():
    c, _ = client()
    assert "Ceteris" in c.get("/").text
    assert c.get("/static/app.js").headers["cache-control"] == "no-cache"
    assert "cases" in c.get("/api/eval").json()


@pytest.mark.skipif(not (CACHE / "hillstrom.csv").exists(), reason="demo data not downloaded")
def test_demo_rct_returns_truth():
    c, _ = client()
    s = c.post("/api/datasets/demo/hillstrom_rct").json()
    r = c.post(
        "/api/analyze",
        json=base(
            s["dataset_id"],
            treatment="treatment",
            outcome="visit",
            unit=s["unit"],
            covariates=["recency", "history", "channel"],
        ),
    )
    out = r.json()
    assert s["unit"] == "customer" and "customers" in out["readout"]["who"]
    assert out["truth"]["value"] == pytest.approx(0.0452, abs=1e-3)
    v = out["verdict"]["estimate"]
    assert v["ci_low"] <= out["truth"]["value"] <= v["ci_high"]


def test_driver_that_is_a_column_is_always_adjusted_for():
    c, _ = client()
    s = upload(c, csv())
    r = c.post(
        "/api/analyze",
        json=base(
            s["dataset_id"],
            assignment_type="targeted",
            selection_on=["tenure"],
            covariates=["plan"],
        ),
    )
    out = r.json()
    assert "tenure" in out["covariates_used"]
    assert out["verdict"]["label"] != "refused" or "not in the data" not in out["readout"]["body"]


def test_rollout_suggestion_endpoint():
    reply = json.dumps(
        {
            "assignment_type": "targeted",
            "quotes": ["We sent it to users who were active this week."],
            "selection_on": ["Tenure", "last_active_days"],
            "explanation": "e",
            "ambiguities": [],
        }
    )
    c, fake = client([reply])
    s = upload(c, csv())
    r = c.post(
        "/api/rollout",
        json={
            "dataset_id": s["dataset_id"],
            "treatment": "got_feature",
            "text": "Launch. We sent it to users who were active this week.",
        },
    )
    out = r.json()
    assert r.status_code == 200, out
    assert out["selection_on"] == ["tenure", "last_active_days"]
    assert out["missing_drivers"] == ["last_active_days"]


def test_rollout_paraphrase_gives_clear_error():
    bad = json.dumps(
        {
            "assignment_type": "opt_in",
            "quotes": ["made up"],
            "selection_on": [],
            "explanation": "e",
            "ambiguities": [],
        }
    )
    c, _ = client([bad, bad])
    s = upload(c, csv())
    r = c.post(
        "/api/rollout",
        json={
            "dataset_id": s["dataset_id"],
            "treatment": "got_feature",
            "text": "Users could turn it on in settings.",
        },
    )
    assert r.status_code == 422 and "not found" in r.json()["detail"]


def test_github_to_answer_keeps_each_citation():
    """T12: fetch a PR -> Gemini cites it -> the answer carries the PR link as evidence."""
    import httpx

    pr = {
        "number": 3,
        "title": "Ship to active users",
        "html_url": "https://github.com/acme/app/pull/3",
        "body": "We sent it to users who were active this week.",
        "comments": 0,
    }
    table = {"/repos/acme/app": {"private": False}, "/repos/acme/app/pulls/3": pr}
    gh = httpx.Client(
        transport=httpx.MockTransport(
            lambda req: (
                httpx.Response(200, json=table[req.url.path])
                if req.url.path in table
                else httpx.Response(404, json={})
            )
        )
    )
    reply = json.dumps(
        {
            "assignment_type": "targeted",
            "quotes": ["We sent it to users who were active this week."],
            "selection_on": ["tenure"],
            "explanation": "e",
            "ambiguities": [],
        }
    )
    fake = FakeProvider([reply])
    c = TestClient(create_app(provider_factory=lambda: fake, github_http=gh), headers=H)
    s = upload(c, csv())

    r = c.post("/api/github", json={"refs": "https://github.com/acme/app/pull/3"})
    assert r.status_code == 200, r.text
    docs = r.json()["documents"]
    assert [d["url"] for d in docs] == ["https://github.com/acme/app/pull/3"]

    r = c.post(
        "/api/rollout",
        json={"dataset_id": s["dataset_id"], "treatment": "got_feature", "documents": docs},
    )
    assert r.status_code == 200, r.text
    ev = r.json()["evidence"]
    assert ev == [
        {
            "source": "github",
            "url_or_path": "https://github.com/acme/app/pull/3",
            "quote": "We sent it to users who were active this week.",
        }
    ]

    r = c.post(
        "/api/analyze",
        json={
            "dataset_id": s["dataset_id"],
            "treatment": "got_feature",
            "outcome": "retained",
            "estimand": "ATT",
            "assignment_type": "targeted",
            "evidence": ev,
            "selection_on": ["tenure"],
            "covariates": ["plan"],
            "covariates_confirmed": True,
        },
    )
    assert r.status_code == 200, r.text
    assert r.json()["evidence"] == ev


def test_github_errors_are_plain_and_not_gemini_errors():
    c, _ = client()
    r = c.post("/api/github", json={"refs": "https://example.com/acme/app/pull/1"})
    assert r.status_code == 422
    assert "isn't a GitHub link" in r.json()["detail"]
    assert "Gemini" not in r.json()["detail"]


def test_missing_values_refused_by_default_then_dropped_on_request():
    """T13: no silent drops. The default refuses with counts; drop_rows is explicit and reported."""
    df = pd.read_csv(__import__("io").BytesIO(csv()))
    df.loc[:99, "tenure"] = np.nan
    c, _ = client()
    s = upload(c, df.to_csv(index=False).encode())
    body = {
        **base(s["dataset_id"]),
        "assignment_type": "targeted",
        "evidence_quote": "x",
        "selection_on": ["tenure"],
    }
    r = c.post("/api/analyze", json=body)
    assert r.status_code == 400 and "100 of 3,000 rows" in r.json()["detail"]
    r = c.post("/api/analyze", json={**body, "missing": "drop_rows"})
    assert r.status_code == 200, r.text
    rep = r.json()["data_report"]
    assert rep["n_rows_used"] == 2900 and "Dropped 100 of 3,000 rows" in rep["lines"][-1]
    assert "Dropped 100 of 3,000 rows" in r.json()["readout"]["summary_text"]


def test_ticked_id_column_is_excluded_and_listed():
    c, _ = client()
    s = upload(c, csv())
    body = {**base(s["dataset_id"]), "covariates": ["tenure", "user_id"]}
    r = c.post("/api/analyze", json=body)
    assert r.status_code == 200, r.text
    out = r.json()
    assert "user_id" not in out["covariates_used"]
    assert any("'user_id' was not adjusted for" in x for x in out["data_report"]["lines"])


def test_roles_endpoint_suggests_from_schema():
    reply = json.dumps(
        {
            "columns": [
                {"name": "tenure", "role": "before", "reason": "r"},
                {"name": "user_id", "role": "id", "reason": "r"},
            ]
        }
    )
    c, fake = client([reply])
    s = upload(c, csv())
    r = c.post(
        "/api/roles",
        json={"dataset_id": s["dataset_id"], "treatment": "got_feature", "outcome": "retained"},
    )
    assert r.status_code == 200, r.text
    assert r.json()["roles"] == {"user_id": "id", "tenure": "before", "plan": "unclear"}
    assert "pro" not in fake.calls[0]["prompt"]


def test_page_offers_the_two_values_and_the_choice_decides():
    # ADR-051: 'gate_30'/'gate_40' can't be guessed, so the page asks, and the choice is used.
    c, _ = client()
    s = upload(c, csv(randomized=True, labels=("gate_30", "gate_40")))
    col = next(x for x in s["columns"] if x["name"] == "got_feature")
    assert col["levels"] == ["gate_30", "gate_40"] and col["yes_guess"] is None
    r = c.post("/api/analyze", json=base(s["dataset_id"]))
    assert r.status_code == 400 and "got the change" in r.json()["detail"]
    r = c.post("/api/analyze", json=base(s["dataset_id"], treated_value="gate_40"))
    assert r.status_code == 200, r.text
    # A plain pair is guessed, and the guess is offered as the default.
    s = upload(c, csv(randomized=True, labels=("control", "test")))
    col = next(x for x in s["columns"] if x["name"] == "got_feature")
    assert col["yes_guess"] == "test"
