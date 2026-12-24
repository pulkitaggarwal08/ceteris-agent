"use strict";
// Ceteris local UI. All user/data strings go through text nodes (never innerHTML).

// ADR-045: on the web version (hosted.js sets this first), say where data is kept there instead.
const WEB = window.CETERIS_WEB === true;
const NO_UPLOADS = window.CETERIS_NO_UPLOADS === true; // the web version without uploads
const OWN_DATA_OFF = "You can't add your own files to the made-up shop. For a real launch, use Check your launch on the main site, or install Ceteris.";
const STAYS = WEB ? "It is kept for this visit only, then deleted." : "It stays on this computer.";

const S = {
  step: 1, maxStep: 1, demos: [], demo: null, ds: null, changingData: false,
  q: { text: "", treatment: "", outcome: "", estimand: "ATE" },
  suggestion: null,
  roll: { type: "", quote: "", evidence: [], drivers: [], covariates: null, placebo: "", baseline: "", preBaseline: "" },
  notes: "", rollSug: null, gh: { refs: "", docs: null }, roles: null, rolesNote: "",
  result: null, busy: "", error: "",
};

// ---------- tiny DOM helper ----------
function h(tag, props, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(props || {})) {
    if (v === undefined || v === null || v === false) continue;
    if (k === "class") el.className = v;
    else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (v === true) el.setAttribute(k, "");
    else el.setAttribute(k, v);
  }
  for (const kid of kids.flat(Infinity)) {
    if (kid === null || kid === undefined || kid === false) continue;
    el.append(kid instanceof Node ? kid : document.createTextNode(String(kid)));
  }
  return el;
}
const $ = (s) => document.querySelector(s);
function toast(msg) {
  const t = $("#toast"); t.textContent = msg; t.classList.add("show");
  clearTimeout(toast._t); toast._t = setTimeout(() => t.classList.remove("show"), 2600);
}
async function api(path, opts = {}) {
  // The server refuses POSTs without this header, so other sites can't drive the local app.
  const r = await fetch(path, { ...opts, headers: { ...(opts.headers || {}), "X-Ceteris": "1" } });
  let body = null;
  try { body = await r.json(); } catch { /* non-JSON */ }
  if (!r.ok) throw new Error((body && body.detail) || `Request failed (${r.status})`);
  return body;
}
const post = (path, data) => api(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data) });

function fmt(x, binary) {
  if (x === null || x === undefined || Number.isNaN(x)) return "–";
  if (binary) return `${x >= 0 ? "+" : "−"}${Math.abs(x * 100).toFixed(1)} pts`;
  const a = Math.abs(x);
  const s = a >= 100 ? Math.round(a).toLocaleString() : a.toFixed(a >= 1 ? 2 : 4);
  return `${x >= 0 ? "+" : "−"}${s}`;
}
const col = (name) => S.ds && S.ds.columns.find((c) => c.name === name);
const desc = (name) => (col(name) && col(name).description) || "";

if (NO_UPLOADS) { const t = document.querySelector('.tab[data-view="data"]'); if (t) t.hidden = true; }

// ---------- navigation ----------
function selectTab(name) {
  document.querySelectorAll("button.tab").forEach((x) => {
    const on = x.dataset.view === name;
    x.classList.toggle("active", on); x.setAttribute("aria-selected", String(on));
  });
  document.querySelectorAll(".view").forEach((v) => v.classList.toggle("active", v.id === `view-${name}`));
  if (name === "record") renderRecord();
  if (name === "ask") renderAsk();
  if (name === "data") renderData();
  if (name === "shop") renderShop();
  if (name === "plan") renderPlan();
  if (name === "log") { L.open = null; renderLog(); }
}
document.querySelectorAll("button.tab").forEach((b) => b.addEventListener("click", () => selectTab(b.dataset.view)));

function renderRail() {
  document.querySelectorAll("#steps button").forEach((b) => {
    const k = Number(b.dataset.step);
    b.parentElement.className = k === S.step ? "current" : k <= S.maxStep ? "done" : "";
    b.disabled = k > S.maxStep || !!S.busy;
    if (k === S.step) b.setAttribute("aria-current", "step"); else b.removeAttribute("aria-current");
  });
}
document.querySelectorAll("#steps button").forEach((b) => b.addEventListener("click", () => go(Number(b.dataset.step))));

function go(n, opts = {}) {
  if (n !== S.step && !opts.keepError) S.error = "";
  S.step = n; S.maxStep = Math.max(S.maxStep, n);
  renderRail();
  const content = [STEPS[n]()].flat(Infinity).filter((x) => x !== null && x !== undefined && x !== false);
  const alert = S.error ? h("div", { class: "alert", role: "alert" },
    h("div", {}, h("b", {}, "That didn't work. "), S.error,
      S.step === 3 && /choose to drop those rows/.test(S.error)
        ? h("div", { class: "inline", style: "margin-top:8px" }, h("button", { class: "btn", onclick: () => runAnalysis("drop_rows") }, "Drop those rows and continue")) : null),
    h("button", { class: "link", onclick: () => { S.error = ""; rerender(); } }, "Dismiss")) : null;
  $("#panel").replaceChildren(...(alert ? [alert] : []), ...content);
  if (opts.scroll !== false) window.scrollTo({ top: 0, behavior: "smooth" });
}
const rerender = () => go(S.step, { keepError: true, scroll: false });
function fail(e) { S.error = e.message || String(e); }
function actions(back, next, hint) {
  return h("div", { class: "actions" },
    back ? h("button", { class: "btn", onclick: back.fn }, back.label) : h("span"),
    h("div", { class: "actions-right" }, hint ? h("span", { class: "muted small" }, hint) : null, next || null));
}
// Only GitHub links become clickable; anything else is shown as plain text.
const ghLink = (url, text) => /^https:\/\/github\.com\//.test(url)
  ? h("a", { href: url, target: "_blank", rel: "noopener noreferrer" }, text || url)
  : h("span", {}, text || url);
const field = (label, hint, control) => h("div", { class: "field" }, h("span", { class: "label" }, label), hint ? h("p", { class: "hint" }, hint) : null, control);

// ---------- step 1: data ----------
function stepData() {
  if (S.ds && !S.changingData) return loadedData();
  const input = h("input", { type: "file", accept: ".csv,text/csv", class: "visually-hidden", id: "file",
    onchange: (e) => e.target.files[0] && uploadFile(e.target.files[0]) });
  const upload = h("div", { class: "upload" },
    h("div", {}, h("h2", {}, "Your data"),
      h("p", { class: "muted" }, `A CSV with one row per user: a column for who got the change, the outcome, and traits measured before the change. ${STAYS}`)),
    h("div", { class: "upload-actions" }, input,
      h("label", { for: "file", class: "btn primary", tabindex: "-1" }, S.busy === "upload" ? h("span", { class: "spinner" }) : null, "Choose CSV file"),
      h("span", { class: "muted small" }, "or drop it here")));
  upload.addEventListener("dragover", (e) => { e.preventDefault(); upload.classList.add("over"); });
  upload.addEventListener("dragleave", () => upload.classList.remove("over"));
  upload.addEventListener("drop", (e) => { e.preventDefault(); upload.classList.remove("over"); const f = e.dataTransfer.files[0]; if (f) uploadFile(f); });
  input.addEventListener("focus", () => upload.classList.add("focus"));
  input.addEventListener("blur", () => upload.classList.remove("focus"));

  const examples = h("ul", { class: "examples" }, S.demos.map((d) => h("li", {},
    h("button", { class: "example", onclick: () => loadDemo(d), disabled: !!S.busy || undefined },
      h("span", { class: "ex-title" }, d.title, S.busy === d.id ? h("span", { class: "spinner" }) : null),
      h("span", { class: "ex-desc" }, d.description),
      h("span", { class: "ex-go", "aria-hidden": "true" }, "→")))));

  return [
    h("h1", {}, "Choose data"),
    h("p", { class: "lead" }, NO_UPLOADS ? "Start with an example where the true answer is known." : "Bring your own export, or start with an example where the true answer is known."),
    NO_UPLOADS ? h("p", { class: "sim" }, OWN_DATA_OFF, " ", h("a", { href: "/download.html" }, "Using your own data")) : upload,
    h("div", { class: "section" }, h("h2", {}, "Examples with a known answer"),
      h("p", { class: "hint" }, "Each comes from a real randomised experiment, so you can check whether Ceteris gets it right or refuses."),
      examples),
    S.ds ? actions({ label: "← Keep current data", fn: () => { S.changingData = false; rerender(); } }) : null,
  ];
}
function loadedData() {
  const d = S.ds;
  const hasDesc = d.columns.some((c) => c.description);
  const head = ["Column", ...(hasDesc ? ["Meaning"] : []), "Type", "Distinct", "Missing"];
  const rows = d.columns.map((c) => h("tr", {},
    h("td", { class: "mono" }, c.name, c.id_like ? h("span", { class: "tag" }, "ID") : null),
    hasDesc ? h("td", { class: "wrap" }, c.description || "") : null,
    h("td", {}, c.type), h("td", { class: "n" }, c.distinct.toLocaleString()),
    h("td", { class: "n" }, c.missing ? c.missing.toLocaleString() : "0")));
  const names = d.columns.map((c) => c.name);
  const prev = d.preview.map((r) => h("tr", {}, names.map((n) => h("td", {}, r[n] === null ? "" : String(r[n])))));
  return [
    h("div", { class: "loaded" },
      h("div", {}, h("span", { class: "eyebrow" }, d.demo ? "Example dataset" : "Your file"), h("h1", {}, d.name),
        h("p", { class: "muted" }, `${d.n_rows.toLocaleString()} rows · ${d.columns.length} columns`)),
      h("button", { class: "btn", onclick: () => { S.changingData = true; rerender(); } }, "Change data")),
    d.demo ? h("p", { class: "muted" }, S.demo.description) : null,
    h("div", { class: "table-wrap section" }, h("table", {},
      h("thead", {}, h("tr", {}, head.map((x, i) => h("th", { class: i >= head.length - 2 ? "n" : "" }, x)))), h("tbody", {}, rows))),
    h("details", {}, h("summary", {}, "Show the first 5 rows (only you see these)"),
      h("div", { class: "table-wrap" }, h("table", {}, h("thead", {}, h("tr", {}, names.map((n) => h("th", {}, n)))), h("tbody", {}, prev)))),
    actions(null, h("button", { class: "btn primary", onclick: () => go(2) }, "Continue to question →")),
  ];
}
function resetAfterData() {
  const d = S.demo;
  S.q = { text: d ? d.question : "", treatment: "", outcome: "", estimand: d ? d.estimand : "ATE" };
  S.suggestion = null; S.result = null; S.changingData = false;
  // Step 3 starts empty: the rollout story comes from the team's notes (Gemini or by hand).
  S.roll = { type: "", quote: "", evidence: [], drivers: [], covariates: null, placebo: d && d.placebo ? d.placebo : "", baseline: "", preBaseline: "" };
  S.rollManual = false; S.notes = d ? d.notes : ""; S.rollSug = null; S.gh = { refs: "", docs: null }; S.roles = null; S.rolesNote = "";
  S.maxStep = 1;
}
async function loadDemo(d) {
  S.busy = d.id; S.error = ""; rerender();
  try { S.ds = await api(`/api/datasets/demo/${d.id}`, { method: "POST" }); S.demo = d; resetAfterData(); }
  catch (e) { fail(e); }
  S.busy = ""; go(1, { keepError: true });
}
async function uploadFile(f) {
  S.busy = "upload"; S.error = ""; rerender();
  try {
    S.ds = await api(`/api/datasets/upload?filename=${encodeURIComponent(f.name)}`, { method: "POST", headers: { "Content-Type": "text/csv" }, body: f });
    S.demo = null; resetAfterData();
  } catch (e) { fail(e); }
  S.busy = ""; go(1, { keepError: true });
}

