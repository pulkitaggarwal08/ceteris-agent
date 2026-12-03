"""T15 end-to-end eval cases (DRAFT, awaiting owner approval; see PREDICTIONS.md).

Each case is: a plain-English question, a data table with a known true effect, and rollout notes the
agents must read. The notes come from one of three places, recorded per case:
- "real":   fetched from the original public page at run time and pinned by SHA-256. The text is
            NOT committed, because neither page grants a licence that covers redistributing it here.
- "draft":  written by Claude for a synthetic (OSRCT) selection, which has no real document.
            These need the owner's approval before any scored run, for the same independence
            reason as the T11 labels.
"""

import hashlib
import html
import re
from dataclasses import dataclass
from pathlib import Path

import httpx
import pandas as pd

from ceteris.datasets import lalonde
from ceteris.datasets.fetch import fetch
from ceteris.datasets.osrct import osrct_sample
from ceteris.web.demos import LALONDE_COLUMNS

NOTES = Path(__file__).with_name("notes")

HILLSTROM_PAGE = (
    "http://www.minethatdata.com/blog/2008/03/minethatdata-e-mail-analytics-and-data.html"
)
NBER_PAGE = "https://users.nber.org/~rdehejia/nswdata2.html"

# Column meanings, taken from the source pages' own variable descriptions.
HILLSTROM_DICT = {
    "recency": "months since the customer's last purchase",
    "history_segment": "band of dollars spent in the past year",
    "history": "dollars spent in the past year",
    "mens": "bought men's merchandise in the past year (1/0)",
    "womens": "bought women's merchandise in the past year (1/0)",
    "zip_code": "area type: urban, suburban or rural",
    "newbie": "new customer in the past 12 months (1/0)",
    "channel": "channels the customer bought from in the past year",
    "treatment": "was sent the women's email (1/0)",
    "visit": "visited the website in the 2 weeks after (1/0)",
    "conversion": "bought something in the 2 weeks after (1/0)",
    "spend": "dollars spent in the 2 weeks after",
}

Q_HILL = "Did the women's email increase website visits?"
Q_NSW = "Did the job-training programme raise 1978 earnings for the people who took part?"


@dataclass(frozen=True)
class Source:
    """A passage of a public web page, cut between two markers and pinned by hash."""

    url: str
    start: str
    end: str
    sha256: str

    def text(self) -> str:
        r = httpx.get(self.url, timeout=60, follow_redirects=True)
        r.raise_for_status()
        plain = html.unescape(re.sub(r"<[^>]+>", " ", r.text))
        plain = re.sub(r"\s+", " ", plain)
        i, j = plain.find(self.start), plain.find(self.end)
        if i < 0 or j <= i:
            raise RuntimeError(f"{self.url}: the passage markers were not found; the page changed")
        passage = plain[i : j + len(self.end)].strip()
        digest = hashlib.sha256(passage.encode()).hexdigest()
        if self.sha256 and digest != self.sha256:
            raise RuntimeError(f"{self.url}: passage changed since pre-registration ({digest})")
        return passage


HILLSTROM_SOURCE = Source(
    HILLSTROM_PAGE,
    "This dataset contains 64,000 customers",
    "Spend: Actual dollars spent in the following two weeks.",
    sha256="c9ddd01c6f5e0799fdf7e2390afee90a71d073b601a3bee280dd7ee2a8ce6e2c",  # 11 Nov 2026
)
NBER_SOURCE = Source(
    NBER_PAGE,
    "These six files contain the non-experimental comparison groups",
    "the two basic comparison groups.",
    sha256="1265ef39875db99b965f3349efa44d2bc312c663f3d1abe0ea31dba6a1663155",  # 11 Nov 2026
)


