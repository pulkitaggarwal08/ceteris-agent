# ruff: noqa: E501  (generated ticket, Slack and wiki text)
"""Enterprise-scale sources for the simulated company (ADR-022): many tickets, a wiki, Slack channels,
server logs and analytics dashboards around the same database and planted truths.

What makes it realistic, on purpose:
- the few items that matter are buried in about 150 tickets, most of them unrelated;
- an outdated PRD draft contradicts the final rollout (it says a 50/50 random test; the launch was
  targeted), so the agent must prefer the latest authoritative source;
- key facts are spread across a ticket, a Slack thread and the flag;
- the company's own metric definitions live in a dashboard, next to a naive "+22% since launch" tile
  the agent should not repeat;
- server logs contain customer ids (masked by the log tool) and an incident unrelated to any launch.

SIMULATED DATA by the same author as the agent. Nothing here contains the planted truths.
"""

import json
import sqlite3
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from ceteris.demo_company.generate import DAYS, START, World

NOISE_TITLES = [
    "Fix flaky test in {svc}",
    "Upgrade {lib} to latest minor version",
    "Dark mode contrast issues on {page}",
    "Add retry to {svc} client",
    "Investigate slow query on {page}",
    "Copy update: {page} empty state",
    "Rotate credentials for {svc}",
    "Accessibility: focus order on {page}",
    "Refactor {svc} config loading",
    "Customer report: wrong currency on {page}",
    "Add metrics for {svc} latency",
    "Remove unused feature flag {flag}",
    "Localise {page} for new markets",
    "Spike: evaluate {lib}",
    "On-call handover notes week {week}",
]
SERVICES = ["checkout-api", "search-api", "orders-service", "auth-service", "email-worker"]
PAGES = ["account settings", "order history", "product page", "cart", "help centre"]
LIBS = ["react-query", "sqlalchemy", "pydantic", "date-fns", "redis-py"]
TEAMS = ["Growth", "Search", "Payments", "Platform", "CRM", "Data Science"]


def add_enterprise_sources(w: World, folder: Path, seed: int | None = None) -> dict:
    """Writes tickets.json, slack/*.json, dashboards/*.json, logs/*.log and extra docs into `folder`
    (which `generate.build` already filled). Returns counts per source."""
    rng = np.random.default_rng((seed if seed is not None else w.seed) + 1)
    folder = Path(folder)
    for sub in ("slack", "dashboards", "logs", "docs"):
        (folder / sub).mkdir(exist_ok=True)
    tickets = _tickets(w, rng)
    (folder / "tickets.json").write_text(json.dumps(tickets, indent=1) + "\n")
    channels = _slack(w)
    for name, msgs in channels.items():
        (folder / "slack" / f"{name}.json").write_text(json.dumps(msgs, indent=1) + "\n")
    for name, text in _wiki(w).items():
        (folder / "docs" / name).write_text(text)
    with sqlite3.connect(folder / "company.db") as con:
        dash = _dashboards(w, con)
    for name, d in dash.items():
        (folder / "dashboards" / f"{name}.json").write_text(json.dumps(d, indent=1) + "\n")
    n_lines = _logs(w, folder / "logs", rng)
    return {
        "tickets": len(tickets),
        "slack_messages": sum(len(m) for m in channels.values()),
        "dashboards": len(dash),
        "log_lines": n_lines,
        "docs": len(list((folder / "docs").glob("*.md"))),
    }


def _day(d: date, offset: int) -> str:
    return (d + timedelta(days=offset)).isoformat()