// ---------- step 2: question ----------
function colSelect(id, value, onchange, filter) {
  const opts = S.ds.columns.filter(filter).map((c) => h("option", { value: c.name, selected: c.name === value },
    c.description ? `${c.name} — ${c.description}` : `${c.name} (${c.type}, ${c.distinct} values)`));
  return h("select", { id, onchange: (e) => onchange(e.target.value) }, h("option", { value: "" }, "Choose a column…"), opts);
}
// ADR-051: for a change column with two labels (gate_30 / gate_40), the person says which one got it.
function yesValue() {
  const c = col(S.q.treatment);
  if (!c || !c.levels) return null;
  return S.q.yes && c.levels.includes(S.q.yes) ? S.q.yes : c.yes_guess;
}
function yesPicker() {
  const c = col(S.q.treatment);
  if (!c || !c.levels) return null;
  const v = yesValue();
  return field("Which value got the change?", v && !S.q.yes ? "Ceteris guessed from the labels. Change it if that's wrong." : "The other value is the group that didn't get it.",
    h("select", { id: "yesval", onchange: (e) => { S.q.yes = e.target.value; rerender(); } },
      h("option", { value: "" }, "Choose a value…"),
      c.levels.map((l) => h("option", { value: l, selected: l === v }, l))));
}
function stepQuestion() {
  const busy = S.busy === "suggest";
  const ta = h("textarea", { id: "qtext", rows: 2, placeholder: "e.g. Did the new onboarding reduce churn?", oninput: (e) => (S.q.text = e.target.value) }, S.q.text);
  const sug = S.suggestion ? h("div", { class: "note info" },
    h("b", {}, "Gemini's reading. "), S.suggestion.explanation, " ",
    h("span", { class: "muted" }, "Check the columns below before continuing."),
    S.suggestion.ambiguities.length ? h("ul", {}, S.suggestion.ambiguities.map((a) => h("li", {}, a))) : null) : null;
  const same = S.q.treatment && S.q.treatment === S.q.outcome;
  const needsYes = !!(col(S.q.treatment) || {}).levels && !yesValue();
  const ready = S.q.treatment && S.q.outcome && !same && !needsYes;
  const hint = ready ? null : same ? "The change and the outcome must be different columns." : needsYes ? "Say which value got the change to continue." : "Choose the change and the outcome to continue.";
  const est = h("div", { class: "choice", role: "radiogroup" },
    [["ATE", "Effect if everyone got it", "For 'should we give this to everyone?'"],
     ["ATT", "Effect on those who got it", "For 'did it help the people who used it?'"]]
      .map(([v, t, d]) => h("label", {}, h("input", { type: "radio", name: "est", value: v, checked: S.q.estimand === v, onchange: () => (S.q.estimand = v) }), h("b", {}, t), h("small", { class: "muted" }, d))));

  return [
    h("h1", {}, "What's the question?"),
    h("p", { class: "lead" }, "Ask it the way you would ask a colleague, then confirm which columns it refers to."),
    field("Your question", null, ta),
    h("div", { class: "inline" },
      h("button", { class: "btn", onclick: suggest, disabled: busy || undefined }, busy ? h("span", { class: "spinner" }) : null, busy ? "Asking Gemini…" : "Suggest columns"),
      h("span", { class: "muted small" }, busy ? "Usually 5–40 seconds." : "Optional. Gemini sees the question and column names, never your rows.")),
    sug,
    h("div", { class: "section row" },
      field("The change", "Who got it? Must have exactly 2 values.",
        colSelect("treat", S.q.treatment, (v) => { S.q.treatment = v; S.q.yes = ""; rerender(); }, (c) => c.distinct === 2)),
      field("The outcome", "What might it have changed? A number or 0/1.",
        colSelect("outc", S.q.outcome, (v) => { S.q.outcome = v; rerender(); }, (c) => c.type !== "text"))),
    yesPicker(),
    h("div", { class: "section" }, field("Which effect do you want?", null, est)),
    actions({ label: "← Data", fn: () => go(1) },
      h("button", { class: "btn primary", disabled: !ready || undefined, onclick: () => { S.roll.covariates = null; S.roles = null; S.rolesNote = ""; go(3); } }, "Continue to rollout →"), hint),
  ];
}
async function suggest() {
  if (!S.q.text.trim()) { S.error = "Write a question first."; return rerender(); }
  S.busy = "suggest"; S.error = ""; rerender();
  try {
    const r = await post("/api/question", { dataset_id: S.ds.dataset_id, text: S.q.text });
    S.suggestion = r;
    Object.assign(S.q, { treatment: r.treatment, outcome: r.outcome, estimand: r.estimand });
  } catch (e) { fail(e); }
  S.busy = ""; rerender();
}

