# ruff: noqa: E501  (sentences shown to people)
"""What a person needs to see to judge an answer (ADR-050): the practice shop's own data and documents, the two
groups behind a number, what the number means, and what each agent step really opened.

Everything here is for the person's screen. None of it is ever sent to the AI, and nothing here changes a verdict.
"""

import json
import re
from datetime import date, timedelta

from ceteris.agent.tools import Company, ToolError
from ceteris.connectors.flags import FlagError, read_growthbook

SHOP_NAME = "Marigold Pantry"
PAGE = 25

ROLLOUT_WORDS = {
    "randomized": "A random split (A/B test)",
    "opt_in": "Customers turned it on themselves",
    "targeted": "The team chose certain customers",
    "staggered": "Some markets got it on a date",
    "unknown": "The notes don't say",
}


def source_of(doc_id: str) -> str:
    """Where an item would live in a real company. Here each is a file the author wrote."""
    if doc_id.startswith("flag:"):
        return "Feature flags"
    if doc_id.startswith("slack-"):
        return "Slack messages"
    if doc_id.startswith("dashboard-"):
        return "Dashboards"
    if re.match(r"(ENG-\d+|ticket-)", doc_id):
        return "Tickets"
    return "Notes and wiki"


def title_of(text: str, doc_id: str) -> str:
    first = next((x for x in text.splitlines() if x.strip()), doc_id)
    return first.lstrip("# ").strip()


def item(co: Company, doc_id: str) -> dict | None:
    """One document or flag, whole, exactly as the agent can read it (personal details masked)."""
    if doc_id.startswith("flag:"):
        try:
            text = read_growthbook(co.flags_text, doc_id.removeprefix("flag:")).doc.text
        except FlagError:
            return None
    elif doc_id in co.docs:
        text = co.docs[doc_id]
    else:
        return None
    return {
        "id": doc_id,
        "title": title_of(text, doc_id),
        "source": source_of(doc_id),
        "text": text,
    }


def items(co: Company) -> list[dict]:
    out = [item(co, d) for d in sorted(co.docs)]
    try:
        feats = json.loads(co.flags_text or "{}")
        out += [item(co, f"flag:{k}") for k in feats.get("features", feats)]
    except (ValueError, AttributeError):
        pass
    return [x for x in out if x]


def _tables(co: Company) -> dict[str, list[str]]:
    return {t: list(c) for t, c in co.db.tables().items() if not t.startswith("_")}


def overview(co: Company) -> dict:
    tables = _tables(co)
    desc: dict[str, dict[str, str]] = {}
    with co.db._connect() as con:
        if "_columns" in co.db.tables():
            for t, c, d in con.execute("select table_name, column_name, description from _columns"):
                desc.setdefault(t, {})[c] = d
        counts = {t: con.execute(f'select count(*) from "{t}"').fetchone()[0] for t in tables}
    metrics = [
        {"name": m.group(1), "meaning": m.group(2), "from": k}
        for k, text in co.docs.items()
        if k.startswith("dashboard-")
        for m in re.finditer(r"^- ([\w ]+): (.+)$", _section(text, "Metrics:"), flags=re.M)
    ]
    return {
        "name": SHOP_NAME,
        "tables": [
            {
                "name": t,
                "rows": counts[t],
                "columns": [{"name": c, "meaning": desc.get(t, {}).get(c, "")} for c in cols],
            }
            for t, cols in tables.items()
        ],
        "items": [{k: x[k] for k in ("id", "title", "source")} for x in items(co)],
        "metrics": metrics,
        "traps": traps(co),
    }


def _section(text: str, head: str) -> str:
    _, _, rest = text.partition(head)
    return rest.split("\n\n")[0]


