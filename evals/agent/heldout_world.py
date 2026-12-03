"""Held-out simulated company for the agent eval (ADR-021). Different table, column, feature, market
and campaign names, dates and effect sizes from the development world. It is only built and run
after the agent prompt is frozen and the predictions in PREREGISTRATION.md are committed.

Not renamed (generator limits, stated honestly): the order, exposure and message tables' own
column names (order_date, amount, feature_key, variation, first_seen, campaign, event, event_date,
signup_date).
"""

from datetime import date

from ceteris.demo_company.generate import World

HELDOUT = World(
    name="heldout",
    seed=7_202,
    n_users=24_000,
    t_users="customers",
    t_orders="purchases",
    t_exposures="experiment_assignments",
    t_messages="push_events",
    c_country="market",
    c_platform="device",
    c_plan="tier",
    c_channel="source",
    countries=("MX", "NG", "FR", "JP", "CA"),
    platforms=("ios", "android", "desktop"),
    plans=("basic", "plus"),
    channels=("social", "search", "partner"),
    ab_key="one_tap_reorder",
    ab_title="One-tap reorder",
    ab_launch=date(2026, 4, 20),
    ab_lift=0.08,
    tg_key="loyalty_points",
    tg_title="Loyalty points",
    tg_launch=date(2026, 3, 16),
    tg_platform="ios",
    tg_countries=("MX", "FR"),
    tg_lift=0.2,
    ov_key="spring_sale_mx",
    ov_title="Spring sale",
    ov_country="MX",
    ov_lift=0.45,
    msg_campaign="reactivation_push_jun",
    msg_title="Reactivation push",
    msg_send=date(2026, 6, 1),
    msg_lift=0.35,
    msg_score_name="lifetime-value forecast",
    effects={
        "market": {"MX": -0.25, "NG": -0.45, "FR": 0.15, "JP": 0.35, "CA": 0.2},
        "device": {"ios": 0.3, "android": -0.15, "desktop": 0.05},
        "tier": {"plus": 0.45},
        "source": {"partner": 0.25, "social": -0.15},
    },
)