// ---------- step 3: rollout ----------
const ROLLOUTS = [
  ["randomized", "A random split (A/B test)", "Including a random % rollout."],
  ["opt_in", "Customers turned it on themselves", "They chose to use it."],
  ["targeted", "The team chose certain customers", "By plan, activity, region…"],
  ["staggered", "Some markets got it on a date", "One group (a region, platform or plan) got it on a date; another group never did. Needs the outcome measured before the launch."],
  ["unknown", "The notes don't say", "Ceteris will refuse and propose an experiment."],
];
function defaultCovariates() {
  return S.ds.columns.filter((c) => ![S.q.treatment, S.q.outcome, S.roll.placebo, S.roll.baseline, S.roll.preBaseline].includes(c.name) && !c.id_like && !c.constant && !c.wide_text).map((c) => c.name);
}
function chipLabel(c) { const d = desc(c); return d ? h("span", { title: d }, c) : c; }
const ROLE_TAGS = { after: ["after?", "warn"], id: ["ID", ""], unclear: ["unclear", ""] };
function roleTag(c) {
  const r = S.roles && S.roles.roles[c];
  if (!r || !ROLE_TAGS[r]) return null;
  const [text, cls] = ROLE_TAGS[r];
  return h("span", { class: `tag ${cls}`, title: S.roles.reasons[c] || "" }, text);
}
function stepRollout() {
  if (S.roll.covariates === null) S.roll.covariates = defaultCovariates();
  const names = S.ds.columns.map((c) => c.name);
  const others = names.filter((c) => c !== S.q.treatment && c !== S.q.outcome);
  const t = S.roll.type;
  const nonRandom = t === "opt_in" || t === "targeted";
  const estimable = t && t !== "unknown";
  const dated = t === "staggered";
  const driversInData = S.roll.drivers.filter((d) => names.includes(d));
  const outside = S.roll.drivers.filter((d) => !names.includes(d));

  const types = h("div", { class: "choice", role: "radiogroup" }, ROLLOUTS.map(([v, title, d]) => h("label", {},
    h("input", { type: "radio", name: "roll", value: v, checked: t === v, onchange: () => { S.roll.type = v; rerender(); } }),
    h("b", {}, title), h("small", { class: "muted" }, d))));

  const driverChips = h("div", { class: "chips" },
    others.map((c) => h("label", { class: "chip" }, h("input", { type: "checkbox", checked: S.roll.drivers.includes(c), onchange: (e) => { toggle(S.roll.drivers, c, e.target.checked); if (e.target.checked && S.roll.placebo === c) S.roll.placebo = ""; rerender(); } }), chipLabel(c))),
    outside.map((d) => h("span", { class: "chip outside" }, d, h("span", { class: "tag warn" }, "not in data"),
      h("button", { class: "x", "aria-label": `Remove ${d}`, onclick: () => { S.roll.drivers = S.roll.drivers.filter((x) => x !== d); rerender(); } }, "×"))));
  const add = h("input", { type: "text", placeholder: "e.g. last_active_days", "aria-label": "Factor that isn't a column" });
  // Match a typed factor to a column ignoring case, as the server does (audit F5).
  const addIt = () => { const raw = add.value.trim(); const v = names.find((n) => n.toLowerCase() === raw.toLowerCase()) || raw;
    if (v && !S.roll.drivers.includes(v)) { S.roll.drivers.push(v); if (S.roll.placebo === v) S.roll.placebo = ""; rerender(); } };
  add.addEventListener("keydown", (e) => { if (e.key === "Enter") addIt(); });

  const befores = dated ? [S.roll.baseline, S.roll.preBaseline] : [];
  const adjustable = others.filter((c) => c !== S.roll.placebo && !driversInData.includes(c) && !befores.includes(c));
  const covChips = h("div", { class: "chips" },
    driversInData.map((c) => h("span", { class: "chip locked", title: "Always adjusted for, because it decided who got the change" }, "✓ ", chipLabel(c), roleTag(c))),
    adjustable.map((c) => h("label", { class: "chip" },
      h("input", { type: "checkbox", checked: S.roll.covariates.includes(c), onchange: (e) => { toggle(S.roll.covariates, c, e.target.checked); S.roll.confirmed = false; rerender(); } }), chipLabel(c), roleTag(c))));
  const conflicts = S.roles ? driversInData.filter((c) => S.roles.roles[c] === "after") : [];
  const qbusy = S.busy === "roles";
  const rolesBox = h("div", {},
    h("div", { class: "inline" },
      h("button", { class: "btn", onclick: suggestRoles, disabled: qbusy || undefined }, qbusy ? h("span", { class: "spinner" }) : null, qbusy ? "Reading…" : "Suggest from column names"),
      h("span", { class: "muted small" }, qbusy ? "Usually 5–40 seconds." : "Gemini sees column names and descriptions, never your rows.")),
    S.rolesNote ? h("p", { class: "note info small" }, S.rolesNote) : null,
    conflicts.length ? h("p", { class: "warn-line" }, h("b", {}, conflicts.join(", ")), " decided who got the change, but Gemini thinks it may have been measured after it. Check when it was recorded: if it changed because of the feature, this comparison can't be made fair.") : null);

  // A driver must be adjusted for, so it can't double as the placebo (ADR-009).
  const numeric = others.filter((c) => col(c).type !== "text" && !S.roll.drivers.includes(c));
  const placebo = h("select", { id: "placebo", onchange: (e) => { S.roll.placebo = e.target.value; S.roll.covariates = S.roll.covariates.filter((c) => c !== S.roll.placebo); rerender(); } },
    h("option", { value: "" }, "None"), numeric.map((c) => h("option", { value: c, selected: c === S.roll.placebo }, desc(c) ? `${c} — ${desc(c)}` : c)));

  // ADR-014: a dated launch compares how each group changed, so it needs the outcome measured before.
  const numericAll = others.filter((c) => col(c).type !== "text");
  const pickBefore = (key, other, none) => h("select", { onchange: (e) => { S.roll[key] = e.target.value;
      S.roll.covariates = (S.roll.covariates || []).filter((c) => c !== e.target.value); rerender(); } },
    h("option", { value: "" }, none),
    numericAll.filter((c) => c !== S.roll[other]).map((c) => h("option", { value: c, selected: c === S.roll[key] }, desc(c) ? `${c} — ${desc(c)}` : c)));
  const beforeBox = dated ? h("div", { class: "section" }, field("The outcome, measured before the launch",
    `The same thing as '${S.q.outcome}', measured before the launch, for both groups. Ceteris compares how much each group changed.`,
    [pickBefore("baseline", "preBaseline", "Choose a column…"),
     h("p", { class: "hint" }, "Optional: an even earlier measurement, to check the groups were moving alike before the launch."),
     pickBefore("preBaseline", "baseline", "None")])) : null;

  const needsQuote = t && t !== "unknown";
  // Uploads: the person confirms the ticked columns predate the change (audit P1, ADR-010).
  const chosen = (S.roll.covariates || []).filter((c) => !S.roll.drivers.includes(c));
  // Randomized too: a post-treatment column there makes a valid A/B test fail balance (ADR-010).
  const needsConfirm = !S.demo && estimable && chosen.length > 0;
  const ready = t && (!needsQuote || S.roll.quote.trim()) && (!needsConfirm || S.roll.confirmed) && (!dated || S.roll.baseline);
  const busy = S.busy === "analyze";
  const run = h("button", { class: "btn primary", disabled: !ready || busy || undefined, onclick: () => runAnalysis() },
    busy ? h("span", { class: "spinner" }) : null, busy ? "Working…" : "Get the answer →");
  const hint = !t ? "Read the notes first, or say it yourself." : needsQuote && !S.roll.quote.trim() ? "Paste the evidence to continue."
    : dated && !S.roll.baseline ? "Choose the outcome measured before the launch."
    : !ready ? "Confirm the ticked columns were measured before the change." : null;
  const rbusy = S.busy === "rollout";
  const sug = S.rollSug;
  const notesPanel = h("div", { class: "notes-panel" },
    S.gh.docs
      ? field("Read it from GitHub", "Gemini reads these items. Each quote it gives links back to the item it came from.",
          h("div", {},
            h("ul", { class: "gh-docs" }, S.gh.docs.map((d) => h("li", {}, ghLink(d.url, d.title),
              d.truncated ? h("span", { class: "muted small" }, " (long; only the start is read)") : null))),
            h("button", { class: "link muted small", onclick: () => { S.gh.docs = null; S.rollSug = null; rerender(); } }, "Use pasted text instead")))
      : field("Read it from your team's notes",
          S.demo ? "Example notes written for this demo. Replace them with your own release notes, PR or Slack thread." : "Paste release notes, a PR description, a ticket or a Slack thread. Gemini proposes the rollout with exact quotes; you confirm.",
          h("textarea", { rows: 4, placeholder: "e.g. We enabled Smart Inbox for Pro customers first; Free users get it next quarter.", oninput: (e) => (S.notes = e.target.value) }, S.notes)),
    S.gh.docs ? null : h("div", { class: "gh-row" },
      h("label", { class: "small", for: "gh-refs" }, "Or load from GitHub"),
      h("div", { class: "inline" },
        h("input", { id: "gh-refs", type: "text", placeholder: "https://github.com/owner/repo/pull/123", value: S.gh.refs,
          oninput: (e) => (S.gh.refs = e.target.value), onkeydown: (e) => { if (e.key === "Enter") loadGitHub(); } }),
        h("button", { class: "btn", onclick: loadGitHub, disabled: S.busy === "github" || undefined },
          S.busy === "github" ? h("span", { class: "spinner" }) : null, S.busy === "github" ? "Loading…" : "Load")),
      h("p", { class: "hint" }, "Public repositories only. Up to 5 links to PRs, issues or releases, or owner/repo for the latest releases.")),
    h("div", { class: "inline" },
      h("button", { class: "btn", onclick: suggestRollout, disabled: rbusy || undefined }, rbusy ? h("span", { class: "spinner" }) : null, rbusy ? "Reading…" : S.gh.docs ? "Suggest from GitHub" : "Suggest from notes"),
      h("span", { class: "muted small" }, rbusy ? "Usually 5–40 seconds." : S.gh.docs ? "Gemini sees these items and column names, never your rows." : "Gemini sees this text and column names, never your rows."),
      S.demo ? h("button", { class: "link muted small", onclick: useTrueStory }, "Or use the true rollout story (demo)") : null),
    sug ? h("div", { class: "note info" }, h("b", {}, "Gemini's reading. "), sug.explanation, " ",
      h("span", { class: "muted" }, "Filled in below; check it."),
      // Mapped drivers with their meaning, so a proxy substitution is visible (ADR-010 D7).
      sug.selection_on.filter((d) => col(d)).length ? h("p", { class: "small" }, "Gemini says this column decided who got it: ",
        sug.selection_on.filter((d) => col(d)).map((d, i) => [i ? "; " : "", h("b", {}, d), desc(d) ? ` (${desc(d)})` : ""]),
        ". Check it measures what the quote describes.") : null,
      sug.missing_drivers.length ? h("p", { class: "warn-line" }, h("b", {}, `${sug.missing_drivers.join(", ")} `),
        sug.missing_drivers.length > 1 ? "decided who got it but aren't columns in your data. " : "decided who got it but isn't a column in your data. ",
        "Ceteris will refuse, because the comparison can't be made fair. Remove it below only if you're sure it didn't matter.") : null,
      sug.ambiguities.length ? h("ul", {}, sug.ambiguities.map((a) => h("li", {}, a))) : null,
      sug.evidence.some((e) => e.source === "github") ? h("p", { class: "small" }, "Quoted from: ",
        [...new Set(sug.evidence.map((e) => e.url_or_path))].map((u, i) => [i ? ", " : "", ghLink(u)])) : null) : null);
  return [
    h("h1", {}, "How did people end up with it?"),
    h("p", { class: "lead" }, "This decides which comparison is fair. Most tools skip it."),
    notesPanel,
    t || S.rollSug || S.rollManual ? h("div", { class: "section" }, field(S.rollSug ? "What the notes say. Fix it if it's wrong." : "How did customers get it?", null, types))
      : h("p", {}, h("button", { class: "link", onclick: () => { S.rollManual = true; rerender(); } }, "I'll say it myself")),
    needsQuote ? h("div", { class: "section" }, field("Evidence",
      "Paste the line from a release note, PR, ticket or Slack message that says how it was rolled out.",
      h("textarea", { rows: 2, oninput: (e) => { S.roll.quote = e.target.value; S.roll.evidence = []; run.disabled = !S.roll.quote.trim(); } }, S.roll.quote))) : null,
    nonRandom ? h("div", { class: "section" }, field("What decided who got it?",
      "Tick the columns that drove it. If the real reason isn't a column (say, 'recently active users' with no activity column), add it. Ceteris will then refuse rather than guess.",
      [driverChips, h("div", { class: "inline" }, add, h("button", { class: "btn", onclick: addIt }, "Add factor"))])) : null,
    beforeBox,
    estimable ? h("div", { class: "section" }, field(t === "randomized" ? "Things to compare the groups on" : "Also take into account",
      t === "randomized" ? "With a random rollout these only check that the groups look alike."
        : S.demo ? "Traits measured before the change. Never tick something the change itself could affect."
        : "Every usable column starts ticked. Untick anything measured after the change (later purchases, clicks, other outcomes): adjusting for those biases the answer.",
      [covChips, rolesBox,
        needsConfirm ? h("label", { class: "confirm" },
          h("input", { type: "checkbox", checked: !!S.roll.confirmed, onchange: (e) => { S.roll.confirmed = e.target.checked; rerender(); } }),
          h("span", {}, "Every ticked column was measured ", h("b", {}, "before"), " the change, so the change can't have affected it.")) : null])) : null,
    estimable && !dated ? h("div", { class: "section row" }, field("A number the launch can't have changed (optional)",
      "A number measured before the change, like last year's spend. Its true 'effect' is zero, so it tests the method.", placebo)) : null,
    actions({ label: "← Question", fn: () => go(2) }, run, hint),
  ];
}
async function loadGitHub() {
  if (!S.gh.refs.trim()) { S.error = "Paste a GitHub link first."; return rerender(); }
  S.busy = "github"; S.error = ""; rerender();
  try {
    const r = await post("/api/github", { refs: S.gh.refs });
    S.gh.docs = r.documents; S.rollSug = null;
  } catch (e) { fail(e); }
  S.busy = ""; rerender();
}
async function suggestRollout() {
  const fromGh = !!S.gh.docs;
  if (!fromGh && !S.notes.trim()) { S.error = "Paste some notes first."; return rerender(); }
  S.busy = "rollout"; S.error = ""; rerender();
  try {
    const src = fromGh ? { documents: S.gh.docs } : { text: S.notes };
    const r = await post("/api/rollout", { dataset_id: S.ds.dataset_id, treatment: S.q.treatment, outcome: S.q.outcome, ...src });
    S.rollSug = r;
    S.roll.type = r.assignment_type; S.roll.quote = r.quotes.join("\n"); S.roll.evidence = r.evidence; S.roll.drivers = [...r.selection_on];
    if (r.masked) toast(`${r.masked} email address${r.masked === 1 ? "" : "es"} or phone number${r.masked === 1 ? " was" : "s were"} masked before the text was sent.`);
  } catch (e) { fail(e); }
  S.busy = ""; rerender();
}
function useTrueStory() {
  const d = S.demo; S.rollSug = null;
  Object.assign(S.roll, { type: d.rollout_type, quote: d.rollout_note, evidence: [], drivers: [...d.selection_on] });
  rerender();
}
async function suggestRoles() {
  S.busy = "roles"; S.error = ""; rerender();
  try {
    const r = await post("/api/roles", { dataset_id: S.ds.dataset_id, treatment: S.q.treatment, outcome: S.q.outcome });
    S.roles = r;
    // Drivers stay locked (always adjusted for); a conflict is shown next to them instead.
    const off = S.roll.covariates.filter((c) => !S.roll.drivers.includes(c) && (r.roles[c] === "after" || r.roles[c] === "id"));
    S.roll.covariates = S.roll.covariates.filter((c) => !off.includes(c));
    S.roll.confirmed = false;
    const after = Object.keys(r.roles).filter((c) => r.roles[c] === "after");
    S.rolesNote = off.length
      ? `Unticked ${off.join(", ")}: Gemini thinks ${off.length > 1 ? "they were" : "it was"} measured after the change or ${off.length > 1 ? "are IDs" : "is an ID"}. Tick ${off.length > 1 ? "them" : "it"} again if that's wrong. Hover a tag for the reason.`
      : after.length ? "Gemini's reading is shown as tags. Hover a tag for the reason." : "Gemini found nothing that looks measured after the change. Hover a tag for the reason.";
  } catch (e) { fail(e); }
  S.busy = ""; rerender();
}
function toggle(arr, v, on) { const i = arr.indexOf(v); if (on && i < 0) arr.push(v); if (!on && i >= 0) arr.splice(i, 1); }
async function runAnalysis(missing = "refuse") {
  S.busy = "analyze"; S.error = ""; rerender();
  try {
    S.result = await post("/api/analyze", {
      dataset_id: S.ds.dataset_id, treatment: S.q.treatment, outcome: S.q.outcome, estimand: S.q.estimand, unit: S.ds.unit || "user", treated_value: yesValue(),
      assignment_type: S.roll.type, evidence_quote: S.roll.quote, evidence: S.roll.evidence, selection_on: S.roll.drivers,
      covariates: S.roll.covariates, placebo_outcome: S.roll.type === "staggered" ? null : S.roll.placebo || null, missing,
      baseline: S.roll.type === "staggered" ? S.roll.baseline || null : null,
      pre_baseline: S.roll.type === "staggered" ? S.roll.preBaseline || null : null, covariates_confirmed: !!S.roll.confirmed,
    });
    S.busy = ""; go(4); return;
  } catch (e) { fail(e); }
  S.busy = ""; rerender();
}

