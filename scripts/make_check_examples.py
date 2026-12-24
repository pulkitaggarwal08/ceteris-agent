"""The two made-up files behind "Try an example" on /check, and the effect planted in each.

uv run python scripts/make_check_examples.py
"""

from pathlib import Path

import numpy as np
import pandas as pd

SITE = Path(__file__).resolve().parents[1] / "src" / "ceteris" / "web" / "site"
PICKED_TRUTH = 5  # points added to every customer's chance of renewing
EVERYBODY_TRUTH = 10  # percent added to daily orders from the launch date


def picked(seed: int = 2, n: int = 5000) -> pd.DataFrame:
    """Renewal reminders, given mostly to customers on the bigger plans, who renew more anyway."""
    r = np.random.default_rng(seed)
    plan = r.choice(["free", "basic", "pro"], n, p=[0.55, 0.3, 0.15])
    visits = r.poisson(np.select([plan == "free", plan == "basic"], [2, 5], 9))
    got = r.random(n) < np.select([plan == "free", plan == "basic"], [0.12, 0.5], 0.8)
    base = 0.14 + 0.05 * (plan == "basic") + 0.13 * (plan == "pro") + 0.018 * np.minimum(visits, 12)
    renewed = r.random(n) < base + PICKED_TRUTH / 100 * got
    return pd.DataFrame(
        {
            "customer": [f"c{i:05d}" for i in range(n)],
            "got_reminders": np.where(got, "yes", "no"),
            "renewal": np.where(renewed, "yes", "no"),
            "plan": plan,
            "visits_before": visits,
            "signup_month": r.choice(["jan", "feb", "mar"], n),
        }
    )


def everybody(seed: int = 2) -> pd.DataFrame:
    """Daily orders at a growing shop, with a new checkout for everybody on 10 August."""
    r = np.random.default_rng(seed)
    d = pd.date_range("2026-01-05", "2026-09-13")
    week = np.array([1.05, 1.08, 1.06, 1.02, 1.0, 0.85, 0.82])[d.day_of_week]
    e = np.zeros(len(d))
    for i in range(1, len(d)):
        e[i] = 0.4 * e[i - 1] + r.normal(0, 0.05)
    growth = np.exp(0.012 * np.arange(len(d)) / 7 + e)
    launch = np.where(d >= "2026-08-10", 1 + EVERYBODY_TRUTH / 100, 1)
    orders = np.round(300 * week * growth * launch).astype(int)
    return pd.DataFrame({"day": d.strftime("%Y-%m-%d"), "orders": orders})


if __name__ == "__main__":
    picked().to_csv(SITE / "example-picked.csv", index=False)
    everybody().to_csv(SITE / "example-everybody.csv", index=False)