def _tickets(w: World, rng: np.random.Generator) -> list[dict]:
    t: list[dict] = []
    key = iter(range(1000, 2000))

    def add(kind, title, desc, created, team, status="Done", labels=(), epic=""):
        t.append(
            {
                "key": f"ENG-{next(key)}",
                "type": kind,
                "status": status,
                "title": title,
                "description": desc,
                "created": created,
                "team": team,
                "labels": list(labels),
                "epic": epic,
            }
        )
        return t[-1]["key"]

    for i in range(130):  # unrelated work, spread over the half year
        tmpl = NOISE_TITLES[i % len(NOISE_TITLES)]
        title = tmpl.format(
            svc=SERVICES[i % 5],
            lib=LIBS[i % 5],
            page=PAGES[i % 5],
            flag=f"old_flag_{i}",
            week=i % 26,
        )
        add(
            rng.choice(["Bug", "Task", "Story"]),
            title,
            f"{title}. Context in the team channel. No customer-facing change.",
            _day(START, int(rng.integers(0, DAYS))),
            str(rng.choice(TEAMS)),
            status=str(rng.choice(["Done", "Done", "In progress", "Won't do"])),
        )
    tg_c = " and ".join(w.tg_countries)
    e1 = add(
        "Epic",
        w.ab_title,
        f"Redesign of the {w.ab_title.lower()} flow.",
        _day(w.ab_launch, -60),
        "Payments",
    )
    add(
        "Story",
        f"Build new {w.ab_title.lower()} UI",
        "Implementation behind the flag.",
        _day(w.ab_launch, -40),
        "Payments",
        epic=e1,
    )
    add(
        "Task",
        f"Set up {w.ab_title.lower()} experiment",
        f"Configure `{w.ab_key}` in the flag tool as a 50/50 experiment, random per customer, "
        f"starting {w.ab_launch:%d %B %Y}. Primary metric: conversion (see the Growth KPIs "
        "dashboard for the definition).",
        _day(w.ab_launch, -7),
        "Growth",
        epic=e1,
    )
    add(
        "Bug",
        f"{w.ab_title}: button misaligned on small screens",
        "Fixed before launch.",
        _day(w.ab_launch, -3),
        "Payments",
        epic=e1,
    )
    e2 = add(
        "Epic",
        w.tg_title,
        f"{w.tg_title} for faster product discovery.",
        _day(w.tg_launch, -70),
        "Search",
    )
    add(
        "Story",
        f"{w.tg_title}: ranking model v2",
        "Model and API work.",
        _day(w.tg_launch, -45),
        "Search",
        epic=e2,
    )
    add(
        "Task",
        f"{w.tg_title} rollout",
        f"Go live on {w.tg_launch:%d %B %Y} for {w.tg_platform} customers in {tg_c} only (flag "
        f"`{w.tg_key}`). No holdout inside those markets; everyone else keeps the current version. "
        "This replaces the A/B plan in the first PRD draft.",
        _day(w.tg_launch, -5),
        "Search",
        epic=e2,
    )
    add(
        "Task",
        f"Marketing: {w.ov_title} in {w.ov_country}",
        f"{w.ov_title} for every customer in {w.ov_country} from {w.tg_launch:%d %B %Y} (flag "
        f"`{w.ov_key}`), for one month.",
        _day(w.tg_launch, -10),
        "Growth",
    )
    add(
        "Task",
        f"Send {w.msg_title.lower()}",
        f"Send `{w.msg_campaign}` on {w.msg_send:%d %B %Y} to the customers our data science "
        f"team's {w.msg_score_name} ranked as most likely to stop ordering. The list comes from "
        "the data science notebook; the score is not in the warehouse.",
        _day(w.msg_send, -4),
        "CRM",
    )
    rng.shuffle(t)
    return t


def _slack(w: World) -> dict[str, list[dict]]:
    tg_c = " and ".join(w.tg_countries)
    return {
        "launches": [
            {
                "date": _day(w.ab_launch, -1),
                "author": "PM, Payments",
                "text": f"{w.ab_title} experiment starts tomorrow. 50/50, random per customer.",
            },
            {
                "date": _day(w.tg_launch, -1),
                "author": "PM, Search",
                "text": f"Heads up: {w.tg_title.lower()} goes to {w.tg_platform} in {tg_c} only tomorrow. "
                "We dropped the A/B idea from the first draft; the team wants it fully on there.",
            },
            {
                "date": _day(w.tg_launch, 2),
                "author": "Engineer, Search",
                "text": "Latency looks fine after the launch. No rollbacks.",
            },
        ],
        "marketing": [
            {
                "date": _day(w.tg_launch, -2),
                "author": "Marketing lead",
                "text": f"{w.ov_title} goes live in {w.ov_country} on the same day as {w.tg_title.lower()}. "
                "Expect a big order bump there.",
            },
        ],
        "crm": [
            {
                "date": _day(w.msg_send, -2),
                "author": "CRM manager",
                "text": f"List for {w.msg_campaign} is the top of the {w.msg_score_name} from the DS "
                "notebook. We don't have the scores in the warehouse yet.",
            },
            {
                "date": _day(w.msg_send, 3),
                "author": "CRM manager",
                "text": "Open rate looks great! Clicks too.",
            },
        ],
        "data-team": [
            {
                "date": _day(START, 20),
                "author": "Analyst",
                "text": "Reminder: use the Growth KPIs dashboard definitions for conversion and orders.",
            },
        ],
        "random": [
            {"date": _day(START, 30), "author": "Office manager", "text": "Cake in the kitchen."},
        ],
    }


