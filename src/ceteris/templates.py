"""Use-case templates (ADR-020): what a common product question needs before Ceteris can answer it.

Each template states the unit, the usual outcome and window, the usual confounders, the minimum
columns, and the columns that must NOT be adjusted for (post-change ones that are part of how the
effect happens). The readiness report (ADR-019) checks a table against the chosen template.

Column matching is by name hints (lower-case substrings). It is a prompt for the person, not a
guarantee: a column called `opens_before` would match "open" and be flagged for a look.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
import pandas as pd

from ceteris.readiness import Readiness


@dataclass(frozen=True)
class Need:
    what: str
    hints: tuple[str, ...]

    def matches(self, columns: Sequence[str]) -> list[str]:
        return [c for c in columns if any(h in c.lower() for h in self.hints)]


@dataclass(frozen=True)
class Template:
    key: str
    name: str
    example_question: str
    unit: str
    outcome: str
    window: str
    confounders: tuple[str, ...]
    minimum: tuple[Need, ...]
    do_not_adjust: tuple[Need, ...]
    note: str = ""

    def check(self, r: Readiness, columns: Sequence[str], covariates: Sequence[str]) -> None:
        """Add this template's items to a readiness report."""
        missing = [n.what for n in self.minimum if not n.matches(columns)]
        if missing:
            r.add(
                f"Template '{self.key}': minimum columns",
                "warn",
                "No column looks like: " + "; ".join(missing) + ". If it exists under another "
                "name, fine; if not, export it (see `ceteris templates " + self.key + "`).",
            )
        else:
            r.add(
                f"Template '{self.key}': minimum columns",
                "ok",
                "A column matches each minimum need: "
                + "; ".join(
                    f"{n.what} ({', '.join(n.matches(columns)[:3])})" for n in self.minimum
                ),
            )
        ticked = [c for n in self.do_not_adjust for c in n.matches(covariates)]
        if ticked:
            r.add(
                f"Template '{self.key}': columns that must not be adjusted for",
                "problem",
                f"Ticked as traits but look like things the change affects: "
                f"{', '.join(dict.fromkeys(ticked))}. Adjusting for them removes part of the "
                "effect (or adds bias). Untick them unless they were measured before the change.",
            )
        else:
            present = [c for n in self.do_not_adjust for c in n.matches(columns)]
            text = "None of the ticked traits look like post-change columns."
            if present:
                text += f" Correctly left out: {', '.join(dict.fromkeys(present))}."
            r.add(f"Template '{self.key}': columns that must not be adjusted for", "ok", text)

    def lines(self) -> list[str]:
        out = [
            f"## {self.name} (`{self.key}`)",
            "",
            f'Example question: "{self.example_question}"',
            "",
            f"- **Unit:** {self.unit}",
            f"- **Usual outcome:** {self.outcome}",
            f"- **Window:** {self.window}",
            "- **Typical confounders** (measure them before the change and tick them):",
            *[f"  - {c}" for c in self.confounders],
            "- **Minimum columns:**",
            *[f"  - {n.what}" for n in self.minimum],
            "- **Do NOT adjust for** (they happen after the change and are part of how it works):",
            *[f"  - {n.what}" for n in self.do_not_adjust],
        ]
        if self.note:
            out += [f"- **Note:** {self.note}"]
        return out


TREATMENT = Need(
    "who got the change (one column, 2 values)",
    ("treat", "variant", "group", "got_", "arm", "new_", "_v2", "exposed"),
)