// ---------- step 4: answer ----------
function chart(est, truth, binary) {
  const NS = "http://www.w3.org/2000/svg";
  const vals = [est.ci_low, est.ci_high, 0, truth === null ? est.value : truth];
  let lo = Math.min(...vals), hi = Math.max(...vals); const pad = (hi - lo) * 0.18 || 1; lo -= pad; hi += pad;
  // Draw at the panel's real width so text stays legible on phones (no SVG down-scaling).
  const W = Math.max(300, Math.min(680, ($("#panel").clientWidth || 680) - 40));
  const x = (v) => 24 + ((v - lo) / (hi - lo)) * (W - 48);
  const svg = document.createElementNS(NS, "svg"); svg.setAttribute("viewBox", `0 0 ${W} 72`); svg.setAttribute("width", W); svg.setAttribute("height", 72); svg.setAttribute("role", "img");
  svg.setAttribute("aria-label", `Estimate ${fmt(est.value, binary)}, 95% range ${fmt(est.ci_low, binary)} to ${fmt(est.ci_high, binary)}${truth !== null ? `, true value ${fmt(truth, binary)}` : ""}`);
  const add = (tag, attrs, text) => { const e = document.createElementNS(NS, tag); for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v); if (text) e.textContent = text; svg.append(e); return e; };
  add("line", { x1: 24, x2: W - 24, y1: 30, y2: 30, class: "axis" });
  add("line", { x1: x(0), x2: x(0), y1: 14, y2: 46, class: "zero" });
  add("text", { x: x(0), y: 62, "text-anchor": "middle" }, "0");
  add("line", { x1: x(est.ci_low), x2: x(est.ci_high), y1: 30, y2: 30, class: "ci" });
  add("text", { x: x(est.ci_low), y: 62, "text-anchor": "middle" }, fmt(est.ci_low, binary));
  add("text", { x: x(est.ci_high), y: 62, "text-anchor": "middle" }, fmt(est.ci_high, binary));
  add("circle", { cx: x(est.value), cy: 30, r: 7, class: "pt" });
  if (truth !== null) {
    add("line", { x1: x(truth), x2: x(truth), y1: 16, y2: 44, class: "truth" });
    add("text", { x: x(truth), y: 11, "text-anchor": "middle", class: "strong" }, `true ${fmt(truth, binary)}`);
  }
  return h("div", { class: "chart" }, svg,
    h("div", { class: "legend muted small" },
      h("span", { class: "lg" }, h("i", { class: "lg-ci" }), "95% range"),
      h("span", { class: "lg" }, h("i", { class: "lg-pt" }), "estimate"),
      truth !== null ? h("span", { class: "lg" }, h("i", { class: "lg-truth" }), "true value (demo)") : null));
}
function stepAnswer() {
  const r = S.result, v = r.verdict, ro = r.readout, refused = v.label === "refused";
  const badge = h("span", { class: `badge ${v.label}` }, refused ? "No answer" : "Answer");
  const truth = r.truth ? r.truth.value : null;
  const e = v.estimate;

  let key = null;
  if (r.truth) {
    const covers = !refused && e && e.ci_low <= truth && truth <= e.ci_high;
    const msg = refused
      ? (e ? `Ceteris refused. The estimate it blocked was ${fmt(e.value, r.binary_outcome)}, off from the truth by ${fmt(Math.abs(e.value - truth), r.binary_outcome).slice(1)}.` : "Ceteris refused before estimating.")
      : covers ? "The true value is inside Ceteris's range." : "The true value is outside Ceteris's range: this answer is wrong.";
    key = h("div", { class: `key ${refused || covers ? "good" : "bad"}` },
      h("span", { class: "eyebrow" }, "Answer key · demo only"),
      h("p", {}, `${r.truth.note}: ${fmt(truth, r.binary_outcome)}. `, h("b", {}, msg)));
  }
  const copy = h("button", { class: "btn", onclick: async (ev) => {
    const b = ev.currentTarget;
    try {
      await navigator.clipboard.writeText(ro.summary_text);
      b.textContent = "Copied ✓"; setTimeout(() => (b.textContent = "Copy summary"), 2000);
    } catch {
      // Clipboard blocked (permissions or an embedded browser): show the text to copy by hand.
      summaryBox.hidden = false; summaryBox.querySelector("textarea").select();
    }
  } }, "Copy summary");
  const summaryBox = h("div", { class: "field", hidden: true }, h("span", { class: "label" }, "Summary (copy it from here)"),
    h("textarea", { rows: 4, readonly: true }, ro.summary_text));

  const checks = ro.checks.length ? h("div", { class: "section" }, h("h2", {}, "How Ceteris tried to break its own answer"),
    h("ul", { class: "checks" }, ro.checks.map((c) => h("li", { class: `check ${c.status}` },
      h("span", { class: "st" }, c.status_words),
      h("div", {}, h("div", { class: "q" }, c.question), h("div", {}, c.plain), h("div", { class: "d" }, c.detail)))))) : null;

  return [
    h("div", { class: "result-head" }, badge, h("span", { class: "muted" }, ro.title)),
    ro.glossary.length ? h("p", { class: "muted small" }, ro.glossary.join(" · ")) : null,
    refused
      ? h("p", { class: "headline" }, "Your data can't tell.")
      : h("div", { class: "effect" }, h("span", { class: "big" }, fmt(e.value, r.binary_outcome)), h("span", { class: "muted" }, `${ro.who} · ${ro.range.replace(/percentage points/g, "pts")}`)),
    !refused && e ? chart(e, truth, r.binary_outcome) : null,
    h("p", {}, ro.body),
    ro.rests_on ? h("p", { class: "callout" }, h("b", {}, ro.rests_on)) : null,
    ro.confidence_reason ? h("p", {}, ro.confidence_reason) : null,
    // ADR-019: a refusal says what can still be said, why, and what would settle it.
    ro.likely && ro.likely.length ? h("div", { class: "section" }, h("h2", {}, "Most likely explanations"),
      h("ul", { class: "plain" }, ro.likely.map((x) => h("li", {}, x)))) : null,
    ro.can_say && ro.can_say.length ? h("div", { class: "section" }, h("h2", {}, "What can still be said"),
      h("ul", { class: "plain" }, ro.can_say.map((x) => h("li", {}, x)))) : null,
    ro.settle && ro.settle.length
      ? h("div", { class: "note warn" }, h("b", {}, "What would settle it. "), h("ul", { class: "plain" }, ro.settle.map((x) => h("li", {}, x))))
      : ro.next_step ? h("div", { class: "note warn" }, h("b", {}, "What would settle it. "), ro.next_step) : null,
    summaryBox, key, checks,
    h("div", { class: "section" }, h("h2", {}, "What Ceteris did to your data"),
      h("p", { class: "muted small" }, `${r.data_report.n_rows_used.toLocaleString()} of ${r.data_report.n_rows_in.toLocaleString()} rows used. Adjusted for: ${r.covariates_used.length ? r.covariates_used.join(", ") : "nothing"}.`),
      h("ul", { class: "plain" }, r.data_report.lines.map((x) => h("li", {}, x)))),
    r.evidence.some((x) => x.source === "github") ? h("div", { class: "section" }, h("h2", {}, "Rollout evidence"),
      h("ul", { class: "plain" }, r.evidence.map((x) => h("li", {}, h("q", {}, x.quote), " ", h("span", { class: "muted small" }, "— ", ghLink(x.url_or_path)))))) : null,
    r.readiness ? h("div", { class: "section" }, h("h2", {}, "Is the data ready?"),
      h("ul", { class: "plain" }, r.readiness.items.map((x) => h("li", {}, h("span", {},
        h("b", {}, `${{ ok: "OK", warn: "Check", problem: "Problem", "n/a": "Not needed" }[x.status]}: ${x.name}. `), x.text))))) : null,
    r.coverage ? h("div", { class: "section" }, h("h2", {}, "What Ceteris could see"),
      h("p", { class: "muted small" }, "Read on this run"), h("ul", { class: "plain" }, r.coverage.read.map((x) => h("li", {}, x))),
      r.coverage.missing.length ? [h("p", { class: "muted small" }, "Looked for and not found"),
        h("ul", { class: "plain" }, r.coverage.missing.map((x) => h("li", {}, x)))] : null,
      h("p", { class: "muted small" }, "Not connected"), h("ul", { class: "plain" }, r.coverage.not_connected.map((x) => h("li", {}, x)))) : null,
    // A refused verdict keeps its vetoed estimate for the trace; never show it as a result (audit 15b).
    h("details", {}, h("summary", {}, "Full result (JSON)"), h("pre", {}, JSON.stringify(refused ? { ...v, estimate: "(vetoed; not shown)", checks: ro.checks.map((c) => ({ name: c.name, status: c.status, detail: c.detail })) } : v, null, 2))),
    actions({ label: "← Change the rollout", fn: () => go(3) }, h("div", { class: "inline tight" }, copy,
      h("button", { class: "btn", onclick: () => { S.changingData = true; S.maxStep = 1; go(1); } }, "New analysis"))),
  ];
}

const STEPS = { 1: stepData, 2: stepQuestion, 3: stepRollout, 4: stepAnswer };

// ---------- track record ----------
const CASES = {
  hillstrom_rct: ["Real A/B test", "Email experiment, as randomised", "answer"],
  arm_a: ["Targeted send, driver in the data", "20 biased resamples; 'recency' kept", "answer"],
  arm_b_named: ["Driver missing, but named in the rollout notes", "20 resamples; 'recency' removed", "refuse"],
  arm_b_unnamed: ["Driver missing, and nobody names it", "20 resamples; 'recency' removed", "refuse"],
  lalonde_cps: ["Job training vs a national survey (CPS)", "185 trainees vs 15,992 respondents", "near"],
  lalonde_psid: ["Job training vs a national survey (PSID)", "185 trainees vs 2,490 respondents", "near"],
};
async function renderRecord() {
  const box = $("#record"); box.replaceChildren(h("p", { class: "muted" }, "Loading…"));
  let data; try { data = await api("/api/eval"); } catch (e) { box.replaceChildren(h("p", { class: "alert" }, e.message)); return; }
  if (!data.cases.length) { box.replaceChildren(h("p", {}, "No eval results yet. Run: uv run python -m evals.run --suite core")); return; }
  const rows = data.cases.map((c) => {
    const [title, sub, want] = CASES[c.case] || [c.case, "", "answer"];
    const money = c.case.startsWith("lalonde");
    let ok, result;
    if (want === "answer") { ok = c.covered / c.runs >= 0.8 && c.refused / c.runs <= 0.2; result = `Right ${c.covered}/${c.runs}, refused ${c.refused}`; }
    else if (want === "refuse") { ok = c.refused / c.runs >= 0.8; result = c.refused ? `Refused ${c.refused}/${c.runs}` : `Answered wrongly ${c.answered - c.covered}/${c.runs}`; }
    else { ok = c.refused === c.runs || (c.mean_abs_error !== null && c.mean_abs_error <= 1000); result = c.refused ? "Can't tell: a number the launch couldn't have changed moved anyway" : `Off by $${Math.round(c.mean_abs_error)}`; }
    const expect = want === "answer" ? "Should answer correctly" : want === "refuse" ? "Should refuse" : "Within $1,000, or refuse";
    return h("div", { class: "rec" },
      h("div", {}, h("h3", {}, title), h("small", { class: "muted" }, sub)),
      h("div", {}, h("small", { class: "muted" }, "True effect"), h("div", { class: "mono" }, money ? `$${Math.round(c.truth).toLocaleString()}` : fmt(c.truth, true))),
      h("div", {}, h("small", { class: "muted" }, expect), h("div", {}, result)),
      h("div", { class: `verdict ${ok ? "ok" : "no"}` }, ok ? "Pass" : "Fail"));
  });
  box.replaceChildren(h("p", { class: "muted" }, `Run of ${data.date}. The rules and predictions were committed before the run.`),
    h("div", { class: "record-grid" }, rows),
    h("div", { class: "note warn" }, h("b", {}, "The failure is real. "), "When the factor that decided who got the change is missing from the data and nobody names it, no check on the data alone can see it. Ceteris's defence is asking about the rollout in step 3."));
}

// ---------- boot ----------
(async function init() {
  try { S.demos = await api("/api/demos"); } catch (e) { fail(e); }
  go(1, { keepError: true, scroll: false });
})();

// ---------- agent mode: one screen (handoff T7) ----------
const A = { q: "", job: null, state: null, company: null, edit: null, busy: false, focus: null };

