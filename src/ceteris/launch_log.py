# ruff: noqa: E501  (user-facing sentences)
"""The launch log (launch roadmap P4.2, section 5.4, ADR-037): every review and plan, saved as a plain file.

`<workspace>/reviews/<id>.json` holds {id, created, kind: "review"|"plan", question, verdict_label, headline,
rests_on, spec, problems, overlaps, markdown, trace_file, model, edited_by_person}, plus the view or plan the
page drew. No database. `export_html` writes one self-contained page to share: inline CSS, no scripts, every
value escaped.
"""

from __future__ import annotations

import html
import json
import re
import time
import uuid
from datetime import datetime
from pathlib import Path

ID = re.compile(r"^\d{8}-\d{6}-[0-9a-f]{6}$")
FIELDS = ("question", "verdict_label", "headline", "rests_on", "spec", "problems", "overlaps",
          "markdown", "trace_file", "model", "edited_by_person", "view", "plan", "request", "simulated")  # fmt: skip
MAX_KEEP = 2000  # the list shows the newest; older files stay on disk


def _dir(folder: Path) -> Path:
    return Path(folder) / "reviews"


def save(folder: Path, kind: str, **fields) -> str:
    now = datetime.now()
    rid = f"{now:%Y%m%d-%H%M%S}-{uuid.uuid4().hex[:6]}"
    rec = {"id": rid, "created": now.isoformat(timespec="seconds"), "kind": kind}
    rec["created_ns"] = time.time_ns()  # the list's order; ids share a second
    rec |= {k: fields.get(k) for k in FIELDS}
    rec["edited_by_person"] = bool(fields.get("edited_by_person"))
    d = _dir(folder)
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{rid}.json").write_text(json.dumps(rec, indent=1, default=str))
    return rid


def get(folder: Path, rid: str) -> dict | None:
    if not ID.match(rid or ""):
        return None
    p = _dir(folder) / f"{rid}.json"
    return json.loads(p.read_text()) if p.exists() else None


def update(folder: Path, rid: str, **fields) -> dict | None:
    rec = get(folder, rid)
    if rec is None:
        return None
    rec |= {k: v for k, v in fields.items() if k in FIELDS}
    (_dir(folder) / f"{rid}.json").write_text(json.dumps(rec, indent=1, default=str))
    return rec


def list_all(folder: Path) -> list[dict]:
    """Newest first, by the exact save time (two saves in one second used to come out in id order, which
    ends in random hex: found by the P5.3 walk-through)."""
    d = _dir(folder)
    if not d.exists():
        return []
    recs = []
    for p in d.glob("*.json"):
        try:
            recs.append(json.loads(p.read_text()))
        except (OSError, ValueError):
            continue
    recs.sort(key=lambda r: (r.get("created_ns") or 0, r.get("id") or ""), reverse=True)
    keys = ("id", "created", "kind", "question", "verdict_label", "headline", "edited_by_person")
    return [{k: r.get(k) for k in keys} for r in recs[:MAX_KEEP]]


CSS = """body{font:16px/1.5 system-ui,sans-serif;max-width:720px;margin:2rem auto;padding:0 16px;color:#1d1d1f;background:#fff}
h1{font-size:1.4rem}h2{font-size:1.05rem;margin-top:1.6rem}.tag{display:inline-block;padding:2px 8px;border-radius:6px;background:#eef;font-size:.85rem}
.muted{color:#666;font-size:.9rem}li{margin:.3rem 0}pre{white-space:pre-wrap;background:#f6f6f6;padding:12px;border-radius:8px;font-size:.85rem}
@media (prefers-color-scheme:dark){body{background:#151515;color:#eee}.tag{background:#333}pre{background:#222}.muted{color:#aaa}}"""

LABEL = {"answer": "Answer", "refused": "No reliable answer", "none": "No analysis", "yes": "Answerable",
         "too small": "Answerable, but too small to detect that change", "no": "Not answerable as planned",
         "experimental": "Answerable only by an experimental method"}  # fmt: skip