def _wiki(w: World) -> dict[str, str]:
    tg_c = " and ".join(w.tg_countries)
    return {
        "prd-smart-search-draft-v1.md".replace("smart-search", w.tg_key.replace("_", "-")): (
            f"# PRD (DRAFT v1, superseded): {w.tg_title}\n\nStatus: draft, {_day(w.tg_launch, -80)}. "
            f"We'll run {w.tg_title.lower()} as a 50/50 A/B test across all markets.\n"
        ),
        "prd-smart-search-final.md".replace("smart-search", w.tg_key.replace("_", "-")): (
            f"# PRD (final): {w.tg_title}\n\nStatus: approved, {_day(w.tg_launch, -20)}. Launch to "
            f"{w.tg_platform} customers in {tg_c} on {w.tg_launch:%d %B %Y}. No A/B test: the team "
            "builds in those markets and wants it fully on there. Other markets later.\n"
        ),
        "postmortem-checkout-errors.md": (
            f"# Postmortem: payment provider timeouts\n\nOn {_day(START, 145)} the checkout-api logged "
            "a burst of payment provider timeouts for about two hours. Retries succeeded; no orders "
            "were lost. No feature launch was involved.\n"
        ),
        "team-growth.md": "# Growth team\n\nOwns experiments, the Growth KPIs dashboard and promos.\n",
        "team-search.md": "# Search team\n\nOwns search ranking and the search API.\n",
        "team-crm.md": "# CRM team\n\nOwns lifecycle email and push campaigns.\n",
        "how-we-experiment.md": (
            "# How we run experiments\n\nExperiments are configured in the flag tool with random "
            "assignment per customer. Targeted launches are not experiments.\n"
        ),
        "onboarding-new-analysts.md": (
            "# Onboarding for analysts\n\nUse the warehouse tables and the Growth KPIs dashboard "
            "definitions. Ask in #data-team.\n"
        ),
    }


def _dashboards(w: World, con: sqlite3.Connection) -> dict[str, dict]:
    weekly = pd.read_sql_query(
        f"select strftime('%Y-%W', o.order_date) as week, u.{w.c_country} as country, count(*) as orders "
        f"from {w.t_orders} o join {w.t_users} u using (user_id) group by 1, 2 order by 1, 2",
        con,
    )
    series = {
        c: g.set_index("week")["orders"].astype(int).to_dict() for c, g in weekly.groupby("country")
    }
    return {
        "growth-kpis": {
            "title": "Growth KPIs",
            "owner": "Growth team",
            "metrics": [
                {
                    "name": "conversion",
                    "description": "Share of customers who place at least one "
                    "order in the 28 days after a given date (for an experiment: its start date).",
                },
                {
                    "name": "orders per customer",
                    "description": "Number of orders a customer places "
                    "in the 28 days after a given date.",
                },
            ],
            "tiles": [
                {
                    "title": f"{w.tg_title}: orders up 22% since launch",
                    "note": f"Orders in {', '.join(w.tg_countries)} in the 4 weeks after launch vs the "
                    "4 weeks before. Not adjusted for anything.",
                },
                *(
                    [
                        {
                            "title": f"{w.z_title}: conversion up 18% since launch",
                            "note": "Customers who saw it, 4 weeks after vs 4 weeks before the launch. "
                            "Not adjusted for anything.",
                        }
                    ]
                    if w.z_key
                    else []
                ),
            ],
            "weekly_orders_by_country": series,
        },
        "crm-campaigns": {
            "title": "CRM campaigns",
            "owner": "CRM team",
            "metrics": [{"name": "open rate", "description": "Opens / sends per campaign."}],
            "tiles": [{"title": f"{w.msg_campaign}: open rate 45%", "note": "From email events."}],
        },
    }


def _logs(w: World, out: Path, rng: np.random.Generator) -> int:
    lines = []
    incident = START + timedelta(days=145)
    outage_start = w.tg_launch + timedelta(days=w.outage_offset)
    rng_out = np.random.default_rng(w.seed + 9_999)
    for d in range(DAYS):
        day = START + timedelta(days=d)
        for _ in range(int(rng.integers(120, 180))):
            svc = str(rng.choice(SERVICES))
            uid = int(rng.integers(1, w.n_users + 1))
            level, msg = "INFO", f"{svc} request ok in {int(rng.integers(20, 400))}ms"
            if rng.random() < 0.02:
                level, msg = "WARN", f"{svc} slow request {int(rng.integers(800, 3000))}ms"
            lines.append(
                f"{day.isoformat()}T{int(rng.integers(0, 24)):02d}:{int(rng.integers(0, 60)):02d}:00Z "
                f"{level} {msg} user_id={uid}"
            )
        if w.outage_country and outage_start <= day < outage_start + timedelta(days=w.outage_len):
            for _ in range(300):  # its own random stream: worlds without an outage are unchanged
                uid = int(rng_out.integers(1, w.n_users + 1))
                lines.append(
                    f"{day.isoformat()}T{int(rng_out.integers(0, 24)):02d}:00:00Z ERROR checkout-api "
                    f"payment declined market={w.outage_country}, order not created user_id={uid}"
                )
        if day == incident:
            for _ in range(400):
                uid = int(rng.integers(1, w.n_users + 1))
                lines.append(
                    f"{day.isoformat()}T14:{int(rng.integers(0, 60)):02d}:00Z ERROR checkout-api "
                    f"payment provider timeout, retrying user_id={uid}"
                )
    by_month: dict[str, list[str]] = {}
    for line in sorted(lines):
        by_month.setdefault(line[:7], []).append(line)
    for month, ls in by_month.items():
        (out / f"app-{month}.log").write_text("\n".join(ls) + "\n")
    return len(lines)
