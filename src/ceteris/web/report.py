# ruff: noqa: E501  (HTML)
"""The downloadable report: the same words as the page, as one HTML file any browser can open or print."""

from __future__ import annotations

import re
from datetime import date
from html import escape

STYLE = (
    "body{font:17px/1.6 system-ui,sans-serif;max-width:720px;margin:48px auto;padding:0 20px;color:#111}"
    "h1{font-size:34px;line-height:1.1}h2{font-size:21px;margin-top:36px}"
    ".small,footer{font-size:14px;color:#555}li{margin-bottom:8px}"
)


def _list(items: list[str]) -> str:
    return "<ul>" + "".join(f"<li>{x}</li>" for x in items) + "</ul>"


def page(o: dict, facts: list[str], method: str, technical: list[str]) -> str:
    """`o` is the answer the page shows. Everything in it may come from the visitor's file, so all of it is escaped."""

    def part(title: str, *body: str) -> str:
        body = tuple(x for x in body if x)
        return f"<h2>{escape(title)}</h2>" + "".join(body) if body else ""

    def para(text: str) -> str:
        return f"<p>{escape(text)}</p>" if text else ""

    def items(xs: list[str]) -> str:
        return _list([escape(x) for x in xs]) if xs else ""

    checks = _list([f"<b>{escape(c['question'])}</b> {escape(c['plain'])}" for c in o["checks"]])
    plain = o.get("plain_comparison")
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f"<title>{escape(o['headline'])}</title><style>{STYLE}</style></head><body>"
        f"<h1>{escape(o['headline'])}</h1>"
        + para(" ".join(x for x in (o.get("why") or o.get("range", ""), o.get("who", "")) if x))
        + para(f"Just comparing the two groups would have said {plain}." if plain else "")
        + part("Before you rely on it", para(o.get("rests_on", "")), para(o.get("doubts", "")))
        + part("What you can still say", items(o.get("can_say", [])))
        + part("What would settle it", items(o.get("settle", [])))
        + part("How Ceteris tried to break this answer", checks if o["checks"] else "")
        + part("What was compared", items([*facts, *o.get("notes", [])]))
        + part("For a statistician", para(method), items(technical))
        + f"<footer><p>Made with Ceteris on {date.today():%-d %B %Y}.</p></footer></body></html>"
    )


def technical_lines(markdown: str) -> list[str]:
    """The raw figure behind each check, from the pipeline's own report."""
    out = []
    for m in re.finditer(r"^- \*\*(.+?)\*\* .*?`(.+)`\s*$", markdown, flags=re.M):
        out.append(f"{m.group(1)} {m.group(2)}")
    return out
