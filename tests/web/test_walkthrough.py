# ruff: noqa: E501
"""One person's whole session through the page's API (launch roadmap P5.3): set up their own data, plan a
launch, ask whether it worked, check other metrics, find it in Past reviews and export it. A scripted model
stands in for the AI; a browser-driven test would need a new heavy dependency, so this walks the same calls
the page makes, in the page's order."""

import io
import json

import numpy as np
import pandas as pd

from ceteris.llm.fake import FakeProvider
from tests.web.test_launch_log import _ask, _script, _workspace


def _csv(df):
    b = io.StringIO()
    df.to_csv(b, index=False)
    return b.getvalue().encode()


def _files():
    rng = np.random.default_rng(11)
    n = 3000
    ids = [f"A{i}" for i in range(n)]
    accounts = pd.DataFrame(
        {"Account No": ids, "Tier": rng.choice(["free", "pro"], n), "Opened On": "2025-12-01"}
    )
    arm = rng.random(n) < 0.5
    rollout = pd.DataFrame(
        {
            "account_no": ids,
            "flag_name": "new_checkout",
            "arm": np.where(arm, "test", "holdout"),
            "seen_on": "2026-03-02",
        }
    )
    rows = []
    for i, a in enumerate(ids):  # 13 weeks of history before the launch, 4 weeks after
        for _ in range(rng.poisson(1.5)):
            rows.append(
                (
                    a,
                    str(pd.Timestamp("2025-12-01") + pd.Timedelta(days=int(rng.integers(0, 91)))),
                    20.0,
                )
            )
        if rng.random() < (0.5 if arm[i] else 0.35):
            rows.append((a, "2026-03-10", 20.0))
    purchases = pd.DataFrame(rows, columns=["account_no", "bought_on", "value"])
    note = b"# New checkout: test plan\n\nWe test the new checkout as a 50/50 experiment, random per account, from 2 March 2026. Metric: purchases in the 4 weeks after. Contact: pm@shop.example\n"
    return {"Account List (export).csv": _csv(accounts), "rollout events.csv": _csv(rollout),
            "Purchases 2026.csv": _csv(purchases), "launch plan.md": note}  # fmt: skip


def test_a_whole_session_without_the_terminal(tmp_path):
    c = _workspace(_files(), tmp_path, lambda: FakeProvider(_script()))

    # Your data: ready, with a question built from the schema.
    ready = c.get("/api/workspace/ready").json()
    assert (
        ready["simulated"] is False
        and ready["examples"]
        and all(x["available"] for x in ready["checks"][:3])
    )

    # Before you launch: a 50/50 test of a 20% change in purchases is answerable; saved.
    opts = c.get("/api/plan/options").json()
    assert opts["unit"] == "account_no"
    metric = next(o["metric"] for o in opts["metrics"] if o["metric"]["kind"] == "count")
    plan = c.post(
        "/api/plan",
        json={
            "request": {
                "metric": metric,
                "rollout": "share",
                "share": 0.5,
                "effect": 0.2,
                "weeks": 4,
            },
            "title": "New checkout",
        },
    )
    assert plan.status_code == 200, plan.text
    assert plan.json()["answerable"] == "yes" and "account_no" in plan.json()["to_log"][0]

    # Ask: the scripted agent answers; the contact email in the note was masked; saved.
    co = c.get("/api/agent/company").json()
    assert co["masked"] == 1
    job, s = _ask(c)
    assert not s["error"] and s["view"]["kind"] == "answer" and s["view"]["masked"] == 1
    assert s["view"]["estimate"]["low"] <= 0.15 <= s["view"]["estimate"]["high"]

    # Other metrics on the same table.
    g = c.post(
        f"/api/agent/{job}/guardrails",
        json={
            "metrics": [
                {
                    "table": "purchases_2026",
                    "kind": "sum",
                    "date_column": "bought_on",
                    "value_column": "value",
                    "label": "Spend",
                }
            ]
        },
    )
    assert g.status_code == 200 and g.json()["results"][0]["status"] == "reading"

    # Past reviews: the plan and the answer, newest first; the answer exports as a safe page.
    reviews = c.get("/api/reviews").json()["reviews"]
    assert [r["kind"] for r in reviews] == ["review", "plan"]
    page = c.get(f"/api/reviews/{reviews[0]['id']}/export")
    assert page.status_code == 200 and "<script" not in page.text and "Spend" in page.text
    assert "pm@shop.example" not in json.dumps(c.get(f"/api/reviews/{reviews[0]['id']}").json())