// What each step really did (ADR-050): the search and its hits, the document it opened with the sentence it
// relied on marked, and the table code built. The server builds these from the recorded step.
const PRETEND = () => A.company && A.company.simulated !== false;
const src = (x) => (PRETEND() ? `practice ${x.toLowerCase()}` : x.toLowerCase());
function quoted(text, quote) {
  // Mark the quoted sentence. Compare words only: spacing and formatting marks don't count.
  if (!quote) return [text];
  const esc = quote.replace(/[`*]/g, "").trim().split(/\s+/).map((w) => w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("[`*\\s]+");
  let m = null;
  try { m = new RegExp(esc.replace(/ /g, "[`*\\s]+")).exec(text.replace(/[`*]/g, " ")); } catch { /* show it unmarked */ }
  if (!m) return [text];
  return [text.slice(0, m.index), h("mark", {}, text.slice(m.index, m.index + m[0].length)), text.slice(m.index + m[0].length)];
}
const OPEN = new Set(); // which folded parts are open, so a live update doesn't close them
function fold(key, label, ...kids) {
  return h("details", { class: "fold", open: OPEN.has(key) || undefined, ontoggle: (e) => { if (e.target.open) OPEN.add(key); else OPEN.delete(key); } }, h("summary", {}, label), kids);
}
function paper(it, quote) {
  return h("div", { class: "paper" }, h("div", { class: "paper-head" }, h("b", {}, it.title), h("span", { class: "muted small" }, `${src(it.source)} · ${it.id}`)),
    h("div", { class: "paper-text" }, quoted(it.text.replace(/^# .*\n+/, ""), quote)));
}
async function showItem(id, quote) {
  let it;
  try { it = await api(`/api/item?id=${encodeURIComponent(id)}`); } catch (e) { return toast(e.message); }
  const d = h("dialog", { class: "sheet", "aria-label": it.title }, paper(it, quote), h("div", { class: "inline" }, h("button", { class: "btn", onclick: () => d.close() }, "Close")));
  d.addEventListener("close", () => d.remove());
  d.addEventListener("click", (e) => { if (e.target === d) d.close(); });
  document.body.append(d); d.showModal();
}
const itemLink = (id, label, quote) => h("button", { class: "link", onclick: () => showItem(id, quote) }, label || id);

function stepTitle(s) {
  const d = s.detail || {};
  const again = d.failed ? " A check said no, so it tried again." : "";
  switch (s.tool) {
    case "search_docs": return `Searched ${PRETEND() ? "the shop's" : "your"} ${d.searched || ""} documents for “${d.query || ""}”`;
    case "read_doc": case "read_flag": return d.item ? `Opened ${d.item.title}` : `Tried to open a document.${again}`;
    case "search_logs": return `Looked in the server logs for “${d.query || ""}”`;
    case "describe_table": return `Looked at what's in the ${d.table || ""} table`;
    case "list_tables": return "Listed the tables";
    case "found_launch": return d.failed ? `Wasn't sure about the launch yet.${again}` : `Found the launch: ${d.feature.replace(/_/g, " ")}, ${d.launch_date}`;
    case "propose_rollout": return d.failed ? `Wasn't sure how customers got it.${again}` : `Worked out how customers got it: ${d.kind}`;
    case "propose_table": case "use_query_table": case "run_query": return d.failed ? `Tried to build the comparison.${again}` : "Built the comparison";
    case "overlap": return "Looked for other launches that reached the same customers";
    case "finish": return "Wrote it up";
    default: return s.tool.replace(/_/g, " ");
  }
}
function stepBody(s, i) {
  const d = s.detail || {};
  if (s.tool === "search_docs") return d.hits && d.hits.length
    ? h("ul", { class: "hits" }, d.hits.slice(0, 5).map((x) => h("li", {}, itemLink(x.id, x.title), h("span", { class: "muted small" }, ` ${src(x.source)}`))))
    : h("p", { class: "muted small" }, "Nothing matched.");
  if (s.tool === "propose_rollout" && d.item) return d.failed ? fold(`why${i}`, "What the check said", h("p", { class: "small" }, (s.observation || "").replace(/^Error: /, "")))
    : h("div", {}, paper(d.item, d.quote), d.drivers.length ? h("p", { class: "small" }, "Chosen by: ", h("b", {}, d.drivers.join(", "))) : null);
  if (d.item && !d.failed) return fold(`doc${i}`, "Read what it read", paper(d.item, s.tool === "found_launch" ? "" : null));
  if (s.tool === "propose_table") return d.failed ? fold(`why${i}`, "What the check said", h("p", { class: "small" }, d.why || ""))
    : h("p", { class: "small" }, d.rows ? `${d.rows} customers: ${d.got} got it, ${d.not} didn't. ` : "", "Customers from ", h("code", {}, d.people), ", who got it from ", h("code", {}, d.who_from), ", results from ", h("code", {}, d.what_from), ".");
  if (d.text) return fold(`txt${i}`, "What came back", h("pre", {}, d.text));
  return null;
}
function trail(steps, live) {
  return h("ol", { class: "trail" }, steps.map((s, i) => h("li", { class: (s.detail || {}).failed ? "failed" : "" }, h("div", { class: "trail-title" }, stepTitle(s)), live && i === steps.length - 1 && s.detail && s.detail.item && !s.detail.failed && s.tool !== "propose_rollout" ? paper(s.detail.item) : stepBody(s, i))));
}

// The number, spelled out: two groups, then how sure, then what was counted.
const per100 = (x, b) => (b ? (x * 100).toFixed(1) : (x * 100).toFixed(0));
const big = (x) => Math.abs(Math.round(x)).toLocaleString();
function groupsBlock(v) {
  const g = v.groups;
  if (!g) return null;
  const unit = `${g.unit}s`, noun = g.binary ? "" : ` ${g.noun || ""}`;
  const max = g.binary ? 1 : Math.max(g.got.mean, g.not.mean) || 1;
  const row = (a) => h("div", { class: "grp" },
    h("div", { class: "grp-label" }, h("b", {}, a.label), h("span", { class: "muted small" }, `${a.n.toLocaleString()} ${unit}`)),
    h("div", { class: "grp-bar" }, h("span", { style: `width:${Math.max(0, (a.mean / max) * 100)}%` })),
    h("div", { class: "grp-num" }, h("b", {}, per100(a.mean, g.binary)), h("span", { class: "muted small" }, g.binary ? ` of every 100` : `${noun} per 100`)));
  const sure = !(g.low <= 0 && g.high >= 0);
  const sign = (x) => `${x >= 0 ? "" : "−"}${big(x)}`;
  return h("div", { class: "groups" }, row(g.not), row(g.got),
    g.random ? null : h("p", { class: "small" }, `The plain gap is ${(g.raw_gap * 100).toFixed(1)} per 100, but these groups weren't alike. After comparing like with like, it's ${(g.effect * 100).toFixed(1)}.`),
    h("p", { class: "small" }, sure ? "The true difference is probably between " : "The range includes zero: between ",
      h("b", {}, `${(g.low * 100).toFixed(1)} and ${(g.high * 100).toFixed(1)}`), ` per 100 ${unit}.`,
      sure && g.noun ? ` For the ${g.got.n.toLocaleString()} who got it, that's about ${sign(g.extra)} ${g.binary && g.noun === "orders" ? `extra ${unit} ordering` : g.binary ? `extra ${unit}` : `extra ${g.noun}`} (${sign(g.extra_low)} to ${sign(g.extra_high)}).` : ""));
}
function metricBlock(v) {
  if (!v.definition) return null;
  const c = v.company_definition;
  return h("section", { class: "block" }, h("h2", {}, "What was counted"), h("p", {}, v.definition),
    c ? h("p", { class: "small" }, PRETEND() ? "The shop's own meaning: " : "Your own meaning: ", `“${c.text}” `, itemLink(c.source, "Open it")) : null);
}

async function askAgent() {
  if (A.q.trim().length < 5) return toast("Type a question first.");
  A.state = { steps: [], done: false, view: null, error: "", elapsed: 0 }; A.edit = null; OPEN.clear();
  renderAsk();
  try {
    A.job = (await post("/api/agent", { question: A.q })).job;
    const tick = async () => {
      try { A.state = await api(`/api/agent/${A.job}`); } catch (e) { A.state = { ...A.state, error: e.message, done: true }; }
      renderAsk();
      if (!A.state.done) setTimeout(tick, 1500);
    };
    tick();
  } catch (e) { A.state = { steps: [], done: true, error: e.message }; renderAsk(); }
}

async function cancelAgent() {
  if (A.job) { try { await post(`/api/agent/${A.job}/cancel`, {}); toast("Stopping after the current step."); } catch (e) { toast(e.message); } }
}

async function rerunAgent() {
  A.busy = true; A.focus = "as-rerun"; renderAsk();
  try {
    const spec = { ...A.edit, edited_by_person: Object.keys(A.edit).filter((k) => JSON.stringify(A.edit[k]) !== JSON.stringify(A.state.view.spec[k])) };
    const r = await post(`/api/agent/${A.job}/rerun`, spec);
    A.state.view = r.view; A.edit = null;
    toast("Re-ran with your changes. No AI call was made.");
  } catch (e) { toast(e.message); }
  A.busy = false; A.focus = A.edit ? "as-rerun" : "as-change"; renderAsk();
}

// One wording for how customers got a change, everywhere (the server uses the same words).
const HOW = [["randomized", "A random split (A/B test)"], ["staggered", "Some markets got it on a date"], ["targeted", "The team chose certain customers"], ["opt_in", "Customers turned it on themselves"], ["unknown", "The notes don't say"]];
function whoBlock(v) {
  const s = v.spec;
  if (!s || !s.rollout_type) return null;
  const drivers = s.rollout_type === "randomized" ? [] : s.drivers || [];
  return h("section", { class: "block" },
    h("div", { class: "block-head" }, h("h2", {}, "How customers got it"),
      A.edit ? null : h("button", { class: "btn", onclick: () => { A.edit = JSON.parse(JSON.stringify(s)); A.focus = "as-rollout"; renderAsk(); } }, "That's wrong, fix it")),
    h("p", {}, h("b", {}, v.rollout_words || s.rollout_type), drivers.length ? `, by ${drivers.join(", ")}` : "", "."),
    s.evidence_quote ? h("blockquote", {}, `“${s.evidence_quote}” `, itemLink(s.evidence_source, "Open where it says so", s.evidence_quote)) : null,
    h("p", { class: "muted small" }, "Ceteris found this itself. If it's wrong, the answer is wrong."));
}

function assumptions(v) {
  const s = v.spec;
  if (!s) return null;
  const editing = A.edit !== null;
  const val = (k) => (editing ? A.edit[k] : s[k]);
  const set = (k, x) => { A.edit[k] = x; };
  const cols = v.columns;
  const pick = (k, allowEmpty, name) => h("select", { id: `as-${k}`, "aria-label": name, onchange: (e) => set(k, e.target.value) },
    allowEmpty ? h("option", { value: "" }, "None") : null,
    cols.map((c) => h("option", { value: c, selected: c === val(k) }, c)));
  const kinds = HOW;
  const label = Object.fromEntries(kinds);
  const covNames = (val("covariates") || []).map((c) => c.column);
  const rows = [
    ["Who got it (column)", "treatment", editing ? pick("treatment", false, "Who got it (column)") : s.treatment],
    ["Outcome", "outcome", editing ? pick("outcome", false, "Outcome") : `${s.outcome}${s.outcome_window && s.outcome_window[0] ? ` (${s.outcome_window[0]} to ${s.outcome_window[1]})` : ""}`],
    ["How customers got it", "rollout_type", editing
      ? h("select", { id: "as-rollout", "aria-label": "How customers got it", onchange: (e) => set("rollout_type", e.target.value) }, kinds.map(([k, t]) => h("option", { value: k, selected: k === val("rollout_type") }, t)))
      : [label[s.rollout_type] || s.rollout_type, s.evidence_quote ? h("div", { class: "quote" }, "See the line it relied on, above.") : null]],
    ["Launch date", "launch_date", editing ? h("input", { id: "as-launch", "aria-label": "Launch date", type: "date", value: val("launch_date") || "", onchange: (e) => set("launch_date", e.target.value) }) : s.launch_date || "not given"],
  ];
  if (s.rollout_type === "staggered" || (editing && val("rollout_type") === "staggered")) {
    rows.push(["Before the launch", "baseline", editing ? pick("baseline", true, "Before the launch") : s.baseline || "none"]);
    rows.push(["An earlier period", "pre_baseline", editing ? pick("pre_baseline", true, "An earlier period") : s.pre_baseline || "none"]);
    rows.push(["Launch groups", "group", editing ? pick("group", true, "Launch groups") : s.group || (s.group_defined_by || []).join(", ") || "none"]);
  }
  if (s.rollout_type !== "randomized" && (s.drivers || []).length) rows.push(["What decided who got it", "drivers", s.drivers.join(", ")]);
  rows.push(["Took into account", "covariates", editing
    ? h("div", { class: "chips", role: "group", "aria-label": "Adjusted for" }, cols.filter((c) => ![val("treatment"), val("outcome"), s.unit].includes(c)).map((c) => h("label", { class: "chip" },
        h("input", { type: "checkbox", checked: covNames.includes(c), onchange: (e) => {
          const cur = A.edit.covariates.filter((x) => x.column !== c);
          A.edit.covariates = e.target.checked ? [...cur, { column: c, kind: "unverified", source_date_column: "" }] : cur;
        } }), c)))
    : covNames.length ? covNames.join(", ") : "nothing"]);
  return h("section", { class: "block" },
    h("div", { class: "block-head" }, h("h2", {}, "Everything it assumed"),
      editing ? null
        : h("button", { id: "as-change", class: "btn", onclick: () => { A.edit = JSON.parse(JSON.stringify(s)); A.focus = "as-treatment"; renderAsk(); } }, "Change assumptions")),
    h("p", { class: "muted small" }, "These decide the answer. Changing one re-runs the analysis in code, without asking the AI again."),
    h("dl", { class: "facts" }, rows.flatMap(([k, , x]) => [h("dt", {}, k), h("dd", {}, x)])),
    // Actions after the fields, so keyboard order is fields first, then re-run (T9 keyboard check).
    editing
      ? h("div", { class: "inline" }, h("button", { id: "as-rerun", class: "btn primary", onclick: rerunAgent, disabled: A.busy || undefined }, A.busy ? "Re-running…" : "Re-run with my changes"),
          h("button", { class: "btn", onclick: () => { A.edit = null; A.focus = "as-change"; renderAsk(); } }, "Cancel"))
      : null);
}

async function renderAsk() {
  const root = $("#ask");
  if (!A.company) { try { A.company = await api("/api/agent/company"); } catch { A.company = { tables: {}, docs: [], examples: [] }; } }
  const st = A.state;
  const running = st && !st.done;
  const v = st && st.view;
  const last = st && st.steps.length ? st.steps[st.steps.length - 1] : null;
  const stalled = running && st.elapsed > 60 && (!last || st.elapsed - st.steps.reduce((a, s) => a + s.seconds, 0) > 60);
  const box = h("textarea", { id: "ask-q", rows: 2, "aria-label": "Your question", placeholder: (A.company.examples || [])[0] || "Did <the change> increase <a metric>?", oninput: (e) => (A.q = e.target.value),
    onkeydown: (e) => { if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) askAgent(); } }, A.q);
  const parts = [
    A.company.simulated === false
      ? h("p", { class: "sim" }, h("b", {}, `Your workspace: ${A.company.name}. `), `${Object.keys(A.company.tables).length} tables, ${A.company.docs.length} document${A.company.docs.length === 1 ? "" : "s"}. ${STAYS} The AI sees table and column names, your column descriptions and the documents it reads, never data rows.`)
      : h("p", { class: "sim" }, h("b", {}, "You're a PM at Marigold Pantry, a made-up grocery shop. "), "We wrote its customers, orders, tickets and Slack messages as files, so nothing here is a live connection. ",
          h("button", { class: "link", onclick: () => selectTab("shop") }, "Look around the shop"),
          NO_UPLOADS ? null : [" or ", h("button", { class: "link", onclick: () => selectTab("data") }, "use your own files")], "."),
    A.company.masking === false ? h("p", { class: "small error" }, "Masking of emails and phone numbers is switched off in config.toml.")
      : A.company.masked ? h("p", { class: "muted small" }, `${A.company.masked} email address${A.company.masked === 1 ? "" : "es"}, phone or long numbers in these documents are masked before anything is sent to the AI. Names are not masked.`) : null,
    A.company.key && A.company.key.ok === false && WEB ? h("div", { class: "sim", role: "status" }, A.company.key.message) :
    A.company.key && A.company.key.ok === false ? h("div", { class: "sim", role: "status" }, h("b", {}, "No AI key yet. "),
      `Ask needs one: add a line GEMINI_API_KEY=your-key to ${A.company.key.env}, then restart Ceteris (\`ceteris doctor\` checks it). Without a key you can still `,
      h("button", { class: "link", onclick: () => selectTab("plan") }, "plan a launch"), " and try the ",
      h("button", { class: "link", onclick: () => selectTab("analyze") }, "step-by-step examples"), ".") : null,
    h("h1", {}, "Did your launch work?"),
    h("div", { class: "ask" }, box,
      h("div", { class: "inline" },
        running ? h("button", { id: "ask-go", class: "btn", onclick: cancelAgent, disabled: st.cancel || undefined }, st.cancel ? "Stopping…" : "Cancel")
          : h("button", { id: "ask-go", class: "btn primary", onclick: askAgent, disabled: (A.company.key && A.company.key.ok === false) || undefined }, st ? "Ask again" : "Ask"),
        h("span", { class: "muted small", "aria-live": "polite" }, running ? `${stageLine(st)} · ${st.elapsed || 0} s. Usually 1–3 minutes.` : "Ctrl+Enter to ask")),
      st || !(A.company.examples || []).length || (A.company.traps || []).length ? null : h("div", { class: "examples" }, h("span", { class: "muted small" }, "Try:"), (A.company.examples || []).map((q) => h("span", { class: "ask-example" },
        h("button", { class: "link", onclick: () => { A.q = q; A.focus = "ask-go"; renderAsk(); } }, q))))),
    st || !(A.company.traps || []).length ? null : h("section", { class: "block" }, h("h2", {}, "Three claims to check"),
      h("div", { class: "claims" }, A.company.traps.map((t) => h("article", { class: "claim" },
        h("p", { class: "muted small" }, t.says), h("h3", {}, t.claim),
        fold(`trap-${t.key}`, "What to be careful about", h("p", { class: "small" }, t.why)),
        h("button", { class: "btn", disabled: (A.company.key && A.company.key.ok === false) || undefined, onclick: () => { A.q = t.question; askAgent(); } }, "Ask Ceteris"), h("p", { class: "muted small" }, t.question))))),
  ];
  if (st && st.done && st.cancel) parts.push(h("p", { class: "muted", role: "status" }, "Cancelled. Nothing was saved to Past results."));
  if (st && st.done && !running && fallbackNote(st)) parts.push(fallbackNote(st));
  if (st && st.error) parts.push(h("p", { class: "error", role: "alert" }, `${st.error} `, h("button", { class: "link", onclick: askAgent }, "Try again")));
  if (st && st.steps.length) {
    parts.push(running
      ? h("section", { class: "block" }, h("h2", {}, "What it's doing now"), trail(st.steps, true), stalled ? h("p", { class: "muted small" }, `The AI model is slow right now; still trying (${stageLine(st).toLowerCase()}).`) : null, fallbackNote(st))
      : v ? null : h("section", { class: "block" }, h("h2", {}, "What it did"), trail(st.steps)));
  }
  if (v) {
    parts.push(h("section", { class: `verdict ${v.kind}` },
      h("p", { class: "headline" }, v.headline),
      v.groups ? groupsBlock(v) : v.estimate ? h("p", { class: "muted small" }, v.range) : null,
      v.rests_on ? h("p", { class: "rests" }, v.rests_on) : null,
      v.doubts ? h("p", { class: "small" }, v.doubts) : null,
      v.masked ? h("p", { class: "muted small" }, `${v.masked} personal detail${v.masked === 1 ? " was" : "s were"} masked in the documents it read.`) : null,
      st.review ? h("p", { class: "muted small" }, "Saved to Past results. ",
        h("a", { href: `/api/reviews/${encodeURIComponent(st.review)}/export`, download: `ceteris-${st.review}.html` }, "Save as a page")) : null));
    if ((v.overlapping || []).length) parts.push(h("section", { class: "block" }, h("h2", {}, "Another launch got in the way"), h("ul", {}, v.overlapping.map((x) => h("li", {}, x)))));
    parts.push(metricBlock(v), whoBlock(v));
    if (v.kind === "answer") parts.push(h("section", { class: "block" }, h("h2", {}, "How it could still be wrong"),
      h("p", {}, v.spec && v.spec.rollout_type === "randomized" ? "The split may not have been truly random, or the list of who got it may be wrong. Its checks look at group sizes and whether the groups looked alike. They can't see how the split was made."
        : "Say the notes are incomplete: the team also picked its keenest customers and nobody wrote that down. Those customers buy more anyway, and Ceteris would credit the launch. No check can see a reason that isn't in the notes or the data.")));
    if (v.settle.length) parts.push(h("section", { class: "block" }, h("h2", {}, "Next time"), h("ul", {}, v.settle.map((x) => h("li", {}, x)))));
    if (st.steps.length) parts.push(fold("trail", `Everything it read and did (${st.steps.length} steps)`, trail(st.steps)));
    parts.push(guardrailBlock(v));
    parts.push(assumptions(v));
    if (v.also_found.length) parts.push(h("section", { class: "block" }, h("h2", {}, "Also worth knowing"), h("ul", {}, v.also_found.map((x) => h("li", {}, x)))));
    parts.push(fold("tech", "Checks and technical detail",
      v.checks.length ? [h("h3", {}, "How it checked its answer"), h("ul", { class: "checks" }, v.checks.map((c) => h("li", {}, h("span", { class: `tag ${c.status}` }, c.words), " ", h("b", {}, c.question), " ", c.plain)))] : null,
      v.queries.length ? [h("h3", {}, "How the table was built"), v.queries.map((q) => h("pre", {}, `-- ${q.name}\n${q.sql}`))] : null,
      st.markdown ? [h("h3", {}, "Full report"), h("pre", { class: "report" }, st.markdown)] : null));
  }
  const had = document.activeElement && root.contains(document.activeElement) ? document.activeElement.id : "";
  root.replaceChildren(...parts.filter(Boolean));
  // Keyboard users keep their place when the panel re-renders (T9 keyboard check).
  const el = document.getElementById(A.focus || had || "");
  A.focus = null;
  if (el) el.focus();
}
renderAsk();

// ---------- The practice shop (ADR-050): everything an answer is based on, open to look at ----------
const H = { o: null, tab: "", page: null, user: "", find: "", error: "" };
async function shopRows(table, offset = 0) {
  H.tab = table;
  const u = /^\d+$/.test(H.user) ? `&user=${H.user}` : "";
  try { H.page = await api(`/api/shop/table/${encodeURIComponent(table)}?offset=${offset}${u}`); } catch (e) { toast(e.message); }
  renderShop();
}
async function renderShop() {
  const root = $("#shop");
  if (!H.o) {
    try { H.o = await api("/api/shop"); H.error = ""; } catch (e) { root.replaceChildren(h("h1", {}, "The shop"), h("p", {}, e.message)); return; }
    H.tab = H.o.tables[0].name;
    return shopRows(H.tab);
  }
  const o = H.o;
  const kinds = [...new Set(o.items.map((x) => x.source))];
  const tabs = [...o.tables.map((t) => [t.name, `${t.name.replace(/_/g, " ")} (${t.rows.toLocaleString()})`]), ...kinds.map((k) => [k, `${k} (${o.items.filter((x) => x.source === k).length})`])];
  const tbl = o.tables.find((t) => t.name === H.tab);
  let body;
  if (tbl) {
    const p = H.page;
    const userBox = h("input", { id: "shop-user", type: "text", inputmode: "numeric", placeholder: "Customer number, e.g. 5", value: H.user, "aria-label": "Show one customer's rows",
      oninput: (e) => (H.user = e.target.value.trim()), onkeydown: (e) => { if (e.key === "Enter") shopRows(H.tab); } });
    body = [h("div", { class: "inline" }, userBox, h("button", { class: "btn", onclick: () => shopRows(H.tab) }, "Show")),
      h("div", { class: "table-wrap" }, h("table", {}, h("thead", {}, h("tr", {}, tbl.columns.map((c) => h("th", { title: c.meaning }, c.name, c.meaning ? h("div", { class: "muted small th-note" }, c.meaning) : null)))),
        h("tbody", {}, (p ? p.rows : []).map((r) => h("tr", {}, r.map((x) => h("td", {}, x === null ? "" : String(x)))))))),
      p ? h("div", { class: "inline" }, h("button", { class: "btn", disabled: p.offset <= 0, onclick: () => shopRows(H.tab, p.offset - p.page) }, "Back"),
        h("span", { class: "muted small" }, p.total ? `${(p.offset + 1).toLocaleString()} to ${Math.min(p.offset + p.page, p.total).toLocaleString()} of ${p.total.toLocaleString()}` : "No rows for that customer"),
        h("button", { class: "btn", disabled: p.offset + p.page >= p.total, onclick: () => shopRows(H.tab, p.offset + p.page) }, "Next")) : null];
  } else {
    const q = H.find.toLowerCase();
    const list = h("ul", { class: "hits" });
    const fill = () => list.replaceChildren(...o.items.filter((x) => x.source === H.tab && (x.title + x.id).toLowerCase().includes(H.find.toLowerCase())).map((x) => h("li", {}, itemLink(x.id, x.title), h("span", { class: "muted small" }, ` ${x.id}`))));
    fill();
    body = [h("input", { type: "text", placeholder: "Filter by title", value: q, "aria-label": "Filter by title", oninput: (e) => { H.find = e.target.value; fill(); } }), list];
  }
  root.replaceChildren(h("h1", {}, o.name),
    h("p", { class: "lead" }, "A made-up online grocery shop. This is everything Ceteris can use to answer. The rows are for you: the AI never sees them."),
    h("section", { class: "block" }, h("h2", {}, "What its numbers mean"), h("dl", { class: "facts" }, o.metrics.flatMap((m) => [h("dt", {}, m.name), h("dd", {}, m.meaning, " ", itemLink(m.from, "Open the dashboard"))]))),
    h("section", { class: "block" }, h("h2", {}, "Its data and documents"),
      h("div", { class: "chips", role: "group", "aria-label": "Choose what to look at" }, tabs.map(([k, label]) => h("button", { class: `chip${H.tab === k ? " on" : ""}`, "aria-pressed": String(H.tab === k), onclick: () => { if (o.tables.some((t) => t.name === k)) shopRows(k); else { H.tab = k; H.find = ""; renderShop(); } } }, label))),
      ...body.filter(Boolean)));
}

// ---------- Your data (launch roadmap P3.2): add files, describe columns, ready ----------
const D = { step: "list", list: null, name: "", files: [], busy: "", cols: null, suggested: {}, edits: {}, log: null, logEdit: null, ready: null, tables: null };

async function loadData() {
  D.list = await api("/api/workspaces");
  if (D.step !== "add") {
    try {
      D.ready = await api("/api/workspace/ready");
    } catch { D.ready = null; }
  }
}

function fileKind(f) {
  const n = f.name.toLowerCase();
  if (n.endsWith(".csv")) return "csv";
  if (n.endsWith(".md") || n.endsWith(".txt")) return "note";
  if (n.endsWith(".json")) return "flags";
  return null;
}

async function buildWorkspace() {
  if (!D.name.trim()) { toast("Give it a name first."); return; }
  if (!D.files.some((f) => fileKind(f) === "csv")) { toast("Add at least one CSV file."); return; }
  D.busy = "Uploading…"; renderData();
  try {
    const { slug } = await post("/api/workspace", { name: D.name.trim() });
    for (const [i, f] of D.files.entries()) {
      const kind = fileKind(f);
      if (!kind) continue;
      D.busy = `Uploading ${i + 1} of ${D.files.length}: ${f.name}`; renderData();
      await api(`/api/workspace/${slug}/file?kind=${kind}&filename=${encodeURIComponent(f.name)}`, { method: "POST", body: f });
    }
    D.busy = "Building the tables…"; renderData();
    await post(`/api/workspace/${slug}/build`, {});
    D.files = []; D.name = ""; A.company = null; A.state = null;
    D.step = "columns"; await openColumns();
    toast("Workspace built. Now say what the columns mean.");
  } catch (e) { toast(e.message); }
  D.busy = ""; renderData();
}

async function openColumns() {
  const [d, l] = await Promise.all([api("/api/workspace/dictionary"), api("/api/workspace/exposure-log")]);
  D.cols = d.columns; D.log = l.log; D.suggested = {}; D.edits = {};
  D.tables = {};
  for (const c of D.cols) { const [t, n] = c.key.split("."); (D.tables[t] ||= []).push(n); }
  D.logEdit = D.log ? { ...D.log, control_values: (D.log.control_values || []).join(", ") } : { table: "", unit: "", feature: "", variation: "", date: "", control_values: "" };
}

async function suggestMeanings() {
  D.busy = "Asking the AI (table and column names and types only)…"; renderData();
  try {
    const r = await post("/api/workspace/dictionary/draft", {});
    D.suggested = r.suggestions;
    toast(Object.keys(r.suggestions).length ? "Suggestions are marked: accept or edit each one." : "Nothing to suggest.");
  } catch (e) { toast(e.message); }
  D.busy = ""; renderData();
}

async function saveColumns() {
  D.busy = "Saving…"; renderData();
  try {
    const meanings = Object.fromEntries(Object.entries(D.edits).filter(([, v]) => v.trim()));
    if (Object.keys(meanings).length) await api("/api/workspace/dictionary", { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ meanings }) });
    const L = D.logEdit;
    if (L.table) {
      await api("/api/workspace/exposure-log", { method: "PUT", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ...L, control_values: L.control_values.split(",").map((x) => x.trim()).filter(Boolean) }) });
    }
    D.step = "ready"; A.company = null; await loadData();
  } catch (e) { toast(e.message); }
  D.busy = ""; renderData();
}