def rows(co: Company, table: str, offset: int = 0, user: int | None = None) -> dict:
    """A page of rows, for the person's screen only."""
    tables = _tables(co)
    if table not in tables:
        raise ToolError("No such table.")
    where, params = "", []
    if user is not None and "user_id" in tables[table]:
        where, params = ' where "user_id" = ?', [user]
    with co.db._connect() as con:
        total = con.execute(f'select count(*) from "{table}"{where}', params).fetchone()[0]
        got = con.execute(
            f'select * from "{table}"{where} limit ? offset ?', [*params, PAGE, max(0, offset)]
        ).fetchall()
    return {
        "columns": tables[table],
        "rows": [list(r) for r in got],
        "total": total,
        "offset": max(0, offset),
        "page": PAGE,
    }


def traps(co: Company) -> list[dict]:
    """The quick comparison anyone could make, and why it isn't proof. Counted from the shop's tables; not what
    Ceteris answers. Empty when the folder isn't the practice shop."""
    need = {"users", "orders", "flag_exposures", "email_events"}
    if not need <= set(_tables(co)):
        return []
    with co.db._connect() as con:
        got = dict(
            (c, (after, before))
            for c, after, before in con.execute(
                "select u.country, sum(o.order_date >= f.d and o.order_date < date(f.d, '+28 days')), "
                "sum(o.order_date < f.d and o.order_date >= date(f.d, '-28 days')) from orders o "
                "join (select user_id, min(first_seen) d from flag_exposures where feature_key = 'smart_search' "
                "group by 1) f using (user_id) join users u using (user_id) group by 1"
            )
        )
        mail = con.execute(
            "with s as (select distinct user_id from email_events where event = 'sent' and campaign = 'winback_may'), "
            "o as (select user_id, sum(order_date >= '2026-05-18' and order_date < '2026-06-01') after, "
            "sum(order_date >= '2026-05-04' and order_date < '2026-05-18') before from orders group by 1) "
            "select s.user_id is not null, count(*), avg(coalesce(o.after, 0)), avg(coalesce(o.before, 0)) "
            "from users u left join s on s.user_id = u.user_id left join o on o.user_id = u.user_id group by 1 order by 1"
        ).fetchall()
    out = []
    pct = lambda a, b: f"{(a / b - 1) * 100:+.0f}%"  # noqa: E731
    if {"IN", "BR"} <= set(got) and all(b for _, b in got.values()):
        a, b = (sum(x[i] for x in got.values()) for i in (0, 1))
        out.append(
            {
                "key": "smart_search",
                "claim": f"“Orders {pct(a, b)} since smart search”",
                "says": "The Growth KPIs dashboard",
                "why": f"Split it by country: India {pct(*got['IN'])}, Brazil {pct(*got['BR'])}. India also got free shipping on the same day. The dashboard can't tell the two apart.",
                "question": "Did smart search increase orders per customer?",
            }
        )
    if len(mail) == 2:
        (_, _, no_a, no_b), (_, _, yes_a, yes_b) = mail
        out.append(
            {
                "key": "winback",
                "claim": f"“Emailed customers ordered less: {yes_a:.2f} orders each, against {no_a:.2f}”",
                "says": "A quick count of the two weeks after the email",
                "why": f"They already ordered less before it ({yes_b:.2f} against {no_b:.2f}). The team emailed the customers most likely to leave.",
                "question": "Did the win-back email bring customers back?",
            }
        )
    out.append(
        {
            "key": "checkout",
            "claim": "“The new checkout was a 50/50 test, so just read the test”",
            "says": "The easy case, so you can check Ceteris against something simple",
            "why": "Customers were split at random. An A/B tool can answer this one too.",
            "question": "Did the checkout redesign increase the share of customers who order within 4 weeks?",
        }
    )
    return out


# ----- the number, spelled out -----
def _nice(d: date) -> str:
    return f"{d.day} {d:%B %Y}"


