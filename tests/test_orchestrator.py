"""T14: the orchestrator runs the fixed pipeline, records a trace without rows, labels unattended
runs, falls back honestly, and the report agent can't change a number (ADR-011)."""

import json

import numpy as np
import pandas as pd
import pytest
from typer.testing import CliRunner

from ceteris.agents.report import fence, numbers_in
from ceteris.connectors import SourceDoc
from ceteris.llm.fake import FakeProvider
from ceteris.orchestrator import AUTO, AskError, AskInputs, AutoAccept, ask
from ceteris.schema import CausalQuestion
from ceteris.trace import Trace


def sig(x):
    return 1 / (1 + np.exp(-x))


def table(n=3000, seed=0):
    rng = np.random.default_rng(seed)
    recency = rng.normal(size=n)
    t = rng.binomial(1, sig(1.2 * recency))
    y = (rng.random(n) < sig(-1 + 0.4 * t + 0.6 * recency)).astype(int)
    return pd.DataFrame(
        {
            "customer_id": np.arange(n),
            "recency": recency,
            "channel": rng.choice(["web", "phone"], n),
            "got_email": t,
            "visit": y,
            "spend_after": y * rng.gamma(2, 20, n),
        }
    )


NOTES = "Send plan. We sent it mostly to customers who bought recently."


def q_reply(t="got_email", y="visit"):
    return json.dumps(
        {
            "treatment": t,
            "outcome": y,
            "estimand": "ATE",
            "unit": "customer",
            "explanation": "e",
            "ambiguities": [],
        }
    )


def r_reply(kind="targeted", quotes=("We sent it mostly to customers who bought recently.",)):
    return json.dumps(
        {
            "assignment_type": kind,
            "quotes": list(quotes),
            "selection_on": ["recency"] if kind == "targeted" else [],
            "explanation": "e",
            "ambiguities": [],
        }
    )


def roles_reply():
    cols = [
        ("customer_id", "id"),
        ("recency", "before"),
        ("channel", "before"),
        ("spend_after", "after"),
    ]
    return json.dumps({"columns": [{"name": n, "role": r, "reason": "x"} for n, r in cols]})


def report_reply(text):
    return json.dumps({"plain_words": text})


def inputs(**kw):
    base = dict(
        question="Did the email increase visits?",
        df=table(),
        notes=[SourceDoc("text", "notes", "plan.md", "plan.md", NOTES)],
    )
    base.update(kw)
    return AskInputs(**base)


class Scripted:
    """A person at the checkpoints who accepts drafts but can override covariates."""

    def __init__(self, covariates=None, confirmed=True):
        self.cov, self.ok = covariates, confirmed

    def question(self, draft, error, columns):
        return draft.question

    def rollout(self, draft, error):
        return draft.story

    def covariates(self, proposed, roles, candidates):
        return (self.cov if self.cov is not None else proposed), self.ok


def test_full_run_with_a_person_at_the_checkpoints():
    fake = FakeProvider(
        [q_reply(), r_reply(), roles_reply(), report_reply("Plain words with no numbers.")],
        tokens=(1000, 100),
    )
    tr = Trace(0.30, 2.50)
    res = ask(inputs(), fake, Scripted(), tr)
    assert res.verdict.label in ("medium", "high")
    assert res.verdict.method.covariates == ("recency", "channel")  # 'after' and 'id' left out
    assert "spend_after" not in res.verdict.method.covariates
    assert "Plain words with no numbers." in res.markdown
    res2 = ask(
        inputs(descriptions={"visit": "visited in the 2 weeks after"}),
        FakeProvider([q_reply(), r_reply(), roles_reply(), report_reply("Words.")]),
        Scripted(),
        Trace(),
    )
    assert "visit: visited in the 2 weeks after" in res2.markdown
    assert "from your notes (plan.md)" in res.markdown
    assert AUTO not in res.markdown
    d = tr.to_dict()
    assert [s["step"] for s in d["steps"]][:3] == [
        "inputs",
        "question_agent",
        "checkpoint_question",
    ]
    assert d["input_tokens"] == 4000 and d["cost_usd"] == pytest.approx(4 * 0.00055)
    blob = json.dumps(d)
    assert "spend_after" in blob  # column names are fine
    assert str(table()["recency"].iloc[0])[:8] not in blob  # no row values
    assert d["steps"][0]["inputs"]["data"]["rows"] == 3000