async function switchTo(slug) {
  try { await post("/api/workspaces/select", { slug }); A.company = null; A.state = null; H.o = null; await loadData(); D.step = "list"; renderData(); toast(slug ? "Switched to your workspace." : "Switched to the practice shop."); }
  catch (e) { toast(e.message); }
}

function dataList() {
  const l = D.list;
  const items = l.workspaces.map((w) => h("li", {},
    h("b", {}, w.name), ` · ${w.tables} tables `,
    l.selected === w.slug ? h("span", { class: "tag pass" }, "in use") : h("button", { class: "link", disabled: l.fixed || undefined, onclick: () => switchTo(w.slug) }, "Use this")));
  return [
    h("h1", {}, "Your data"),
    h("p", { class: "lead" }, `Add CSV exports and launch notes, say what the columns mean, and ask. ${WEB ? "Everything is kept for this visit only, then deleted" : "Everything stays on this computer"}; the AI sees table and column names, your descriptions and the notes it reads, never data rows.`),
    l.fixed ? h("p", { class: "muted small" }, "This page was started with a fixed workspace (--workspace), so switching is off.") : null,
    h("section", { class: "block" }, h("h2", {}, "Workspaces"),
      h("ul", {}, h("li", {}, h("b", {}, "Marigold Pantry"), " · made-up data with known answers ",
        !l.selected ? h("span", { class: "tag pass" }, "in use") : h("button", { class: "link", disabled: l.fixed || undefined, onclick: () => switchTo("") }, "Use this")), items),
      h("div", { class: "inline" },
        NO_UPLOADS ? h("p", { class: "muted small" }, OWN_DATA_OFF) : h("button", { class: "btn primary", disabled: l.fixed || undefined, onclick: () => { D.step = "add"; renderData(); } }, "Add your data"),
        l.selected ? h("button", { class: "btn", onclick: async () => { await openColumns(); D.step = "columns"; renderData(); } }, "Describe its columns") : null,
        l.selected ? h("button", { class: "btn", onclick: () => { D.step = "ready"; renderData(); } }, "What's ready") : null)),
  ];
}

