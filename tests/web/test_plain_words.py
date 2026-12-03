# ruff: noqa: E501  (sentences shown to people)
"""ADR-047: the answer screen's first sentence is in plain words, never internal check names or error text."""

import pytest

from ceteris.web.plain import (
    plain_doubts,
    plain_overlap,
    plain_range,
    plain_reason,
    plain_settle,
    plain_stopped,
)

JARGON = (
    "group_placebo",
    "pre_trend",
    "placebo",
    "covariate",
    "estimand",
    "last error",
    "no analysis",
)


@pytest.mark.parametrize(
    "reason, expect",
    [
        (
            "the rollout was driven by 'churn_risk_score', which is not in the data, so no adjustment can remove that bias",
            "chosen by churn_risk_score",
        ),
        (
            "checks failed: group_placebo (the real estimate doesn't stand out: it falls within the middle 90%)",
            "never got the launch",
        ),
        (
            "checks failed: placebo (effect on before 0.12); balance (smd 0.4)",
            "couldn't have affected",
        ),
        ("checks failed: pre_trend (slope differs)", "drifting apart"),
        (
            "non-random rollout and no pre-treatment covariates to adjust for",
            "weren't split at random",
        ),
    ],
)
def test_refusal_reasons_are_plain(reason, expect):
    out = plain_reason(reason)
    assert expect in out.lower() or expect in out
    assert not any(j in out.lower() for j in JARGON), out


@pytest.mark.parametrize(
    "why, expect",
    [
        (
            "no analysis: could not find the launch in 8 steps (last error: Give a pattern to look for (and there must be log files).)",
            "couldn't find the launch",
        ),
        (
            "no analysis: The table was built but can't be analysed: everybody in the table got the change, so there is no comparison group.",
            "no one to compare",
        ),
        ("no analysis: the pipeline failed (KeyError: 'x')", "went wrong"),
    ],
)
def test_stopped_reasons_hide_internal_errors(why, expect):
    out = plain_stopped(why)
    assert expect in out
    assert "last error" not in out and "KeyError" not in out


def test_range_and_doubts_are_plain():
    assert (
        plain_range("95% range +1.4 percentage points to +4.1 percentage points")
        == "Most likely between +1.4 and +4.1 points."
    )
    d = plain_doubts(
        "Open doubts: the placebo test didn't run (no earlier number). This relies on random assignment, as quoted.",
        "rests",
    )
    assert d == "Worth knowing: one of the checks couldn't run (no earlier number)."


def test_next_time_and_overlaps_are_plain_and_keep_their_caveats():
    raw = "Run a randomised 50/50 holdout among customers eligible for the change: about 10,000 per group (20,000 in total) for 4 weeks would detect an effect of 0.0551 on 'orders_after' (the smallest effect; 80% power, 5% level)."
    out = plain_settle(raw)
    assert (
        "10,000 in each, for 4 weeks" in out and "5.5 or more per 100" in out and "power" not in out
    )
    caveat = raw + " This data has 500 customers, enough only for effects of about 0.2 or more."
    assert "This data has 500 customers" in plain_settle(caveat)
    assert plain_settle("anything else") == "anything else"
    assert "on the same day" in plain_overlap(
        "- 'free_shipping' started 0 days apart and reached 32% of the units exposed to 'x'"
    )
