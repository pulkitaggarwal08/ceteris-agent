"""Usage spec section 4: every readout says what Ceteris read, what it looked for and couldn't find,
and which kinds of source it couldn't reach."""

from fastapi.testclient import TestClient

from ceteris.coverage import SOURCES, build_coverage
from ceteris.llm.fake import FakeProvider
from ceteris.orchestrator import AutoAccept, ask
from ceteris.trace import Trace
from ceteris.web.app import create_app
from tests.test_orchestrator import inputs, q_reply, r_reply, report_reply, roles_reply, table


def test_a_named_driver_with_no_column_is_reported():
    cov = build_coverage(["Recency", "visit"], 10, ["recency", "loyalty_tier"], "targeted")
    assert len(cov.missing) == 1 and "'loyalty_tier'" in cov.missing[0]  # case-insensitive match
    assert "10 rows and 2 columns" in cov.read[0]
    assert "stated by a person" in cov.read[1]


def test_unknown_rollout_says_what_to_link():
    cov = build_coverage(["a"], 1, [], "unknown")
    assert any("How people were chosen" in m for m in cov.missing)


def test_sources_used_are_not_listed_as_unconnected():
    gh = [("github", "PR 12", "https://github.com/o/r/pull/12")] * 2
    cov = build_coverage(["a"], 1, [], "randomized", gh)
    assert sum("PR 12" in x for x in cov.read) == 1  # the same document once
    assert not any(x.startswith("GitHub") for x in cov.not_connected)
    assert len(cov.not_connected) == len(SOURCES) - 1


def test_every_cli_report_ends_with_the_coverage_list():
    df = table().drop(columns=["recency"])
    fake = FakeProvider([q_reply(), r_reply(), roles_reply(), report_reply("Words.")])
    tr = Trace()
    res = ask(inputs(df=df, data_name="emails.csv"), fake, AutoAccept(), tr)
    assert res.verdict is None or res.verdict.label == "refused"
    assert "## What Ceteris could see" in res.markdown
    assert "emails.csv" in res.markdown and "plan.md" in res.markdown
    assert "'recency' decided who got the change" in res.markdown
    assert any(s["step"] == "coverage" for s in tr.steps)


def test_web_answer_carries_the_coverage_list():
    from tests.test_audit_regressions import H, body, frame, upload

    c = TestClient(create_app(provider_factory=lambda: FakeProvider([])), headers=H)
    r = c.post("/api/analyze", json=body(upload(c, frame()), covariates=[], selection_on=["X"]))
    assert r.status_code == 200, r.text
    cov = r.json()["coverage"]
    assert cov["read"] and cov["not_connected"]
    assert cov["missing"] == []  # 'X' matches column 'x' (case-insensitive), so nothing missing