def definition(spec) -> str:
    """What was counted, per customer, between which dates. Built from the compiled request."""
    req = (spec.table_request or {}) if spec is not None else {}
    m = req.get("outcome") or {}
    w = m.get("window") or {}
    try:
        start, end = date.fromisoformat(w["start"]), date.fromisoformat(w["end"])
    except (KeyError, TypeError, ValueError):
        return ""
    noun = str(m.get("table", "")).replace("_", " ")
    one = noun[:-1] if noun.endswith("s") else noun
    unit = _unit(req)
    span = f"from {_nice(start)} to {_nice(end - timedelta(days=1))} ({(end - start).days} days)"
    head = {
        "any": f"The share of {unit}s with at least one row in {noun}",
        "count": f"The number of {noun} per {unit}",
        "sum": f"The total {str(m.get('value_column', '')).replace('_', ' ')} of {noun} per {unit}",
    }.get(m.get("kind"))
    if head is None:
        return ""
    if m.get("kind") == "any":
        head = f"The share of {unit}s with at least one {one}"
    extra = " Only some rows count: " + "; ".join(
        f"{f['column']} {f['op']} {f['value']}" for f in m.get("where") or []
    ) if m.get("where") else ""  # fmt: skip
    return f"{head}, {span}.{extra}"


def _unit(req: dict) -> str:
    from ceteris.plan import unit_label

    u = unit_label(req.get("unit_column") or "customer")
    return "customer" if u == "user" else u


def company_definition(ws, spec) -> dict | None:
    """The company's own words for the metric, only if the run opened the page that has them."""
    kind = ((spec.table_request or {}).get("outcome") or {}).get("kind") if spec else None
    for doc_id, text in (ws.read_texts if ws else {}).items():
        if not doc_id.startswith("dashboard-"):
            continue
        for m in re.finditer(r"^- ([\w ]+): (.+)$", _section(text, "Metrics:"), flags=re.M):
            words = m.group(2).lower()
            hit = (kind == "any" and words.startswith("share of")) or (
                kind == "count" and words.startswith("number of orders")
            )
            if hit:
                return {"text": m.group(2), "source": doc_id}
    return None


def groups(ws, spec, estimate) -> dict | None:
    """The two groups behind a shown number: how many customers, and the plain average in each. Only for an
    answer: a refusal never shows figures that look like one."""
    df = ws.tables.get(ws.spec_table) if ws else None
    if df is None or spec is None or estimate is None or spec.outcome not in df:
        return None
    t = df[spec.treatment]
    on = t == t.max()
    y = df[spec.outcome].astype(float)
    binary = set(y.dropna().unique()) <= {0.0, 1.0}
    before = df[spec.baseline].astype(float) if spec.baseline and spec.baseline in df else None

    def arm(mask, label):
        return {
            "label": label,
            "n": int(mask.sum()),
            "mean": float(y[mask].mean()),
            "total": float(y[mask].sum()),
            "before": float(before[mask].mean()) if before is not None and not binary else None,
        }

    random = spec.rollout_type == "randomized"
    n_on = int(on.sum())
    lo, hi = sorted((estimate.ci_low * n_on, estimate.ci_high * n_on))
    noun = str(((spec.table_request or {}).get("outcome") or {}).get("table", "") or "").replace(
        "_", " "
    )
    kind = ((spec.table_request or {}).get("outcome") or {}).get("kind")
    return {
        "binary": binary,
        "unit": _unit(spec.table_request or {}),
        "got": arm(on, "Got it"),
        "not": arm(~on, "Didn't get it"),
        "raw_gap": float(y[on].mean() - y[~on].mean()),
        "effect": float(estimate.value),
        "low": float(estimate.ci_low),
        "high": float(estimate.ci_high),
        "random": random,
        "extra": float(estimate.value * n_on),
        "extra_low": float(lo),
        "extra_high": float(hi),
        "noun": noun if kind in ("any", "count") else "",
    }


