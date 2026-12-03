"""Demo datasets: real experiments with a known true answer, so a user can check the agent."""

from collections.abc import Callable
from dataclasses import dataclass

import pandas as pd

from ceteris.datasets import hillstrom, lalonde
from ceteris.datasets.osrct import osrct_sample


@dataclass(frozen=True)
class Demo:
    id: str
    title: str
    description: str
    question: str
    rollout_type: str
    rollout_note: str
    selection_on: tuple[str, ...]
    placebo: str | None
    truth_note: str
    load: Callable[[], tuple[pd.DataFrame, float]]
    estimand: str
    unit: str
    columns: dict[str, str]  # data dictionary: column -> short meaning
    notes: str = ""  # example team notes for the rollout agent; written for the demo, labelled so


NOTES_RCT = (
    "Spring campaign test plan (2008). Every customer who bought in the last 12 months was "
    "randomly assigned to one of three groups: a men's merchandise email, a women's merchandise "
    "email, or no email. We tracked site visits, conversions and spend for two weeks after the "
    "send."
)
NOTES_TARGETED = (
    "Women's spring email - send plan. This is a win-back send: budget only covers about half "
    "the list, so it goes mostly to customers who haven't bought from us in a while. Recent "
    "buyers are already engaged, so most of them are skipped. Everyone else gets the summer "
    "newsletter instead. Success metric: site visits within two weeks."
)
NOTES_NSW = (
    "National Supported Work Demonstration, 1975-77. The programme offered 6-18 months of "
    "subsidised work to people with serious labour-market disadvantages: long-term AFDC "
    "recipients, ex-offenders, former drug users and young school dropouts. The comparison "
    "group for this analysis is drawn from a national household survey, not from the "
    "programme's own applicants."
)


HILLSTROM_COLUMNS = {
    "recency": "months since the customer's last purchase",
    "history": "dollars spent in the past year",
    "mens": "bought men's merchandise in the past year (1/0)",
    "womens": "bought women's merchandise in the past year (1/0)",
    "newbie": "new customer in the past 12 months (1/0)",
    "zip_code": "area type: urban, suburban or rural",
    "channel": "how they bought last year: phone, web or both",
    "treatment": "was sent the women's email (1/0)",
    "visit": "visited the website in the 2 weeks after (1/0)",
}
LALONDE_COLUMNS = {
    "treat": "took part in the job-training programme (1/0)",
    "age": "age in years",
    "education": "years of schooling",
    "black": "Black (1/0)",
    "hispanic": "Hispanic (1/0)",
    "married": "married (1/0)",
    "nodegree": "no high-school degree (1/0)",
    "re74": "earnings in 1974, before the programme ($)",
    "re75": "earnings in 1975, before the programme ($)",
    "re78": "earnings in 1978, after the programme ($)",
}


def _hill_biased(hide: bool):
    def load():
        df, ate = hillstrom.load()
        return osrct_sample(df, "treatment", "recency", 1.5, seed=0, hide=hide), ate

    return load


def _lalonde(ctrl: str):
    def load():
        return lalonde.load(ctrl)  # type: ignore[arg-type]

    return load


DEMOS = [
    Demo(
        "hillstrom_rct",
        "Email campaign: real A/B test",
        "64,000 shoppers were randomly sent the women's email or nothing (Hillstrom, 2008). "
        "Men's arm removed.",
        "Did the women's email increase website visits?",
        "randomized",
        "Customers were randomly assigned to receive the women's email or no email.",
        (),
        None,
        "True effect, from the full randomised experiment",
        hillstrom.load,
        "ATE",
        "customer",
        HILLSTROM_COLUMNS,
        NOTES_RCT,
    ),
    Demo(
        "hillstrom_biased_visible",
        "Email campaign: targeted send, driver recorded",
        "The same experiment, resampled so the email went mostly to lapsed customers. "
        "The 'recency' column is still in the data.",
        "Did the women's email increase website visits?",
        "targeted",
        "The campaign was sent mostly to customers who hadn't bought in a while.",
        ("recency",),
        None,
        "True effect, from the full randomised experiment",
        _hill_biased(False),
        "ATE",
        "customer",
        HILLSTROM_COLUMNS,
        NOTES_TARGETED,
    ),
    Demo(
        "hillstrom_biased_hidden",
        "Email campaign: targeted send, driver missing",
        "Same targeted send, but the 'recency' column was removed, as in an export that lacks a "
        "last-active field. Try it with and without naming the driver.",
        "Did the women's email increase website visits?",
        "targeted",
        "The campaign was sent mostly to customers who hadn't bought in a while.",
        ("recency",),
        None,
        "True effect, from the full randomised experiment",
        _hill_biased(True),
        "ATE",
        "customer",
        HILLSTROM_COLUMNS,
        NOTES_TARGETED,
    ),
    Demo(
        "lalonde_cps",
        "Job training: survey comparison group (CPS)",
        "185 people in a job-training programme (NSW) compared with 15,992 survey respondents. "
        "The classic case where simple methods mislead.",
        "Did the job training raise 1978 earnings for the people who took it?",
        "targeted",
        "The programme targeted disadvantaged workers; the comparison group comes from a "
        "national survey.",
        (),
        "re75",
        "True effect on participants, from the original randomised experiment",
        _lalonde("cps"),
        "ATT",
        "worker",
        LALONDE_COLUMNS,
        NOTES_NSW,
    ),
    Demo(
        "lalonde_psid",
        "Job training: survey comparison group (PSID)",
        "The same 185 participants compared with 2,490 respondents from a different survey.",
        "Did the job training raise 1978 earnings for the people who took it?",
        "targeted",
        "The programme targeted disadvantaged workers; the comparison group comes from a "
        "national survey.",
        (),
        "re75",
        "True effect on participants, from the original randomised experiment",
        _lalonde("psid"),
        "ATT",
        "worker",
        LALONDE_COLUMNS,
        NOTES_NSW,
    ),
]
BY_ID = {d.id: d for d in DEMOS}