def test_unattended_run_is_labelled_everywhere():
    fake = FakeProvider([q_reply(), r_reply(), roles_reply(), report_reply("Words.")])
    tr = Trace()
    res = ask(inputs(), fake, AutoAccept(), tr)
    assert AUTO in res.markdown
    assert any(s["note"].startswith(AUTO) for s in tr.steps)


def test_no_notes_means_unknown_rollout_and_a_refusal():
    fake = FakeProvider([q_reply(), report_reply("No reliable answer here.")])
    res = ask(inputs(notes=[]), fake, AutoAccept(), Trace())
    assert res.verdict.label == "refused"
    assert "no supporting quote" in res.markdown


def test_unconfirmed_covariates_stop_the_run():
    fake = FakeProvider([q_reply(), r_reply(), roles_reply()])
    with pytest.raises(AskError, match="only use traits known before the change"):
        ask(inputs(), fake, Scripted(confirmed=False), Trace())


def test_question_failure_unattended_stops_instead_of_guessing():
    fake = FakeProvider([q_reply("nope", "visit"), q_reply("nope", "visit")])
    with pytest.raises(AskError, match="no question could be drafted"):
        ask(inputs(), fake, AutoAccept(), Trace())


def test_roles_failure_falls_back_to_the_person():
    fake = FakeProvider([q_reply(), r_reply(), "not json", "still not json", report_reply("W.")])
    tr = Trace()
    res = ask(inputs(), fake, Scripted(covariates=["recency"]), tr)
    assert res.verdict.method.covariates == ("recency",)
    roles_step = next(s for s in tr.steps if s["step"] == "data_roles_agent")
    assert "error" in roles_step["outputs"]


def test_report_with_an_invented_number_is_replaced_by_the_template():
    fake = FakeProvider(
        [q_reply(), r_reply(), roles_reply(), report_reply("Visits rose by 31.7 points.")]
    )
    tr = Trace()
    res = ask(inputs(), fake, Scripted(), tr)
    rep = next(s for s in tr.steps if s["step"] == "report_agent")
    assert rep["outputs"]["used_llm"] is False
    assert "31.7" not in res.markdown


def test_data_problem_ends_the_run_with_the_reason():
    df = table()
    df.loc[:9, "recency"] = np.nan
    fake = FakeProvider([q_reply(), r_reply(), roles_reply()])
    res = ask(inputs(df=df), fake, Scripted(), Trace())
    assert res.verdict is None and "empty cells" in res.markdown


# ---------- the fence on its own ----------


def _verdict(label="medium", value=0.05, lo=0.02, hi=0.08):
    from ceteris.schema import Estimate, MethodChoice, Refusal, Verdict

    e = Estimate(
        estimand="ATE", value=value, ci_low=lo, ci_high=hi, n_treated=10, n_control=10, method="m"
    )
    m = MethodChoice(method="aipw", estimand="ATE", covariates=("x",), reason="r")
    if label == "refused":
        return Verdict(label="refused", method=m, estimate=e, refusal=Refusal(reason="r"))
    return Verdict(label=label, method=m, estimate=e)


def test_numbers_are_normalised():
    assert numbers_in("+5.0 pts, $1,794 and −0.5;\n1. list item") == {"5", "1794", "0.5"}