def _ul(items) -> str:
    items = [i for i in (items or []) if i]
    return (
        "<ul>" + "".join(f"<li>{html.escape(str(i))}</li>" for i in items) + "</ul>"
        if items
        else ""
    )


def export_html(rec: dict) -> str:
    e = html.escape
    kind = rec.get("kind")
    label = LABEL.get(rec.get("verdict_label") or "", rec.get("verdict_label") or "")
    parts = [
        f"<h1>{e(rec.get('question') or '')}</h1>",
        f"<p><span class='tag'>{e(label)}</span> <span class='muted'>{e('Plan' if kind == 'plan' else 'Review')} saved {e(rec.get('created') or '')}"
        + (f", model {e(rec['model'])}" if rec.get("model") else "")
        + (", assumptions edited by a person" if rec.get("edited_by_person") else "")
        + "</span></p>",
    ]
    if rec.get("simulated"):
        parts.append(
            "<p class='muted'>Simulated data: these numbers come from a made-up company.</p>"
        )
    parts.append(f"<p><strong>{e(rec.get('headline') or '')}</strong></p>")
    if kind == "plan" and rec.get("plan"):
        p = rec["plan"]
        parts += [
            f"<h2>By which comparison</h2><p>{e(p.get('comparison', ''))}</p>",
            f"<h2>The smallest holdout</h2><p>{e(p.get('holdout', ''))}</p>",
            f"<h2>What to log</h2>{_ul(p.get('to_log'))}",
            f"<h2>What would make it unanswerable</h2>{_ul(p.get('unanswerable_if'))}",
            f"<p class='muted'>From {e(str(p.get('history', {}).get('units', '')))} units' past data, "
            f"{e(str(p.get('history', {}).get('start', '')))} to {e(str(p.get('history', {}).get('end', '')))}; 80% power, 5% level.</p>",
        ]
    else:
        v = rec.get("view") or {}
        if v.get("range"):
            parts.append(f"<p>{e(v['range'])}</p>")
        if rec.get("rests_on"):
            parts.append(f"<h2>What it rests on</h2><p>{e(rec['rests_on'])}</p>")
        if v.get("doubts"):
            parts.append(f"<h2>Open doubts</h2><p>{e(v['doubts'])}</p>")
        checks = [
            f"{c.get('question', '')}: {c.get('words', '')}. {c.get('plain', '')}"
            for c in v.get("checks", [])
        ]
        if checks:
            parts.append(f"<h2>Checks</h2>{_ul(checks)}")
        if v.get("can_say"):
            parts.append(f"<h2>What can still be said</h2>{_ul(v['can_say'])}")
        if v.get("settle"):
            parts.append(f"<h2>What would settle it</h2>{_ul(v['settle'])}")
        g = v.get("guardrails") or {}
        if g.get("results"):
            rows = [
                f"{r['label']}: {r['effect']} ({r['range']})"
                if r.get("status") == "reading"
                else f"{r['label']}: {r.get('text', '')}"
                for r in g["results"]
            ]
            parts.append(
                f"<h2>Other metrics</h2><p class='muted'>{e(g.get('note', ''))}</p>{_ul(rows)}"
            )
        if rec.get("overlaps") or rec.get("problems"):
            parts.append(
                f"<h2>Also found</h2>{_ul([*(rec.get('overlaps') or []), *(rec.get('problems') or [])])}"
            )
    if rec.get("markdown"):
        parts.append(f"<h2>Full report</h2><pre>{e(rec['markdown'])}</pre>")
    parts.append(
        "<p class='muted'>Made with Ceteris. Every number was computed in code; the AI model only read documents and filled in the analysis form.</p>"
    )
    title = e((rec.get("question") or "Ceteris review")[:80])
    return (f"<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
            f"<title>{title}</title><style>{CSS}</style></head><body>{''.join(parts)}</body></html>")  # fmt: skip