TEMPLATES: dict[str, Template] = {
    t.key: t
    for t in (
        Template(
            key="onboarding",
            name="New onboarding → retention",
            example_question="Did the new onboarding flow improve 30-day retention?",
            unit="a new user (one row per signup)",
            outcome="retained: active on day 28-30 after signup (1/0); or days active in month 1",
            window="from signup to day 30; only users who signed up early enough to be observed",
            confounders=(
                "signup date or cohort week (launches often coincide with seasonal traffic)",
                "acquisition channel (paid, organic, referral)",
                "platform and country",
                "plan or trial type at signup",
                "pre-signup intent, e.g. visits before signing up",
            ),
            minimum=(
                TREATMENT,
                Need("the retention outcome", ("retain", "active", "churn", "d30", "day30")),
                Need("signup date or cohort", ("signup", "cohort", "created", "joined")),
                Need(
                    "at least one trait known at signup (channel, platform, country)",
                    ("channel", "platform", "country", "source", "device"),
                ),
            ),
            do_not_adjust=(
                Need(
                    "onboarding completion or steps finished",
                    ("complet", "steps", "finished", "tutorial"),
                ),
                Need(
                    "activity in the first days after signup (day-1 sessions, first-week actions)",
                    ("d1_", "day1", "first_week", "week1", "sessions_after"),
                ),
            ),
            note=(
                "If the new flow was shown to everyone from a date, it's a dated launch: give a "
                "before-launch cohort and use the 'launched on a date' path."
            ),
        ),
        Template(
            key="pricing",
            name="Pricing or paywall change → conversion",
            example_question="Did the new paywall increase trial-to-paid conversion?",
            unit="a visitor or trial user who reached the paywall (one row each)",
            outcome="converted: became a paying customer within the window (1/0); revenue as a "
            "second question",
            window="14 or 30 days from first seeing the paywall",
            confounders=(
                "country or currency (prices are often changed by region)",
                "traffic source and device",
                "plan viewed",
                "engagement before reaching the paywall (sessions, features used)",
                "date first seen (promotions and seasonality)",
            ),
            minimum=(
                TREATMENT,
                Need("the conversion outcome", ("convert", "paid", "purchase", "subscribed")),
                Need("country or region", ("country", "region", "geo", "currency", "market")),
                Need(
                    "engagement before the paywall",
                    ("sessions_before", "pre_", "prior", "before", "tenure"),
                ),
            ),
            do_not_adjust=(
                Need(
                    "checkout or trial steps after the paywall",
                    ("checkout", "trial_start", "started_trial", "cart"),
                ),
                Need(
                    "paywall views or discount use after the change",
                    ("paywall_views", "discount", "coupon", "promo_used"),
                ),
            ),
            note=(
                "A price shown only in some countries is a targeted rollout: country must be a "
                "column, or the answer is a refusal."
            ),
        ),
        Template(
            key="campaign",
            name="Email or push campaign → visits or purchases",
            example_question="Did the spring email campaign increase site visits?",
            unit="a customer in the send list (one row each, including those not sent)",
            outcome="visited (1/0) or purchased (1/0, or spend) within the window",
            window="7 to 14 days after the send",
            confounders=(
                "recency: time since last purchase or visit",
                "frequency and past spend",
                "engagement with earlier campaigns (before this send)",
                "acquisition channel, region",
            ),
            minimum=(
                TREATMENT,
                Need("the visit or purchase outcome", ("visit", "purchase", "conversion", "spend")),
                Need(
                    "recency or past purchase behaviour",
                    ("recency", "last_", "history", "frequency", "past", "spend_before"),
                ),
            ),
            do_not_adjust=(
                Need(
                    "opens, clicks, unsubscribes of THIS campaign",
                    ("open", "click", "unsub", "bounce", "deliver"),
                ),
            ),
            note=(
                "Opens and clicks only exist for people who got the message, and they are how the "
                "effect happens. Adjusting for them compares clickers to non-clickers, not the "
                "campaign to no campaign."
            ),
        ),
    )
}


def get(key: str) -> Template:
    if key not in TEMPLATES:
        raise KeyError(f"no template '{key}'; choose one of {', '.join(TEMPLATES)}")
    return TEMPLATES[key]


# ---------- example tables with a known true effect ----------


def _sig(x):
    return 1 / (1 + np.exp(-x))