def test_fence_rules():
    facts = "Effect: +5.0 percentage points (95% range +2.0 to +8.0)"
    ro = {"effect": "+5.0 percentage points"}
    assert fence("About 5.0 points, range 2.0 to 8.0 (95%).", facts, _verdict(), ro) == []
    assert "numbers not in the facts: 6" in fence("Roughly 6 points.", facts, _verdict(), ro)[0]
    assert fence("This proves it works.", facts, _verdict(), ro)
    assert fence("High confidence in this.", facts, _verdict(), ro)
    for ok in (
        "This is not high confidence yet.",
        "We are not at high confidence yet.",
        "We can't claim high confidence.",
        "This isn't a high-confidence result.",
    ):
        assert fence(ok, facts, _verdict(), ro) == [], ok
    assert fence("We have high confidence now.", facts, _verdict(), ro)
    # T3 removed the confidence label; a stated level is rejected (14 Nov demo recording).
    for bad in ("We have moderate confidence in this answer.", "We are fairly confident."):
        assert "gives a confidence level" in fence(bad, facts, _verdict(), ro), bad
    refused = _verdict("refused", value=1316.0, lo=1000.0, hi=1600.0)
    assert fence("It was 1316 before the veto.", facts + " 1316", refused, ro)
    spans = _verdict(lo=-0.01)
    assert fence("It went up.", facts, spans, ro)
    assert fence("It went up, but no effect is also consistent.", facts, spans, ro) == []


# ---------- CLI ----------


def test_cli_ask_unattended_end_to_end(tmp_path, monkeypatch):
    from ceteris import cli

    csv = tmp_path / "data.csv"
    table().to_csv(csv, index=False)
    notes = tmp_path / "plan.md"
    notes.write_text(NOTES)
    fake = FakeProvider([q_reply(), r_reply(), roles_reply(), report_reply("Plain words.")])
    monkeypatch.setattr("ceteris.llm.settings.make_provider", lambda *a, **k: fake)
    out = tmp_path / "report.md"
    r = CliRunner().invoke(
        cli.app,
        [
            "ask",
            "Did the email increase visits?",
            "--data",
            str(csv),
            "--rollout",
            str(notes),
            "--yes",
            "--out",
            str(out),
            "--trace-dir",
            str(tmp_path / "runs"),
        ],
    )
    assert r.exit_code == 0, r.output
    assert "In plain words" in out.read_text() and AUTO in out.read_text()
    traces = list((tmp_path / "runs").glob("*.json"))
    assert len(traces) == 1 and json.loads(traces[0].read_text())["steps"]


def test_cli_interactive_checkpoints(tmp_path, monkeypatch):
    from ceteris import cli

    csv = tmp_path / "data.csv"
    table().to_csv(csv, index=False)
    notes = tmp_path / "plan.md"
    notes.write_text(NOTES)
    fake = FakeProvider([q_reply(), r_reply(), roles_reply(), report_reply("Plain words.")])
    monkeypatch.setattr("ceteris.llm.settings.make_provider", lambda *a, **k: fake)
    # accept question, accept rollout, accept covariates, confirm timing
    r = CliRunner().invoke(
        cli.app,
        ["ask", "q?", "--data", str(csv), "--rollout", str(notes), "--trace-dir", str(tmp_path)],
        input="y\ny\ny\ny\n",
    )
    assert r.exit_code == 0, r.output
    assert "Check: were all of these known before the change started" in r.output  # ADR-056 wording
    assert AUTO not in r.output


def test_question_object_flows_unchanged():
    assert CausalQuestion(treatment="a", outcome="b", unit="u", estimand="ATE").treatment == "a"


def test_cli_checkpoint_shows_what_a_mapped_driver_column_measures(tmp_path, monkeypatch):
    from ceteris import cli

    csv = tmp_path / "data.csv"
    table().to_csv(csv, index=False)
    notes = tmp_path / "plan.md"
    notes.write_text(NOTES)
    cols = tmp_path / "cols.json"
    cols.write_text(json.dumps({"recency": "months since the last purchase"}))
    fake = FakeProvider([q_reply(), r_reply(), roles_reply(), report_reply("Plain words.")])
    monkeypatch.setattr("ceteris.llm.settings.make_provider", lambda *a, **k: fake)
    r = CliRunner().invoke(
        cli.app,
        [
            "ask",
            "q?",
            "--data",
            str(csv),
            "--rollout",
            str(notes),
            "--columns",
            str(cols),
            "--trace-dir",
            str(tmp_path),
        ],
        input="y\ny\ny\ny\n",
    )
    assert r.exit_code == 0, r.output
    assert "recency means: months since the last purchase" in r.output  # ADR-056 wording