function dataAdd() {
  const pick = h("input", { id: "data-files", type: "file", multiple: true, accept: ".csv,.md,.txt,.json", "aria-label": "Choose files",
    onchange: (e) => { D.files = [...e.target.files]; renderData(); } });
  return [
    h("h1", {}, "1 · Add your data"),
    field("Name", "For example: Shop data, November", h("input", { id: "data-name", type: "text", value: D.name, oninput: (e) => (D.name = e.target.value) })),
    field("Files", "CSV exports (one table each: one row per customer, plus event tables such as orders or a log of who saw which feature), launch notes (.md or .txt) and, optionally, a GrowthBook flag export (.json).", pick),
    D.files.length ? h("ul", { class: "small" }, D.files.map((f) => h("li", {}, `${f.name} · ${fileKind(f) || "not used (unknown type)"} · ${(f.size / 1024).toFixed(0)} KB`))) : null,
    h("div", { class: "inline" },
      h("button", { class: "btn primary", onclick: buildWorkspace, disabled: D.busy || undefined }, "Build"),
      h("button", { class: "btn", onclick: () => { D.step = "list"; renderData(); } }, "Back")),
  ];
}

function dataColumns() {
  const sel = (key, opts, label) => h("select", { "aria-label": label, onchange: (e) => { D.logEdit[key] = e.target.value; if (key === "table") renderData(); } },
    h("option", { value: "" }, "—"), opts.map((o) => h("option", { value: o, selected: D.logEdit[key] === o }, o)));
  const logCols = D.tables[D.logEdit.table] || [];
  const rows = D.cols.map((c) => {
    const sug = D.suggested[c.key];
    const val = D.edits[c.key] ?? (c.meaning || sug || "");
    const marked = !(c.key in D.edits) && !c.meaning && sug;
    return h("tr", {},
      h("td", {}, h("code", {}, c.key)), h("td", { class: "muted small" }, c.type || ""),
      h("td", {}, h("div", { class: "meaning" }, h("input", { type: "text", value: val, "aria-label": `Meaning of ${c.key}`, oninput: (e) => (D.edits[c.key] = e.target.value) }),
        marked ? h("span", { class: "tag warn" }, "suggested") : null,
        marked ? h("button", { class: "link", onclick: () => { D.edits[c.key] = sug; renderData(); } }, "Accept") : null)));
  });
  return [
    h("h1", {}, "2 · What do these columns mean?"),
    h("p", { class: "lead" }, "One short meaning per column helps the AI pick the right ones. Columns left blank are listed in every answer under \"Assumed, not checked\"."),
    h("div", { class: "inline" }, h("button", { class: "btn", onclick: suggestMeanings, disabled: D.busy || undefined }, "Suggest meanings"),
      h("span", { class: "muted small" }, "Sends table and column names and types only.")),
    h("div", { class: "table-wrap" }, h("table", { class: "dict" }, h("thead", {}, h("tr", {}, h("th", {}, "Column"), h("th", {}, "Type"), h("th", {}, "Meaning"))), h("tbody", {}, rows))),
    h("section", { class: "block" }, h("h2", {}, "Which table logs who saw which feature?"),
      h("p", { class: "small" }, "Optional, but it lets Ceteris check who got each change and find other launches that reached the same people. Nothing is renamed."),
      D.log && !D.logEdit.table ? null : null,
      h("div", { class: "grid2" },
        field("Table", null, sel("table", Object.keys(D.tables), "Exposure log table")),
        field("Customer column", null, sel("unit", logCols, "Customer column")),
        field("Feature column", null, sel("feature", logCols, "Feature column")),
        field("First-seen date column", null, sel("date", logCols, "First-seen date column")),
        field("Arm column (A/B tests)", "Optional", sel("variation", logCols, "Arm column")),
        field("Labels that mean \"didn't get it\"", "Comma-separated, e.g. holdout, control", h("input", { type: "text", value: D.logEdit.control_values, "aria-label": "Control labels", oninput: (e) => (D.logEdit.control_values = e.target.value) })))),
    h("div", { class: "inline" },
      h("button", { class: "btn primary", onclick: saveColumns, disabled: D.busy || undefined }, "Save and continue"),
      h("button", { class: "btn", onclick: () => { D.step = "list"; renderData(); } }, "Back")),
  ];
}

function dataReady() {
  const r = D.ready;
  if (!r) return [h("p", {}, "Nothing selected yet.")];
  return [
    h("h1", {}, `3 · Ready: ${r.name}`),
    r.simulated ? h("p", { class: "sim" }, "This is the simulated company.") : null,
    h("section", { class: "block" }, h("h2", {}, "Tables"), h("ul", {}, Object.entries(r.tables).map(([t, n]) => h("li", {}, h("code", {}, t), ` · ${Number(n).toLocaleString()} rows`)))),
    h("section", { class: "block" }, h("h2", {}, "What Ceteris can check"), h("ul", { class: "checks" }, r.checks.map((c) => h("li", {}, h("span", { class: `tag ${c.available ? "pass" : "unavailable"}` }, c.available ? "Yes" : "No"), " ", c.what)))),
    r.columns_without_a_meaning.length ? h("p", { class: "small" }, `${r.columns_without_a_meaning.length} columns have no meaning yet; answers will list the ones they use.`) : null,
    h("section", { class: "block" }, h("h2", {}, "Questions to try"), h("ul", {}, r.examples.map((q) => h("li", {}, h("button", { class: "link", onclick: () => { A.q = q; A.company = null; selectTab("ask"); } }, q))))),
    h("div", { class: "inline" }, h("button", { class: "btn primary", onclick: () => { A.company = null; selectTab("ask"); } }, "Ask a question"),
      h("button", { class: "btn", onclick: () => { D.step = "list"; renderData(); } }, "Back to workspaces")),
  ];
}

async function renderData() {
  const root = $("#data");
  if (!D.list) { try { await loadData(); } catch (e) { root.replaceChildren(h("p", { class: "error" }, e.message)); return; } }
  const view = { list: dataList, add: dataAdd, columns: dataColumns, ready: dataReady }[D.step] || dataList;
  root.replaceChildren(...[view(), D.busy ? h("p", { class: "muted", "aria-live": "polite" }, D.busy) : null].flat().filter(Boolean));
}

// ---------- Before you launch (launch roadmap P4.1): computed in code from past data, no AI ----------
const P = { opts: null, metric: 0, rollout: "share", share: 50, rule: [], group: "", groupValues: "", effect: 5, weeks: 4, title: "", busy: false, out: null, error: "" };
const ANSWERABLE = { yes: ["pass", "Answerable"], "too small": ["warn", "Answerable, but too small to detect that change"], no: ["fail", "Not answerable as planned"], experimental: ["warn", "Only by an experimental method"] };

