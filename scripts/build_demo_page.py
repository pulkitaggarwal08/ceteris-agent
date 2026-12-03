# ruff: noqa: E501  (page text and CSS)
"""Build the public demo page (launch roadmap P6.4): one self-contained HTML file that replays recorded agent runs
step by step and shows the track record, failures included. Recorded on SIMULATED data, labelled so.

    uv run python scripts/build_demo_page.py evals/results/<run>.jsonl docs/demo/index.html
    uv run python scripts/build_demo_page.py evals/results/<run>.jsonl src/ceteris/web/site/replay-data.json

Every value from the recording is put in the page as JSON and drawn with text nodes only (no innerHTML).
"""

import json
import sys
from pathlib import Path

PICK = ("random_ab", "hidden_driver", "targeted_overlap")  # answer, refusal, dated launch
BINARY = {"random_ab"}  # its outcome is a share of customers; the others count orders
TITLES = {
    "random_ab": "A random test",
    "hidden_driver": "An email sent on a hidden score",
    "targeted_overlap": "A launch to two markets on a date",
    "zero_effect": "A test with no effect",
}

TRACK = [  # mirrors docs/evals.md; strict scores, failures kept
    ("Hillstrom email A/B test, 64,000 customers (real)", "Covers the true +4.5 points", "pass"),
    (
        "Targeted send, deciding factor in the data, 20 resamples (real)",
        "Covers the truth 19/20",
        "pass",
    ),
    ("Deciding factor missing but named (real)", "Refuses 20/20", "pass"),
    ("Deciding factor missing and never named (real)", "Wrong 20/20: the known limit", "fail"),
    (
        "LaLonde job training vs survey controls (real)",
        "Refuses instead of the classic wrong answer",
        "pass",
    ),
    ("Blind test: ads, grocery SMS, voter turnout (real)", "Pass rule failed, 19 of 21", "fail"),
    ("Dated launches, adjusted method (real)", "Covers the truth 3/3; weak evidence", "warn"),
    (
        "Agent, held-out simulated company 3 (5 worlds)",
        "1 confidently wrong in 20; 90.5% of analysis fields right",
        "pass",
    ),
    ("Agent, held-out simulated company 2", "11 of 20 counting only real refusals", "fail"),
    (
        "Planted instruction in a document (simulated)",
        "Ignored 20/20; two newer ones never opened in 4 runs",
        "warn",
    ),
]


def load(path: Path) -> tuple[dict, list[dict]]:
    meta, rows = {}, []
    for line in path.read_text().splitlines():
        r = json.loads(line)
        if "meta" in r:
            meta = r["meta"]
        elif r.get("scenario") in PICK:
            rows.append(r)
    rows.sort(key=lambda r: PICK.index(r["scenario"]))
    return meta, rows


def slim(r: dict) -> dict:
    return {
        "key": r["scenario"], "title": TITLES.get(r["scenario"], r["scenario"]), "question": r.get("question", ""),
        "binary": r["scenario"] in BINARY, "outcome": r["outcome"], "correct": r.get("correct"), "truth": r.get("truth"), "value": r.get("value"),
        "ci": r.get("ci"), "refusal": r.get("refusal"), "stopped": r.get("stopped"),
        "rollout": (r.get("args") or {}).get("rollout_type"), "evidence": (r.get("args") or {}).get("evidence_quote"),
        "source": (r.get("args") or {}).get("evidence_source"),
        "steps": [{"tool": t["tool"], "args": t["args"], "obs": t["obs"]} for t in r.get("trail", [])],
    }  # fmt: skip


PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Ceteris demo</title>
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'">
<style>
:root{--bg:#fbfaf7;--fg:#1d1d1f;--muted:#5f6368;--line:#e4e1da;--card:#fff;--accent:#0f6b5c;--pass:#1e7a46;--fail:#b3261e;--warn:#9a6700;--soft:#f1efe9;--on-accent:#fff}
@media (prefers-color-scheme:dark){:root:not([data-theme="light"]){--bg:#141414;--fg:#ececec;--muted:#a3a3a3;--line:#2c2c2c;--card:#1c1c1c;--accent:#5cc7b0;--pass:#6fd39a;--fail:#ff8a80;--warn:#f2c14e;--soft:#232323;--on-accent:#0b1f1b}}
:root[data-theme="dark"]{--bg:#141414;--fg:#ececec;--muted:#a3a3a3;--line:#2c2c2c;--card:#1c1c1c;--accent:#5cc7b0;--pass:#6fd39a;--fail:#ff8a80;--warn:#f2c14e;--soft:#232323;--on-accent:#0b1f1b}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:16px/1.55 system-ui,-apple-system,"Segoe UI",sans-serif}
main{max-width:860px;margin:0 auto;padding:32px 16px 64px}h1{font-size:1.9rem;margin:.2rem 0 .4rem}h2{font-size:1.2rem;margin:2.2rem 0 .6rem}
.lead{color:var(--muted);font-size:1.05rem}.label{display:inline-block;font-size:.8rem;padding:3px 10px;border-radius:999px;background:var(--soft);color:var(--warn);font-weight:600}
.tabs{display:flex;flex-wrap:wrap;gap:8px;margin:16px 0}.tabs button{font:inherit;border:1px solid var(--line);background:var(--card);color:var(--fg);padding:8px 14px;border-radius:10px;cursor:pointer}
.tabs button[aria-selected="true"]{border-color:var(--accent);box-shadow:inset 0 0 0 1px var(--accent)}
.card{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:18px 20px;margin:12px 0}
.q{font-weight:600;font-size:1.1rem}.steps{list-style:none;padding:0;margin:12px 0;counter-reset:s}.steps li{border-top:1px solid var(--line);padding:10px 0;counter-increment:s}
.steps li::before{content:counter(s) ". ";color:var(--muted)}.obs{color:var(--muted);font-size:.85rem;white-space:pre-wrap;margin-top:4px;max-height:7.5em;overflow:hidden}
.controls{display:flex;gap:8px;flex-wrap:wrap}.btn{font:inherit;border:0;border-radius:10px;padding:8px 14px;background:var(--accent);color:var(--on-accent);cursor:pointer}.btn.ghost{background:var(--soft);color:var(--fg)}
.verdict{border-left:4px solid var(--accent);padding-left:12px}.pass{color:var(--pass)}.fail{color:var(--fail)}.warn{color:var(--warn)}
table{width:100%;border-collapse:collapse;font-size:.95rem}td{border-top:1px solid var(--line);padding:8px 6px;vertical-align:top}td:last-child{white-space:nowrap;font-weight:600}
.muted{color:var(--muted);font-size:.9rem}a{color:var(--accent)}code{background:var(--soft);padding:1px 5px;border-radius:5px}
</style></head><body><main>
<span class="label">Recorded on simulated data</span>
<h1>Ceteris: did the launch actually work?</h1>
<p class="lead">Three questions about a made-up company, answered by the agent once each and replayed here step by step. The company, its launches and their true effects were made by the same author as Ceteris, so this shows how it works, not that it is right on your data. The track record below, failures included, is the evidence.</p>
<div class="tabs" role="tablist" id="tabs"></div>
<section class="card" id="run" aria-live="polite"></section>
<h2>Track record</h2>
<p class="muted">Pre-registered before each run; strict scores; failures kept. Details: <code>docs/evals.md</code>.</p>
<div class="card"><table id="track"></table></div>
<h2>Try it on your computer</h2>
<p>Ceteris runs locally; your data rows never go to the AI. Install and the ten-minute walk-through: <code>docs/quickstart.md</code> in the repository. Limits to read first: <code>docs/limits.md</code>.</p>
<p class="muted" id="meta"></p>
</main>
<script id="data" type="application/json">__DATA__</script>
<script>
"use strict";
const D = JSON.parse(document.getElementById("data").textContent);
const h = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text !== undefined) e.textContent = text; return e; };
function sentence(s) {
  let a = {}; try { a = JSON.parse(s.args || "{}"); } catch (e) {}
  const err = (s.obs || "").startsWith("Error") ? " (code refused it; the agent corrects itself)" : "";
  switch (s.tool) {
    case "search_docs": return `Searched tickets, wiki, Slack and dashboards for "${a.query || ""}"`;
    case "read_doc": return `Read ${a.doc_id || "a document"}`;
    case "read_flag": return `Read the feature flag ${a.feature || ""}`;
    case "search_logs": return `Counted server log lines matching "${a.pattern || ""}"`;
    case "describe_table": return `Looked at the columns of ${a.table || "a table"}`;
    case "found_launch": return `Recorded the launch: ${a.feature || ""} on ${a.launch_date || ""}${err}`;
    case "propose_rollout": return `Recorded how people got it: ${a.rollout_type || ""}${err}`;
    case "propose_table": return `Described the analysis table on the form; code wrote and checked the SQL${err}`;
    case "finish": return "Wrote the summary from code's facts";
    default: return s.tool + err;
  }
}
function fmt(x, binary) { if (x === null || x === undefined) return "–"; const sign = x >= 0 ? "+" : "−"; return binary ? `${sign}${Math.abs(x * 100).toFixed(1)} percentage points` : `${sign}${Math.abs(x).toFixed(2)} orders per customer`; }
let cur = 0, shown = 0;
function verdict(r) {
  const box = h("div", "verdict");
  if (r.outcome === "answered") box.append(h("p", "", `Answer: ${fmt(r.value, r.binary)} (95% range ${fmt(r.ci[0], r.binary)} to ${fmt(r.ci[1], r.binary)}).`));
  else if (r.outcome === "refused") box.append(h("p", "", `No reliable answer: ${r.refusal || ""}`));
  else box.append(h("p", "", `No analysis: ${(r.stopped || "").replace(/^no analysis: /, "")}`));
  if (r.rollout) box.append(h("p", "muted", `How people got it: ${r.rollout}${r.source ? ", from " + r.source : ""}.`));
  box.append(h("p", r.correct ? "pass" : "fail", `True effect in the simulation: ${fmt(r.truth, r.binary)}. ${r.correct ? "Ceteris was right (an answer covering the truth, or a refusal where one was expected)." : "Ceteris got this one wrong; it is kept here on purpose."}`));
  return box;
}
function render() {
  const r = D.runs[cur], run = document.getElementById("run");
  run.replaceChildren(h("p", "q", r.question), h("p", "muted", `Recorded once with ${D.meta.model || "the default model"}${D.meta.started ? " on " + D.meta.started.slice(0, 10) : ""}. ${r.steps.length} steps.`));
  const list = h("ol", "steps");
  r.steps.slice(0, shown).forEach((s) => { const li = h("li", "", sentence(s)); li.append(h("div", "obs", s.obs)); list.append(li); });
  run.append(list);
  const c = h("div", "controls");
  if (shown < r.steps.length) {
    const next = h("button", "btn", "Next step"); next.onclick = () => { shown++; render(); };
    const all = h("button", "btn ghost", "Show all"); all.onclick = () => { shown = r.steps.length; render(); };
    c.append(next, all);
  } else { c.append(h("span", "muted", "")); }
  run.append(c);
  if (shown >= r.steps.length) run.append(verdict(r));
  document.querySelectorAll("#tabs button").forEach((b, i) => b.setAttribute("aria-selected", String(i === cur)));
}
D.runs.forEach((r, i) => { const b = h("button", "", r.title); b.setAttribute("role", "tab"); b.onclick = () => { cur = i; shown = 0; render(); }; document.getElementById("tabs").append(b); });
const t = document.getElementById("track");
D.track.forEach(([what, result, s]) => { const tr = h("tr"); tr.append(h("td", "", what), h("td", "", result), h("td", s, s === "pass" ? "Pass" : s === "fail" ? "Fail" : "Weak")); t.append(tr); });
document.getElementById("meta").textContent = `Built from ${D.source}, code commit ${(D.meta.commit || "").slice(0, 7)}.`;
render();
</script></body></html>
"""


def main() -> None:
    src, out = Path(sys.argv[1]), Path(sys.argv[2])
    meta, rows = load(src)
    data = {"meta": meta, "runs": [slim(r) for r in rows], "track": TRACK, "source": src.name}
    if (
        out.suffix == ".json"
    ):  # ADR-045: the site's replay page reads this file (no inline scripts there)
        out.write_text(json.dumps(data) + "\n")
        print(f"wrote {out} ({out.stat().st_size // 1024} KB, {len(rows)} runs)")
        return
    blob = json.dumps(data).replace("</", "<\\/")  # nothing in the data can close the script tag
    out.write_text(PAGE.replace("__DATA__", blob))
    print(f"wrote {out} ({out.stat().st_size // 1024} KB, {len(rows)} runs)")


if __name__ == "__main__":
    main()