def synthetic_onboarding(n: int = 6000, seed: int = 20) -> tuple[pd.DataFrame, float]:
    """SYNTHETIC. New onboarding shown mostly to iOS and paid-channel signups (targeted).

    Truth is the average of P(retained | new) - P(retained | old) over these users (exact, not
    estimated). `completed_onboarding` happens after the change and carries part of the effect."""
    rng = np.random.default_rng(seed)
    platform = rng.choice(["ios", "android", "web"], n, p=[0.4, 0.35, 0.25])
    channel = rng.choice(["paid", "organic", "referral"], n, p=[0.4, 0.45, 0.15])
    pre_visits = rng.poisson(2, n)
    week = rng.integers(1, 13, n)
    base = -0.9 + 0.35 * (platform == "ios") + 0.25 * (channel == "referral") + 0.15 * pre_visits
    t = rng.binomial(1, _sig(-0.6 + 1.2 * (platform == "ios") + 0.8 * (channel == "paid")))
    complete_p0, complete_p1 = _sig(base + 0.2), _sig(base + 1.0)
    completed = rng.binomial(1, np.where(t == 1, complete_p1, complete_p0))

    # Retention depends on completing onboarding (the mechanism) plus the traits.
    def p_ret(c):
        return _sig(-1.2 + 0.6 * base + 0.9 * c)

    p0 = complete_p0 * p_ret(1) + (1 - complete_p0) * p_ret(0)
    p1 = complete_p1 * p_ret(1) + (1 - complete_p1) * p_ret(0)
    retained = rng.binomial(1, p_ret(completed))
    df = pd.DataFrame(
        {
            "user_id": np.arange(n),
            "signup_week": week,
            "platform": platform,
            "acquisition_channel": channel,
            "pre_signup_visits": pre_visits,
            "new_onboarding": t,
            "completed_onboarding": completed,
            "retained_d30": retained,
        }
    )
    return df, float(np.mean(p1 - p0))


def synthetic_pricing(n: int = 6000, seed: int = 21) -> tuple[pd.DataFrame, float]:
    """SYNTHETIC. New paywall shown in some countries first (targeted by country).

    `started_checkout` happens after the paywall and carries the effect."""
    rng = np.random.default_rng(seed)
    country = rng.choice(["US", "IN", "BR", "DE"], n, p=[0.35, 0.3, 0.2, 0.15])
    device = rng.choice(["mobile", "desktop"], n, p=[0.6, 0.4])
    sessions_before = rng.poisson(3, n)
    t = rng.binomial(1, np.select([country == "US", country == "DE"], [0.75, 0.6], 0.25))
    base = -2.2 + 0.8 * (country == "US") + 0.5 * (country == "DE") + 0.12 * sessions_before
    base = base + 0.3 * (device == "desktop")
    p_ck0, p_ck1 = _sig(base + 0.8), _sig(base + 1.3)
    checkout = rng.binomial(1, np.where(t == 1, p_ck1, p_ck0))
    p_conv_ck = 0.45
    p0, p1 = p_ck0 * p_conv_ck, p_ck1 * p_conv_ck
    converted = checkout * rng.binomial(1, p_conv_ck, n)
    df = pd.DataFrame(
        {
            "visitor_id": np.arange(n),
            "country": country,
            "device": device,
            "sessions_before_paywall": sessions_before,
            "new_paywall": t,
            "started_checkout": checkout,
            "converted_paid": converted,
        }
    )
    return df, float(np.mean(p1 - p0))


def hillstrom_campaign() -> tuple[pd.DataFrame, float]:
    """REAL randomised data: Hillstrom (2008) women's e-mail vs no e-mail, outcome visit within 2
    weeks. Truth is the full experiment's difference in visit rates. Built from the cached download
    (`ceteris.datasets.fetch`); not committed, because the source shows no licence."""
    from ceteris.datasets import hillstrom

    df, ate = hillstrom.load()
    out = df.rename(columns={"treatment": "got_email"}).copy()
    out.insert(0, "customer_id", np.arange(len(out)))
    return out, ate


EXAMPLES = {
    "onboarding": (synthetic_onboarding, "synthetic"),
    "pricing": (synthetic_pricing, "synthetic"),
    "campaign": (hillstrom_campaign, "real randomised experiment (Hillstrom 2008)"),
}