def plain_headline(g: dict, what: str, days: int | None) -> str:
    """'About 3 more of every 100 customers ordered within 28 days because of the checkout redesign.'"""
    by = g["effect"]
    sure = not (g["low"] <= 0 <= g["high"])
    if not sure:
        return f"No clear change from {what}. It may have helped, hurt or done nothing."
    span = f" within {days} days" if days else ""
    who = f"{g['unit']}s"
    more = "more" if by > 0 else "fewer"
    if not g["random"]:
        who = f"{who} who got it"
    if g["binary"]:
        n = abs(by) * 100
        shown = f"{n:.0f}" if n >= 1.5 else f"{n:.1f}"
        verb = {"orders": "ordered"}.get(g["noun"], f"had {g['noun']}" if g["noun"] else "did it")
        return f"{_up(what)}: about {shown} {more} of every 100 {who} {verb}{span}."
    if g["noun"]:
        return (
            f"{_up(what)}: about {abs(by) * 100:.0f} {more} {g['noun']} for every 100 {who}{span}."
        )
    return ""


def _up(s: str) -> str:
    return s[:1].upper() + s[1:]


# ----- what each step really did -----
def step_detail(step, co: Company) -> dict:
    """What the agent asked for and what came back, in pieces a page can show. Built from the recorded step."""
    try:
        a = json.loads(step.args_json or "{}")
        a = a if isinstance(a, dict) else {}
    except ValueError:
        a = {}
    obs = step.observation or ""
    d: dict = {"failed": obs.startswith("Error")}
    if step.tool == "search_docs":
        d["query"] = str(a.get("query", ""))
        ids = [x for x in re.findall(r"^- (\S+): ", obs, flags=re.M) if x in co.docs]
        d["hits"] = [
            {"id": x, "title": title_of(co.docs[x], x), "source": source_of(x)} for x in ids
        ]
        d["searched"] = len(co.docs)
    elif step.tool in ("read_doc", "read_flag"):
        doc_id = (
            f"flag:{a.get('feature', '')}"
            if step.tool == "read_flag"
            else str(a.get("doc_id", "")).removesuffix(".md")
        )
        d["item"] = item(co, doc_id)
    elif step.tool == "found_launch":
        d |= {k: str(a.get(k, "")) for k in ("feature", "launch_date")}
        d["item"] = item(co, str(a.get("source", "")).removesuffix(".md"))
    elif step.tool == "propose_rollout":
        kind = str(a.get("rollout_type", ""))
        m = re.match(r"Recorded rollout: (\w+)", obs)
        d["kind"] = ROLLOUT_WORDS.get(m.group(1) if m else kind, kind)
        d["quote"] = str(a.get("evidence_quote", ""))
        src = str(a.get("evidence_source", "")).removeprefix("doc:").removesuffix(".md")
        d["item"] = item(co, src)
        d["drivers"] = [str(x) for x in a.get("drivers") or [] if str(x) != "random"]
    elif step.tool == "propose_table":
        req = a.get("request") if isinstance(a.get("request"), dict) else a
        m = re.search(
            r"Stored '\w+': ([\d,]+) rows.*\. ([\d,]+) got the change and ([\d,]+) didn't",
            obs,
            flags=re.S,
        )
        if m:
            d |= {"rows": m.group(1), "got": m.group(2), "not": m.group(3)}
        out = req.get("outcome") if isinstance(req.get("outcome"), dict) else {}
        ex = req.get("exposure") if isinstance(req.get("exposure"), dict) else {}
        d |= {
            "people": str(req.get("unit_table", "")),
            "who_from": str(ex.get("table", "")),
            "what_from": str(out.get("table", "")),
        }
        if d["failed"]:
            d["why"] = obs.removeprefix("Error: ")[:300]
    elif step.tool in ("describe_table", "list_tables", "search_logs"):
        d["table"] = str(a.get("table", ""))
        d["query"] = str(a.get("pattern", ""))
        d["text"] = obs[:1500]
    return d


__all__ = ["SHOP_NAME", "overview", "rows", "item", "items", "groups", "definition", "step_detail"]
