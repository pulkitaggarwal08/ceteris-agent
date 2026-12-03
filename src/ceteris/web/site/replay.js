"use strict";
// Replays recorded agent runs (SIMULATED company) from replay-data.json, built by scripts/build_demo_page.py.
// Every value from the recording is drawn with text nodes only.
(function () {
  const h = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text !== undefined) e.textContent = text; return e; };
  const runBox = document.getElementById("run");
  const tabs = document.getElementById("runs");
  let D = null, X = null, cur = 0, shown = 0;

  const args = (s) => { try { return JSON.parse(s.args || "{}"); } catch { return {}; } };
  const clean = (id) => String(id || "").replace(/^doc:/, "").replace(/\.md$/, "");
  const doc = (id) => X.docs[clean(id)];
  const failed = (s) => /^Error/.test(s.obs || "");
  function marked(text, quote) {
    const box = h("div", "paper-text");
    const esc = (quote || "").replace(/[`*]/g, "").trim().split(/\s+/).map((w) => w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("[`*\\s]+");
    const m = esc ? new RegExp(esc).exec(text.replace(/[`*]/g, " ").replace(/ (?= )/g, " ")) : null;
    if (!m) { box.textContent = text; return box; }
    box.append(text.slice(0, m.index), h("mark", "", text.slice(m.index, m.index + m[0].length)), text.slice(m.index + m[0].length));
    return box;
  }
  function paper(d, quote) {
    const p = h("div", "paper"); p.append(h("strong", "", d.title), h("div", "muted small", `practice ${d.source.toLowerCase()}`), marked(d.text.replace(/^# .*\n+/, ""), quote)); return p;
  }
  function fold(label, node) { const f = h("details", "peek"); f.append(h("summary", "", label), node); return f; }
  function quoteOf(r, s) {  // recorded arguments can be cut short; the run keeps its final quote
    const a = args(s); return a.evidence_quote || r.evidence;
  }
  function sentence(s) {
    const a = args(s), again = failed(s) ? " A check said no, so it tried again." : "";
    switch (s.tool) {
      case "search_docs": return `Searched the shop's ${X.searched} documents for “${a.query || ""}”`;
      case "read_doc": return `Opened ${(doc(a.doc_id) || { title: "a document" }).title}`;
      case "read_flag": return `Opened the feature flag ${a.feature || ""}`;
      case "search_logs": return `Looked in the server logs for “${a.pattern || ""}”`;
      case "describe_table": return `Looked at what's in the ${a.table || ""} table`;
      case "found_launch": return failed(s) ? `Wasn't sure about the launch yet.${again}` : `Found the launch: ${(a.feature || "").replace(/_/g, " ")}, ${a.launch_date || ""}`;
      case "propose_rollout": return failed(s) ? `Wasn't sure how customers got it.${again}` : "Worked out how customers got it";
      case "propose_table": return failed(s) ? `Tried to build the comparison.${again}` : "Built the comparison";
      case "finish": return "Wrote it up";
      default: return s.tool.replace(/_/g, " ");
    }
  }
  function body(r, s) {
    const a = args(s);
    if (failed(s)) return fold("What the check said", h("div", "small", s.obs.replace(/^Error: /, "")));
    if (s.tool === "search_docs") {
      const ul = h("ul", "hits");
      (s.obs.match(/^- (\S+): .+$/gm) || []).slice(0, 5).forEach((l) => { const d = doc(/^- (\S+):/.exec(l)[1]); if (!d) return; const li = h("li", ""); li.append(fold(d.title, paper(d))); ul.append(li); });
      return ul;
    }
    const opened = s.tool === "read_flag" ? doc(`flag:${a.feature}`) : s.tool === "read_doc" ? doc(a.doc_id) : s.tool === "found_launch" ? doc(a.source) : null;
    if (opened) return fold("Read what it read", paper(opened));
    if (s.tool === "propose_rollout") { const d = doc(a.evidence_source || r.source); const box = h("div", ""); box.append(h("p", "", `${ROLL[r.rollout] || ""}. This is the line it relied on:`)); if (d) box.append(paper(d, quoteOf(r, s))); return box; }
    if (s.tool === "propose_table") { const m = /([\d,]+) got the change and ([\d,]+) didn't/.exec(s.obs); if (m) return h("p", "small", `${m[1]} customers got it, ${m[2]} didn't. Code built this table; the AI never saw the rows.`); }
    if (s.tool === "search_logs" || s.tool === "describe_table") return fold("What came back", h("div", "paper-text small", s.obs));
    return null;
  }
  const ROLL = { randomized: "A random split (A/B test)", targeted: "The team chose certain customers", opt_in: "Customers turned it on themselves", staggered: "Some markets got it on a date" };
  // Refusal reasons in plain words; anything unrecognised is shown as recorded.
  function plain(t) {
    const m = /driven by '([^']+)', which is not in the data/.exec(t);
    if (m) return `Customers were chosen by ${m[1]}, which isn't in the data, so no comparison is fair.`;
    if (/group_placebo/.test(t)) return "In markets that didn't get the launch, pretend launches showed changes as big as the real one, so the real one doesn't stand out.";
    if (/pre_trend/.test(t)) return "The two groups were already drifting apart before the launch.";
    return t;
  }
  function fmt(x, binary) {
    if (x === null || x === undefined) return "–";
    const sign = x >= 0 ? "+" : "−";
    return binary ? `${sign}${Math.abs(x * 100).toFixed(1)} customers per 100` : `${sign}${Math.abs(x).toFixed(2)} orders per customer`;
  }
  function verdict(r) {
    const box = h("div", r.outcome === "answered" ? "end" : "end refused");
    const g = X.groups[r.key];
    if (r.outcome === "answered" && g) {
      const p = (x) => (x * 100).toFixed(1);
      box.append(h("p", "", `About ${Math.round(r.value * 100)} more of every 100 customers ordered within 28 days.`),
        h("p", "", g.map((x) => `${x.arm === "control" ? "Old checkout" : "New checkout"}: ${x.per100.toFixed(1)} of every 100 (${x.n.toLocaleString()} customers)`).join(". ") + "."),
        h("p", "muted", `Probably between ${p(r.ci[0])} and ${p(r.ci[1])} more per 100. Counted: at least one order from 4 May to 31 May 2026.`));
    } else if (r.outcome === "answered") box.append(h("p", "", `Answer: ${fmt(r.value, r.binary)} (likely between ${fmt(r.ci[0], r.binary)} and ${fmt(r.ci[1], r.binary)}).`));
    else if (r.outcome === "refused") box.append(h("p", "", `The data can't tell. ${plain(r.refusal || "")}`));
    else box.append(h("p", "", `It stopped before comparing anything: ${(r.stopped || "").replace(/^no analysis: /, "")}`));
    if (r.rollout) box.append(h("p", "muted", `How customers got it: ${ROLL[r.rollout] || r.rollout}${X.docs[r.source] ? ", from “" + X.docs[r.source].title + "”" : ""}.`));
    box.append(h("p", r.correct ? "right" : "wrong",
      `True effect in the made-up shop: ${fmt(r.truth, r.binary)}. ` +
      (r.correct ? "Ceteris was right."
                 : (r.outcome === "answered" ? "Ceteris got this one wrong: its range missed the truth." : "Ceteris got this one wrong: the launch did work, and it gave no answer.") + " It is kept here on purpose.")));
    return box;
  }
  function render(focusNext) {
    const r = D.runs[cur];
    const c0 = X.claims[r.key];
    runBox.replaceChildren(...(c0 ? [h("p", "claim-line", `${c0.says}: ${c0.claim}`), h("p", "small", c0.why)] : []), h("p", "q", r.question),
      h("p", "muted small", `Recorded on ${D.meta.started ? D.meta.started.slice(0, 10) : "one run"}. ${r.steps.length} steps.`));
    const list = h("ol", "trail");
    r.steps.slice(0, shown).forEach((s) => { const li = h("li", "", sentence(s)); const b = body(r, s); if (b) li.append(b); list.append(li); });
    runBox.append(list);
    if (shown < r.steps.length) {
      const c = h("div", "actions");
      const next = h("button", "btn ink", `Next step (${shown + 1} of ${r.steps.length})`); next.type = "button";
      next.onclick = () => { shown++; render(true); };
      const all = h("button", "btn", "Show all steps"); all.type = "button";
      all.onclick = () => { shown = r.steps.length; render(false); };
      c.append(next, all);
      runBox.append(c);
      if (focusNext) next.focus();
    } else {
      runBox.append(verdict(r));
    }
    tabs.querySelectorAll("button").forEach((b, i) => { b.setAttribute("aria-selected", String(i === cur)); b.tabIndex = i === cur ? 0 : -1; });
  }
  function select(i) { cur = i; shown = 0; render(false); tabs.querySelectorAll("button")[i].focus(); }

  Promise.all([fetch("replay-data.json"), fetch("replay-extras.json")].map((p) => p.then((r) => r.json()))).then(([data, extras]) => {
    D = data; X = extras;
    const order = ["targeted_overlap", "hidden_driver", "random_ab"]; // the trap first, the easy test last
    D.runs.sort((a, b) => order.indexOf(a.key) - order.indexOf(b.key));
    D.runs.forEach((r, i) => {
      const b = h("button", "", r.title); b.type = "button";
      b.setAttribute("role", "tab"); b.setAttribute("aria-controls", "run"); b.id = `tab-${i}`;
      b.onclick = () => select(i);
      b.onkeydown = (e) => {
        if (e.key === "ArrowRight") select((cur + 1) % D.runs.length);
        if (e.key === "ArrowLeft") select((cur - 1 + D.runs.length) % D.runs.length);
      };
      tabs.append(b);
    });
    document.getElementById("meta").textContent = `Made-up data. Recording ${(D.meta.commit || "").slice(0, 7)}.`;
    render(false);
  }).catch(() => { runBox.replaceChildren(h("p", "", "The recording couldn't be loaded. Reload the page to try again.")); });
})();