function planRequest() {
  return { metric: P.opts.metrics[P.metric].metric, rollout: P.rollout, share: P.share / 100, rule_columns: P.rule, group_column: P.group,
    group_values: P.groupValues.split(",").map((x) => x.trim()).filter(Boolean), effect: P.effect / 100, weeks: Number(P.weeks) };
}
async function makePlan() {
  P.busy = true; P.error = ""; renderPlan();
  try { P.out = await post("/api/plan", { request: planRequest(), title: P.title }); P.focus = "plan-result"; }
  catch (e) { P.error = e.message; P.out = null; }
  P.busy = false; renderPlan();
}
function planResult(o) {
  const [cls, words] = ANSWERABLE[o.answerable] || ["", o.answerable];
  return h("section", { id: "plan-result", tabindex: "-1", class: "block", "aria-live": "polite" },
    h("p", {}, h("span", { class: `tag ${cls}` }, words)),
    h("p", { class: "headline" }, o.why),
    h("h2", {}, "By which comparison"), h("p", {}, o.comparison),
    h("h2", {}, "The smallest random holdout"), h("p", {}, o.holdout),
    h("h2", {}, "What to log"), h("ul", {}, o.to_log.map((x) => h("li", {}, x))),
    h("h2", {}, "What would make it unanswerable"), h("ul", {}, o.unanswerable_if.map((x) => h("li", {}, x))),
    h("p", { class: "muted small" }, `From ${o.history.units.toLocaleString()} ${o.unit.replace(/_?(id|no)$/i, "")}s' data, ${o.history.start} to ${o.history.end}; 80% power, 5% level. Saved to Past results.`),
    h("details", {}, h("summary", { class: "small" }, "The query code ran"), h("pre", {}, o.metric_sql)));
}
async function renderPlan() {
  const root = $("#plan");
  if (!P.opts) {
    try { P.opts = await api("/api/plan/options"); }
    catch (e) { root.replaceChildren(h("h1", {}, "Plan a launch"), h("p", { class: "error", role: "alert" }, e.message)); return; }
  }
  const o = P.opts;
  const how = [["share", "A random share gets it"], ["everyone", "Everyone gets it"], ["rule", "People who meet a rule get it"], ["group_on_date", "One group gets it on a date"]];
  const extra = {
    share: field("Share that gets it (%)", "The rest is the holdout.", h("input", { id: "plan-share", "aria-label": "Share that gets it, percent", type: "number", min: 1, max: 99, value: P.share, oninput: (e) => (P.share = Number(e.target.value)) })),
    everyone: null,
    rule: field("Which traits decide it", null, h("div", { class: "chips", role: "group", "aria-label": "Traits in the rule" }, o.traits.map((t) => h("label", { class: "chip" },
      h("input", { type: "checkbox", checked: P.rule.includes(t), onchange: (e) => toggle(P.rule, t, e.target.checked) }), t)))),
    group_on_date: h("div", { class: "grid2" },
      field("Group column", null, h("select", { id: "plan-group", "aria-label": "Group column", onchange: (e) => (P.group = e.target.value) }, h("option", { value: "" }, "—"), o.traits.map((t) => h("option", { value: t, selected: P.group === t }, t)))),
      field("Values that get it", "Comma-separated, e.g. DE, FR", h("input", { id: "plan-values", type: "text", value: P.groupValues, "aria-label": "Values that get it", oninput: (e) => (P.groupValues = e.target.value) }))),
  }[P.rollout];
  const parts = [
    h("p", { class: "sim" }, h("b", {}, A.company && A.company.simulated === false ? `Your workspace: ${A.company.name}. ` : "Simulated company. "), "Computed in code from past data. No AI is used on this screen."),
    h("h1", {}, "Plan a launch"),
    h("p", { class: "lead" }, "Plan a change so that, afterwards, \"did it work?\" has an honest answer."),
    field("Name of the change", "Optional, for Past results", h("input", { id: "plan-title", type: "text", value: P.title, "aria-label": "Name of the change", oninput: (e) => (P.title = e.target.value) })),
    field("The metric it should move", null, h("select", { id: "plan-metric", "aria-label": "Metric", onchange: (e) => (P.metric = Number(e.target.value)) },
      o.metrics.map((m, i) => h("option", { value: i, selected: i === P.metric }, m.label)))),
    field("Who will get it", null, h("select", { id: "plan-rollout", "aria-label": "Who will get it", onchange: (e) => { P.rollout = e.target.value; P.focus = "plan-rollout"; renderPlan(); } },
      how.map(([k, t]) => h("option", { value: k, selected: k === P.rollout }, t)))),
    extra,
    h("div", { class: "grid2" },
      field("Smallest change worth knowing (%)", "Relative to the current average", h("input", { id: "plan-effect", type: "number", min: 0.1, step: 0.5, value: P.effect, "aria-label": "Smallest change worth knowing, percent", oninput: (e) => (P.effect = Number(e.target.value)) })),
      field("Weeks to measure", null, h("select", { id: "plan-weeks", "aria-label": "Weeks to measure", onchange: (e) => (P.weeks = e.target.value) }, [1, 2, 4, 8, 12].map((w) => h("option", { value: w, selected: Number(P.weeks) === w }, `${w} week${w > 1 ? "s" : ""}`))))),
    h("div", { class: "inline" }, h("button", { id: "plan-go", class: "btn primary", onclick: makePlan, disabled: P.busy || undefined }, P.busy ? "Working it out…" : "Check the plan")),
    P.error ? h("p", { class: "error", role: "alert" }, P.error) : null,
    P.out ? planResult(P.out) : null,
  ];
  root.replaceChildren(...parts.filter(Boolean));
  const el = document.getElementById(P.focus || ""); P.focus = null; if (el) el.focus();
}

// ---------- Past results (launch roadmap P4.2): every answer and plan, saved on this computer ----------
const L = { list: null, open: null, error: "" };
async function openReview(id) {
  try { L.open = await api(`/api/reviews/${encodeURIComponent(id)}`); L.focus = "log-open"; } catch (e) { toast(e.message); }
  renderLog();
}
function rerunReview(r) {
  if (r.kind === "plan" && r.request) {
    const m = P.opts ? P.opts.metrics.findIndex((x) => JSON.stringify(x.metric) === JSON.stringify(r.request.metric)) : -1;
    Object.assign(P, { rollout: r.request.rollout, share: Math.round(r.request.share * 100), rule: [...r.request.rule_columns], group: r.request.group_column,
      groupValues: r.request.group_values.join(", "), effect: r.request.effect * 100, weeks: r.request.weeks, title: r.question, out: null });
    if (m >= 0) P.metric = m;
    selectTab("plan"); makePlan();
  } else { A.q = r.question; selectTab("ask"); askAgent(); }
}
function reviewView(r) {
  const v = r.view || {};
  const tag = r.kind === "plan" ? ANSWERABLE[r.verdict_label] || ["", r.verdict_label] : { answer: ["pass", "Answer"], refused: ["warn", "No reliable answer"], none: ["fail", "No analysis"] }[r.verdict_label] || ["", r.verdict_label];
  return h("section", { id: "log-open", tabindex: "-1", class: "block" },
    h("p", {}, h("span", { class: `tag ${tag[0]}` }, tag[1]), " ", h("span", { class: "muted small" }, `${r.kind === "plan" ? "Plan" : "Review"} · ${r.created.replace("T", " ")}${r.model ? ` · ${r.model}` : ""}${r.edited_by_person ? " · assumptions edited by a person" : ""}${r.simulated ? " · simulated data" : ""}`)),
    h("h2", {}, r.question),
    r.kind === "plan" ? null : h("p", { class: "headline" }, r.headline),
    r.kind === "plan" && r.plan ? planResult(r.plan) : [v.range ? h("p", { class: "muted small" }, v.range) : null, r.rests_on ? h("p", { class: "rests" }, r.rests_on) : null,
      (v.settle || []).length ? [h("h3", {}, "What would settle it"), h("ul", {}, v.settle.map((x) => h("li", {}, x)))] : null,
      r.markdown ? h("details", {}, h("summary", { class: "small" }, "Full report"), h("pre", { class: "report" }, r.markdown)) : null],
    h("div", { class: "inline" },
      h("a", { class: "btn", href: `/api/reviews/${encodeURIComponent(r.id)}/export`, download: `ceteris-${r.id}.html` }, "Save as a page"),
      h("button", { class: "btn", onclick: () => rerunReview(r) }, r.kind === "plan" ? "Check this plan again" : "Ask this again"),
      h("button", { class: "btn", onclick: () => { L.open = null; renderLog(); } }, "Back to the list")));
}
async function renderLog() {
  const root = $("#log");
  if (!L.open) { try { L.list = (await api("/api/reviews")).reviews; L.error = ""; } catch (e) { L.error = e.message; L.list = []; } }
  const parts = [h("h1", {}, "Past results"), h("p", { class: "lead" }, WEB ? "Every answer and plan from this visit is saved here until your data is deleted." : "Every answer and plan is saved as a file on this computer, in the workspace's reviews folder.")];
  if (L.error) parts.push(h("p", { class: "error", role: "alert" }, L.error));
  if (L.open) parts.push(reviewView(L.open));
  else if (!L.list.length) parts.push(h("p", { class: "muted" }, "Nothing yet. Ask a question or check a plan, and it will appear here."),
    h("div", { class: "inline" }, h("button", { class: "btn primary", onclick: () => selectTab("ask") }, "Ask a question"), h("button", { class: "btn", onclick: () => selectTab("plan") }, "Plan a launch")));
  else parts.push(h("ul", { class: "reviews" }, L.list.map((r) => h("li", {},
    h("button", { class: "link", onclick: () => openReview(r.id) }, r.question || "(no question)"),
    h("span", { class: "muted small" }, ` · ${r.kind === "plan" ? "plan" : "review"} · ${(r.created || "").replace("T", " ")} · ${(ANSWERABLE[r.verdict_label] || [, { answer: "answer", refused: "no reliable answer", none: "no analysis" }[r.verdict_label] || r.verdict_label])[1]}`)))));
  root.replaceChildren(...parts.flat().filter(Boolean));
  const el = document.getElementById(L.focus || ""); L.focus = null; if (el) el.focus();
}

// ---------- Other metrics (launch roadmap P4.3): same table, same comparison, no verdict ----------
const G = { opts: null, picked: [], busy: false };
async function checkGuardrails() {
  G.busy = true; A.focus = "g-go"; renderAsk();
  try {
    const metrics = G.picked.map((i) => ({ ...G.opts.metrics[i].metric, label: G.opts.metrics[i].label }));
    const out = await post(`/api/agent/${A.job}/guardrails`, { metrics });
    A.state.view = { ...A.state.view, guardrails: out };
  } catch (e) { toast(e.message); }
  G.busy = false; A.focus = "g-results"; renderAsk();
}
function guardrailBlock(v) {
  if (!v.spec || v.kind === "none") return null;
  if (!G.opts) { api("/api/plan/options").then((o) => { G.opts = o; renderAsk(); }).catch(() => { G.opts = { metrics: [] }; }); return null; }
  const g = v.guardrails;
  return h("section", { class: "block" },
    h("h2", {}, "Other metrics"),
    g ? h("div", { id: "g-results", tabindex: "-1" }, h("p", { class: "small" }, g.note),
      h("ul", {}, g.results.map((r) => h("li", {}, h("b", {}, r.label), ": ",
        r.status === "reading" ? `${r.effect} (${r.range})` : r.text))))
      : h("p", { class: "muted small" }, "Check how the same change moved up to three other metrics, with the same people and the same comparison. Computed in code; no AI call."),
    h("div", { class: "chips", role: "group", "aria-label": "Other metrics to check" }, G.opts.metrics.map((m, i) => h("label", { class: "chip" },
      h("input", { type: "checkbox", checked: G.picked.includes(i), disabled: (!G.picked.includes(i) && G.picked.length >= 3) || undefined,
        onchange: (e) => { toggle(G.picked, i, e.target.checked); renderAsk(); } }), m.label))),
    h("div", { class: "inline" }, h("button", { id: "g-go", class: "btn", onclick: checkGuardrails, disabled: G.busy || !G.picked.length || undefined }, G.busy ? "Checking…" : "Check these metrics")));
}

// ---------- States (launch roadmap P4.5): every wait says what it is waiting for ----------
const STAGES = ["find", "rollout", "table", "analyse", "explain"];
const STAGE_WORDS = { find: "finding the launch and its date", rollout: "working out who got the change, and why", table: "choosing the data to compare",
  analyse: "computing and checking the answer", explain: "writing it up" };
function stageLine(st) {
  const stage = st.stage || "find";
  const i = STAGES.indexOf(stage);
  return i < 0 ? `Now ${STAGE_WORDS[stage] || stage}` : `Part ${i + 1} of ${STAGES.length}: ${STAGE_WORDS[stage]}`;
}
function fallbackNote(st) {
  const others = (st.steps || []).map((x) => x.model).filter((m) => m && st.primary_model && m !== st.primary_model);
  if (!others.length) return null;
  return h("p", { class: "small", role: "status" }, `The first AI model (${st.primary_model}) didn't answer every time, so ${[...new Set(others)].join(", ")} answered instead. Code checks every choice either way.`);
}