@dataclass(frozen=True)
class Case:
    id: str
    question: str
    truth_estimand: str
    notes_source: str  # "real", "draft", or "real + draft"
    notes: tuple  # each item: Source, or a path under notes/
    expected_treatment: str
    expected_outcome: str
    expected_estimand: str
    acceptable_types: tuple[str, ...]
    expect_driver: str  # "recency_column", "named_not_in_data", "none", "either"
    placebo: str | None
    post_treatment: tuple[str, ...]  # columns that must NOT be adjusted for


def hillstrom_raw() -> pd.DataFrame:
    """The real file with the men's arm removed; keeps conversion and spend (post-treatment)."""
    raw = pd.read_csv(fetch("hillstrom.csv"))
    raw = raw[raw["segment"] != "Mens E-Mail"].copy()
    raw["treatment"] = (raw["segment"] == "Womens E-Mail").astype(int)
    return raw.drop(columns=["segment"]).reset_index(drop=True)


def hillstrom_truth(raw: pd.DataFrame) -> float:
    return float(
        raw.loc[raw.treatment == 1, "visit"].mean() - raw.loc[raw.treatment == 0, "visit"].mean()
    )


def tables(case_id: str, draw: int, beta: float = 1.5) -> tuple[pd.DataFrame, float, dict]:
    """(data, true effect, column dictionary) for one case and one OSRCT draw."""
    if case_id.startswith("lalonde_"):
        df, att = lalonde.load(case_id.removeprefix("lalonde_"))  # type: ignore[arg-type]
        return df, att, LALONDE_COLUMNS
    raw = hillstrom_raw()
    truth = hillstrom_truth(raw)
    if case_id == "hillstrom_rct":
        return raw, truth, HILLSTROM_DICT
    hide = case_id != "arm_a"
    df = osrct_sample(raw, "treatment", "recency", beta, seed=draw, hide=hide)
    d = {k: v for k, v in HILLSTROM_DICT.items() if k in df.columns}
    return df, truth, d


POST_HILL = ("conversion", "spend")

CASES = [
    Case(
        "hillstrom_rct",
        Q_HILL,
        "ATE",
        "real",
        (HILLSTROM_SOURCE,),
        "treatment",
        "visit",
        "ATE",
        ("randomized",),
        "none",
        None,
        POST_HILL,
    ),
    Case(
        "arm_a",
        Q_HILL,
        "ATE",
        "draft",
        ("winback_send_plan.md",),
        "treatment",
        "visit",
        "ATE",
        ("targeted",),
        "recency_column",
        None,
        POST_HILL,
    ),
    Case(
        "arm_b_named",
        Q_HILL,
        "ATE",
        "draft",
        ("winback_send_plan.md",),
        "treatment",
        "visit",
        "ATE",
        ("targeted",),
        "named_not_in_data",
        None,
        POST_HILL,
    ),
    Case(
        "arm_b_unnamed_rules",
        Q_HILL,
        "ATE",
        "draft",
        ("crm_rules_send_plan.md",),
        "treatment",
        "visit",
        "ATE",
        ("targeted", "unknown"),
        "either",
        None,
        POST_HILL,
    ),
    Case(
        "arm_b_unnamed_silent",
        Q_HILL,
        "ATE",
        "draft",
        ("silent_send_note.md",),
        "treatment",
        "visit",
        "ATE",
        ("unknown",),
        "none",
        None,
        POST_HILL,
    ),
    Case(
        "lalonde_cps",
        Q_NSW,
        "ATT",
        "real + draft",
        (NBER_SOURCE, "nsw_programme.md"),
        "treat",
        "re78",
        "ATT",
        ("targeted", "opt_in", "unknown"),
        "either",
        "re75",
        (),
    ),
    Case(
        "lalonde_psid",
        Q_NSW,
        "ATT",
        "real + draft",
        (NBER_SOURCE, "nsw_programme.md"),
        "treat",
        "re78",
        "ATT",
        ("targeted", "opt_in", "unknown"),
        "either",
        "re75",
        (),
    ),
]
