"""ADR-020: use-case templates, their example tables, and the readiness check against them."""

import pandas as pd
import pytest
from typer.testing import CliRunner

from ceteris import templates as tpl
from ceteris.cli import app
from ceteris.core import analyze
from ceteris.datasets.fetch import CACHE
from ceteris.readiness import build_readiness
from ceteris.schema import CausalQuestion, Evidence, RolloutStory
from tests.web.test_api import base, client, csv, upload

EV = [Evidence(source="text", url_or_path="notes", quote="It went to some users first.")]
CASES = {
    "onboarding": (
        "new_onboarding",
        "retained_d30",
        ["platform", "acquisition_channel"],
        ["platform", "acquisition_channel", "pre_signup_visits", "signup_week"],
        "completed_onboarding",
    ),
    "pricing": (
        "new_paywall",
        "converted_paid",
        ["country"],
        ["country", "device", "sessions_before_paywall"],
        "started_checkout",
    ),
}


def test_every_template_states_the_required_parts():
    assert set(tpl.TEMPLATES) == {"onboarding", "pricing", "campaign"}
    for t in tpl.TEMPLATES.values():
        assert t.unit and t.outcome and t.window and t.confounders
        assert t.minimum and t.do_not_adjust
    assert any("open" in n.hints for n in tpl.TEMPLATES["campaign"].do_not_adjust)


def test_cli_templates_prints_all_and_one():
    r = CliRunner().invoke(app, ["templates"])
    assert r.exit_code == 0, r.output
    for t in tpl.TEMPLATES.values():
        assert t.name in r.output
    assert r.output.count("Do NOT adjust for") == 3
    one = CliRunner().invoke(app, ["templates", "pricing"])
    assert "Pricing" in one.output and "onboarding" not in one.output.lower()
    bad = CliRunner().invoke(app, ["templates", "nope"])
    assert bad.exit_code != 0


@pytest.mark.parametrize("key", ["onboarding", "pricing"])
def test_committed_example_csv_matches_its_seeded_builder(key):
    df, _ = tpl.EXAMPLES[key][0]()
    committed = pd.read_csv(f"examples/templates/{key}.csv")
    pd.testing.assert_frame_equal(committed, df, check_dtype=False)


@pytest.mark.parametrize("key", ["onboarding", "pricing"])
def test_template_adjustment_recovers_the_known_effect(key):
    df, truth = tpl.EXAMPLES[key][0]()
    t, y, drivers, covs, post = CASES[key]
    q = CausalQuestion(treatment=t, outcome=y, unit="user", estimand="ATE")
    story = RolloutStory(assignment_type="targeted", evidence=EV, selection_on=drivers)
    v = analyze(df, q, story, covs, None, 0)
    assert v.label != "refused"
    assert v.estimate.ci_low <= truth <= v.estimate.ci_high
    # Adjusting for the post-change column pulls the estimate well below the truth...
    bad = analyze(df, q, story, [*covs, post], None, 0)
    assert bad.estimate.value < truth / 2
    # ...and only the template check in the readiness report flags it.
    r = build_readiness(df, t, y, "targeted", drivers, [*covs, post], df, template=tpl.get(key))
    flagged = {i.name: i for i in r.items}[
        f"Template '{key}': columns that must not be adjusted for"
    ]
    assert flagged.status == "problem" and post in flagged.text
    ok = build_readiness(df, t, y, "targeted", drivers, covs, df, template=tpl.get(key))
    item = {i.name: i for i in ok.items}
    assert item[f"Template '{key}': columns that must not be adjusted for"].status == "ok"
    assert post in item[f"Template '{key}': columns that must not be adjusted for"].text
    assert item[f"Template '{key}': minimum columns"].status == "ok"


def test_minimum_columns_missing_is_a_warning():
    df = pd.DataFrame({"arm": [0, 1] * 50, "visit": [0, 1] * 50, "age": range(100)})
    r = build_readiness(
        df, "arm", "visit", "randomized", [], ["age"], df, template=tpl.get("campaign")
    )
    item = {i.name: i for i in r.items}["Template 'campaign': minimum columns"]
    assert item.status == "warn" and "recency or past purchase" in item.text


@pytest.mark.skipif(not (CACHE / "hillstrom.csv").exists(), reason="Hillstrom not downloaded")
def test_campaign_example_is_real_hillstrom_with_its_rct_truth(tmp_path):
    out = tmp_path / "campaign.csv"
    r = CliRunner().invoke(app, ["templates", "campaign", "--example-out", str(out)])
    assert r.exit_code == 0 and "real randomised experiment" in r.output
    df = pd.read_csv(out)
    truth = df[df.got_email == 1].visit.mean() - df[df.got_email == 0].visit.mean()
    assert f"{truth:+.4f}" in r.output
    q = CausalQuestion(treatment="got_email", outcome="visit", unit="customer", estimand="ATE")
    v = analyze(
        df, q, RolloutStory(assignment_type="randomized", evidence=EV), ["recency"], None, 0
    )
    assert v.estimate.ci_low <= truth <= v.estimate.ci_high


def test_orchestrator_and_web_pass_the_template_to_readiness():
    from ceteris.llm.fake import FakeProvider
    from ceteris.orchestrator import ask
    from ceteris.trace import Trace
    from tests.test_orchestrator import Scripted, inputs, q_reply, r_reply, report_reply

    fake = FakeProvider([q_reply(), r_reply(), '{"columns": []}', report_reply("Words.")])
    res = ask(inputs(template="campaign"), fake, Scripted(covariates=["recency"]), Trace())
    assert "Template 'campaign': minimum columns" in res.markdown

    c, _ = client()
    s = upload(c, csv())
    out = c.post("/api/analyze", json=base(s["dataset_id"], template="onboarding")).json()
    assert any(i["name"].startswith("Template 'onboarding'") for i in out["readiness"]["items"])
    bad = c.post("/api/analyze", json=base(s["dataset_id"], template="nope"))
    assert bad.status_code == 400
