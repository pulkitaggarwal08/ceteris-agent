"use strict";
// Check your own launch (ADR-057, ADR-058). The file goes to this site's server for each step and is never saved there.
// Everything from the file or the server is shown as text, never as HTML.
(function () {
  const $ = (id) => document.getElementById(id);
  const form = $("form");
  const LOCAL = document.body.hasAttribute("data-local"); // an installed copy: nothing is counted or sent
  const ROWS = "\u0000rows"; // "how many rows there are each day"; the server knows this name
  const ANY = "\u0000any", BLANK = "\u0000blank", REST = "\u0000rest"; // web/choices.py knows these too
  const MAX = 5 * 1024 * 1024;
  let file = null;
  let cols = [];
  let dates = [];
  let story = null; // the made-up example in use
  let turn = 0; // ignore a reply that belongs to an earlier file or check

  function h(tag, props, ...kids) {
    const el = document.createElement(tag);
    for (const [k, v] of Object.entries(props || {})) {
      if (v === undefined || v === null || v === false) continue;
      if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
      else el.setAttribute(k, v === true ? "" : v);
    }
    for (const kid of kids.flat()) {
      if (kid === null || kid === undefined || kid === false || kid === "") continue;
      el.append(kid instanceof Node ? kid : document.createTextNode(String(kid)));
    }
    return el;
  }

  async function send(path, body) {
    let r;
    try {
      r = await fetch("/check/" + path, { method: "POST", credentials: "same-origin", headers: { "X-Ceteris": "1" }, body });
    } catch {
      throw new Error(LOCAL ? "Ceteris has stopped. Start it again and reload this page." : "Couldn't reach the server. Check your connection and try again.");
    }
    let data = null;
    try { data = await r.json(); } catch { /* not JSON: handled below */ }
    if (r.ok) return data;
    const e = new Error(data && typeof data.detail === "string" ? data.detail : "The server didn't answer properly. It may be waking up; try again in a minute.");
    e.canDrop = Boolean(data && data.can_drop_rows);
    e.busy = r.status === 503;
    throw e;
  }

  // When the server is busy, wait for a place instead of making the visitor press again.
  async function post(path, body, still, status) {
    for (let left = 6; ; left--) {
      try {
        return await send(path, body);
      } catch (e) {
        if (!e.busy || !left || !still()) throw e;
        status.textContent = "Other people are checking launches right now. Waiting for a free place…";
        await new Promise((ok) => setTimeout(ok, 15000));
        if (!still()) throw e;
      }
    }
  }

  // The free server takes a while; say so rather than leaving the page still.
  function waiting(el, first) {
    el.textContent = first;
    const t = setTimeout(() => { if (!LOCAL) el.textContent = first + " The free server is slow; this can take a minute or two."; }, 6000);
    return () => { clearTimeout(t); el.textContent = ""; };
  }

  function options(sel, names, empty) {
    const old = sel.value;
    const pairs = names.map((n) => (Array.isArray(n) ? n : [n, n]));
    sel.replaceChildren(h("option", { value: "" }, empty), ...pairs.map(([v, t]) => h("option", { value: v }, t)));
    if (pairs.some(([v]) => v === old)) sel.value = old;
  }

  const chosen = (name) => (form.querySelector(`input[name=${name}]:checked`) || {}).value || "";
  const how = () => chosen("how");
  const ticked = (id) => [...$(id).querySelectorAll("input:checked")].map((x) => x.value);

  function ticks(id, list, keep) {
    const on = $(id).contains(document.activeElement) ? document.activeElement.value : null; // keep the keyboard's place
    $(id).replaceChildren(...list.map((c) => h("label", { class: "tick" },
      h("input", { type: "checkbox", value: c.name, checked: c.usable && keep.includes(c.name), disabled: !c.usable }),
      h("span", {}, c.name, h("small", {}, !c.usable ? ` (can't be used: ${c.why_not})` : c.missing ? ` (${c.missing.toLocaleString()} empty)` : "")))));
    if (on !== null) [...$(id).querySelectorAll("input")].find((x) => x.value === on)?.focus();
  }

  // Two tidy values first; then a date or blank, a word or blank, or several variants.
  const canSplit = () => [...cols.filter((c) => c.two_values), ...cols.filter((c) => c.split)].map((c) => c.name);
  const canCount = () => cols.filter((c) => (c.number && c.usable) || c.two_values || c.result_values).map((c) => c.name);

  function whoNote(who) {
    if (who === "everybody" && !dates.length) return "This file has no column of dates. Export the number for each day (or each week), with the date beside it, and choose the file again.";
    if (who === "everybody" && dates.every((d) => d.step === "other")) return "The dates in this file are more than a week apart. Monthly numbers hide too much to judge one launch, so export the same number for each day or each week and choose the file again.";
    if (who === "some" && !canSplit().length) return "Nothing in this file says who got the launch and who didn't. Add a column with yes or no for each customer and choose the file again.";
    return "";
  }

  function refresh() {
    const who = chosen("who"), note = whoNote(who);
    $("who-note").textContent = note;
    $("who-note").hidden = !note;
    $("s-everybody").hidden = who !== "everybody" || Boolean(note);
    $("s-some").hidden = who !== "some" || Boolean(note);
    $("f-go").hidden = !who || Boolean(note);
    if (who === "everybody") refreshEverybody();
    else refreshSome();
  }

  function refreshEverybody() {
    const d = dates.find((x) => x.name === $("when").value);
    const names = cols.filter((c) => c.number && c.usable && c.name !== $("when").value).map((c) => c.name);
    const old = $("number").value;
    options($("number"), names, "Choose");
    if (d && d.repeats) $("number").append(h("option", { value: ROWS }, "How many rows there are each day"));
    if (old === ROWS && d && d.repeats) $("number").value = ROWS;
    else if (!old && names.length === 1 && !(d && d.repeats)) $("number").value = names[0];
    $("number-note").hidden = !(d && d.repeats);
    $("number-note").textContent = d && d.by ? `Each date has a row for every ${d.by}. They are added up. If only some of them got the launch, give each ${d.by} its own column (a pivot table does this), then choose the one that got it here and another one as the comparison.`
      : "Some dates have several rows. They are added up for each date, or averaged if the name says it is an average or a rate.";
    options($("compare"), names.filter((n) => n !== $("number").value), "No");
    $("f-finished").hidden = !d;
    if (d) {
      $("launched").min = d.first; $("launched").max = d.last;
      $("finished-label").textContent = `The last date in the file is ${nice(d.last)} ${d.last.slice(0, 4)}. Was that ${d.step === "week" ? "week" : "day"} over when you exported it?`;
    }
  }

  function refreshSome() {
    const change = $("change").value, result = $("result").value, kind = how();
    const c = cols.find((x) => x.name === change);
    const s = c && c.split;
    const ask = Boolean(s || (c && c.values));
    $("f-got").hidden = !ask;
    $("f-didnt").hidden = !s;
    if (ask && $("got").dataset.for !== change) {
      const any = s && (s.blank || s.values.length > 2) ? [[ANY, s.blank && !s.values.includes(s.didnt) ? "Anything filled in" : "Any other value"]] : [];
      options($("got"), s ? [...s.values, ...any] : c.values, "Choose");
      $("got").value = (s ? s.got : c.got_it_guess) || "";
      if (s) {
        options($("didnt"), [...s.values, ...(s.blank ? [[BLANK, "Blank"]] : []), [REST, "Everyone else"]], "Choose");
        $("didnt").value = s.didnt;
      }
      $("got").dataset.for = change;
    }
    const r = cols.find((x) => x.name === result), words = Boolean(r && r.result_values);
    $("f-counts").hidden = !words;
    if (words && $("counts").dataset.for !== result) {
      options($("counts"), r.result_values, "Choose");
      $("counts").dataset.for = result;
    }
    const blanks = r ? r.missing : 0;
    $("f-blank").hidden = !blanks;
    if (blanks && $("blank").dataset.for !== result) {
      $("blank-label").textContent = `${blanks.toLocaleString()} rows have no ${result}. What does that mean?`;
      options($("blank"), [["zero", r.number && !r.result_values ? "Nothing happened, so it counts as 0" : "It didn't happen"], ["leave_out", "Nobody knows, so leave those rows out"]], "Choose");
      $("blank").dataset.for = result;
    }
    const picked = kind === "targeted" || kind === "opt_in";
    const dated = kind === "staggered";
    $("f-each").hidden = !(picked || kind === "randomized");
    $("f-decided").hidden = !picked;
    $("f-dated").hidden = !dated;
    $("s-traits").hidden = kind === "unknown" || !kind;
    const numbers = cols.filter((x) => x.number && x.usable && x.name !== change && x.name !== result).map((x) => x.name);
    options($("before"), numbers, "Choose");
    options($("before2"), numbers.filter((n) => n !== $("before").value), "Choose");
    options($("group"), cols.map((x) => x.name).filter((n) => n !== change && n !== result), "Choose");
    const rest = cols.filter((x) => x.name !== change && x.name !== result);
    ticks("decided", rest, ticked("decided"));
    const decided = picked ? ticked("decided") : [];
    const used = [...decided, $("test").value, ...(dated ? [$("before").value, $("before2").value, $("group").value] : [])];
    ticks("traits", rest.filter((x) => !used.includes(x.name)), ticked("traits"));
    const traits = ticked("traits");
    options($("test"), numbers.filter((n) => ![...decided, ...traits].includes(n)), "None");
    $("f-known").hidden = !(traits.length || decided.length);
  }

  function problem(text, canDrop) {
    $("problem").textContent = text || "";
    $("problem").hidden = !text;
    $("drop").hidden = !canDrop;
  }

  async function openFile(f, example) {
    const mine = ++turn;
    let read = "";
    file = null;
    story = example || null;
    form.hidden = true;
    $("answer").hidden = true;
    problem("");
    const status = $("file-status");
    if (/\.(xlsx|xlsm)$/i.test(f.name)) {
      status.textContent = "Reading " + f.name + "…";
      try {
        if (!window.readWorkbook) await new Promise((ok, no) => document.head.append(h("script", { src: "xlsx.js", onload: ok, onerror: () => no(new Error("Couldn't load the Excel reader. Try again in a minute.")) })));
        const got = await window.readWorkbook(f);
        f = got.csv;
        read = got.note;
      } catch (e) {
        if (mine === turn) status.textContent = e instanceof RangeError || e instanceof TypeError ? "That Excel file is damaged. Save it as CSV and add that file." : e.message;
        return;
      }
      if (mine !== turn) return;
    }
    if (f.size > MAX) { status.textContent = "That file is larger than 5 MB. Keep only the columns you need, or a random sample of customers."; return; }
    const done = waiting(status, "Reading " + f.name + "…");
    try {
      const got = await post("columns", f, () => mine === turn, status);
      if (mine !== turn) return;
      done();
      file = f;
      cols = got.columns;
      dates = got.dates;
      form.reset();
      for (const id of ["change", "result", "before", "before2", "group", "test", "got", "didnt", "counts", "blank", "when", "number", "compare"]) { $(id).replaceChildren(); delete $(id).dataset.for; }
      $("decided").replaceChildren();
      $("traits").replaceChildren();
      options($("change"), canSplit(), "Choose");
      options($("result"), canCount(), "Choose");
      options($("when"), dates.map((d) => d.name), "Choose");
      if (dates.length === 1) $("when").value = dates[0].name;
      form.hidden = false;
      const pick = (name, value) => { form.querySelector(`input[name=${name}][value=${value}]`).checked = true; };
      if (example) prefill(example.answers, pick);
      else if (dates.length && !canSplit().length) pick("who", "everybody");
      else if (!dates.length && canSplit().length) pick("who", "some");
      refresh();
      status.textContent = [`${f.name}: ${got.rows.toLocaleString()} rows, ${cols.length} columns.`, read, ...got.notes, example ? example.story : ""].filter(Boolean).join(" ");
      $("shapes").open = false; // the questions come straight after the file
      $("file-status").scrollIntoView({ block: "start" });
    } catch (e) {
      if (mine !== turn) return;
      done();
      status.textContent = e.message;
    }
  }

  function prefill(a, pick) {
    pick("who", a.how === "everybody" ? "everybody" : "some");
    refresh();
    if (a.how === "everybody") {
      $("when").value = a.when;
      refresh();
      $("number").value = a.number;
      $("launched").value = a.launched;
      $("finished").value = "yes";
      return;
    }
    $("change").value = a.change;
    $("result").value = a.result;
    pick("how", a.how);
    refresh();
    $("each").value = "own";
    $("got").value = a.got_it;
    for (const [id, names] of [["decided", a.decided_by], ["traits", a.traits]]) {
      for (const x of $(id).querySelectorAll("input")) x.checked = names.includes(x.value);
      refresh();
    }
    $("known").checked = true;
  }

  function missing() {
    if (chosen("who") === "everybody") {
      if (!$("when").value) return ["Choose the column with the dates.", "when"];
      if (!$("number").value) return ["Choose the number you care about.", "number"];
      if (!$("launched").value) return ["Fill in the day it launched.", "launched"];
      const d = dates.find((x) => x.name === $("when").value);
      if (d && ($("launched").value <= d.first || $("launched").value > d.last)) return [`The launch date has to fall inside your file, which runs from ${d.first} to ${d.last}.`, "launched"];
      if (!$("finished").value) return ["Say whether the last date in the file was complete.", "finished"];
      return null;
    }
    if (!$("change").value) return ["Choose the column that says who got the launch.", "change"];
    if (!$("f-got").hidden && !$("got").value) return ["Choose the value that means they got it.", "got"];
    if (!$("f-didnt").hidden && !$("didnt").value) return ["Choose the value that means they didn't get it.", "didnt"];
    if (!$("f-didnt").hidden && $("didnt").value === $("got").value) return ["Got it and didn't get it must be different values.", "didnt"];
    if (!$("result").value) return ["Choose the result you care about.", "result"];
    if ($("change").value === $("result").value) return ["The launch and the result must be different columns.", "result"];
    if (!$("f-counts").hidden && !$("counts").value) return ["Choose the value that counts.", "counts"];
    if (!$("f-blank").hidden && !$("blank").value) return ["Say what a blank result means.", "blank"];
    if (!how()) return ["Say how people ended up with it.", "how"];
    if (!$("f-each").hidden && !$("each").value) return ["Say whether each row is a different customer.", "each"];
    if (!$("f-decided").hidden && !ticked("decided").length && !$("other").value.trim()) return ["Say what decided who got it. If it isn't in your file, name it.", "other"];
    if (!$("f-dated").hidden && !$("before").value) return ["Choose the result measured just before the launch.", "before"];
    if (!$("f-dated").hidden && !$("before2").value) return ["Choose the earlier measurement too.", "before2"];
    if (!$("f-dated").hidden && !$("group").value) return ["Choose the column that names the groups.", "group"];
    if (!$("f-dated").hidden && !ticked("traits").length && $("traits").querySelector("input:enabled")) return ["Tick at least one thing you knew about customers before the launch, such as their plan. Without one, this kind of launch can't be compared fairly.", "traits"];
    if (!$("s-traits").hidden && !$("f-known").hidden && !$("known").checked) return ["Confirm that everything you ticked was known before the launch.", "known"];
    return null;
  }

  function answers(drop) {
    if (chosen("who") === "everybody") {
      return { how: "everybody", when: $("when").value, number: $("number").value, launched: $("launched").value, compare: $("compare").value, happened: $("happened").value.trim(), finished: $("finished").value === "yes" };
    }
    const kind = how(), picked = !$("f-decided").hidden, dated = !$("f-dated").hidden;
    return {
      change: $("change").value, result: $("result").value, how: kind,
      got_it: $("f-got").hidden ? null : $("got").value, didnt: $("f-didnt").hidden ? "" : $("didnt").value, result_yes: $("f-counts").hidden ? "" : $("counts").value,
      decided_by: picked ? ticked("decided") : [], decided_by_other: picked ? $("other").value.trim() : "",
      traits: kind === "unknown" ? [] : ticked("traits"), known_before: $("known").checked,
      before: dated ? $("before").value : "", before_that: dated ? $("before2").value : "", group: dated ? $("group").value : "",
      test_on: kind === "unknown" ? "" : $("test").value, drop_rows: drop, each: $("f-each").hidden ? "own" : $("each").value, blank_result: $("f-blank").hidden ? "" : $("blank").value,
    };
  }

  async function run(drop) {
    const m = missing();
    if (m) {
      problem(m[0]);
      const el = $(m[1]);
      (el.matches("input, select") ? el : el.querySelector("input:enabled")).focus();
      return;
    }
    problem("");
    const mine = ++turn;
    $("go").disabled = $("drop").disabled = true;
    $("answer").hidden = true;
    const done = waiting($("run-status"), chosen("who") === "everybody" ? "Comparing this launch with every earlier date in your file…" : "Comparing people who are alike, then trying to break the answer…");
    try {
      const out = await post("run", new Blob([JSON.stringify(answers(drop)) + "\n", file]), () => mine === turn, $("run-status"));
      if (mine === turn) show(out);
    } catch (e) {
      if (mine === turn) problem(e.message, e.canDrop);
    } finally {
      done();
      $("go").disabled = $("drop").disabled = false;
    }
  }

  function save(text) {
    const url = URL.createObjectURL(new Blob([text], { type: "text/html" }));
    const a = h("a", { href: url, download: "launch-check.html" });
    document.body.append(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  async function copy(text, btn) {
    try { await navigator.clipboard.writeText(text); btn.textContent = "Copied"; } catch { btn.textContent = "Couldn't copy"; }
    setTimeout(() => { btn.textContent = "Copy a short summary"; }, 2500);
  }

  function summary(o) {
    const parts = o.kind === "refused" ? [o.headline, o.why, ...(o.settle || []).slice(0, 1)] : [o.headline, o.range, (o.rests_on || o.doubts).split(". ")[0].replace(/\.?$/, ".")];
    return parts.join("\n") + (LOCAL ? "" : `\nChecked with Ceteris: ${location.origin}/check`);
  }

  function useful() {
    const box = h("div", { class: "tell" });
    const thanks = h("p", { class: "small", role: "status" });
    const say = async (yes) => {
      ask.remove();
      box.prepend(h("p", {}, yes ? "Good to hear. Anything that nearly stopped you?" : "What was missing or wrong?"),
        h("label", { class: "sr", for: "tell" }, "Your message"), text, go, h("p", { class: "small muted" }, "This is kept for up to 7 days in our server's log. Leave out names and company data."));
      text.focus();
      try { await send("useful?yes=" + yes); } catch { /* only a count; nothing to fix for the visitor */ }
    };
    const text = h("textarea", { id: "tell", rows: "3", maxlength: "1000" });
    const go = h("button", { class: "btn ghost small", type: "button", onclick: async () => {
      if (!text.value.trim()) { text.focus(); return; }
      go.disabled = true;
      try {
        await send("feedback", text.value);
        box.replaceChildren(thanks);
        thanks.textContent = "Thank you. We read every one.";
      } catch (e) {
        go.disabled = false;
        thanks.textContent = e.message;
      }
    } }, "Send");
    const ask = h("p", {}, "Was this useful? ", h("button", { class: "textbtn", type: "button", onclick: () => say(true) }, "Yes"), " ",
      h("button", { class: "textbtn", type: "button", onclick: () => say(false) }, "No"));
    box.append(ask, thanks);
    return box;
  }

  function list(title, items) {
    return items && items.length ? [h("h3", {}, title), h("ul", { class: "plain" }, items.map((x) => h("li", {}, x)))] : [];
  }

  // ----- the chart for a launch everybody got: daily numbers, the two averages, and what was expected -----
  const NS = "http://www.w3.org/2000/svg";
  function svg(tag, props, ...kids) {
    const el = document.createElementNS(NS, tag);
    for (const [k, v] of Object.entries(props || {})) el.setAttribute(k, v);
    el.append(...kids);
    return el;
  }
  const nice = (d) => new Date(d + "T00:00:00Z").toLocaleDateString(undefined, { day: "numeric", month: "short", timeZone: "UTC" });
  const num = (x) => (Math.abs(x) >= 100 ? Math.round(x).toLocaleString() : Number(x.toPrecision(3)).toLocaleString());

  function chart(c) {
    const start = Math.max(0, c.launch - Math.max(c.window * 2, c.unit === "day" ? 112 : 26));
    const stop = Math.min(c.values.length, c.launch + c.window);
    const v = c.values.slice(start, stop), d = c.dates.slice(start, stop), at = c.launch - start;
    const box = h("div", { class: "plot" }), tip = h("p", { class: "tip", hidden: true });
    const fig = h("figure", { class: "chart" }, h("figcaption", {}, h("b", {}, c.name.charAt(0).toUpperCase() + c.name.slice(1) + " each " + c.unit)),
      h("p", { class: "keys" }, h("span", { class: "k line" }, "Each " + c.unit), h("span", { class: "k avg" }, "Average before and after"), h("span", { class: "k exp" }, "Expected without a launch")), box,
      h("details", {}, h("summary", {}, "Show these numbers"), h("div", { class: "scroll tall" }, h("table", { class: "sheet" }, h("thead", {}, h("tr", {}, h("th", { scope: "col" }, c.unit), h("th", { scope: "col" }, c.name))),
        h("tbody", {}, v.map((y, i) => h("tr", {}, h("td", {}, d[i] + (i === at ? " (launch)" : "")), h("td", {}, y === null ? "missing" : num(y)))))))));
    function draw() {
      const W = Math.max(280, box.clientWidth), H = 260, L = 46, R = 8, T = 26, B = 28;
      const top = Math.max(...v.filter((y) => y !== null), c.expected, c.after) * 1.06 || 1;
      const x = (i) => L + ((W - L - R) * i) / Math.max(1, v.length - 1), y = (q) => H - B - ((H - T - B) * q) / top;
      const step = 10 ** Math.floor(Math.log10(top / 3)), unit = [1, 2, 5, 10].map((k) => k * step).find((k) => top / k <= 5);
      const s = svg("svg", { width: W, height: H, viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": `${c.name}: ${num(c.before)} a ${c.unit} before the launch, ${num(c.after)} after, ${num(c.expected)} expected.` });
      for (let q = 0; q <= top; q += unit) s.append(svg("line", { class: "grid", x1: L, x2: W - R, y1: y(q), y2: y(q) }), svg("text", { class: "ax", x: L - 8, y: y(q) + 4, "text-anchor": "end" }, num(q)));
      let path = "", pen = false;
      v.forEach((q, i) => { if (q === null) { pen = false; return; } path += (pen ? "L" : "M") + x(i).toFixed(1) + " " + y(q).toFixed(1); pen = true; });
      s.append(svg("path", { class: "daily", d: path }), svg("line", { class: "launch", x1: x(at), x2: x(at), y1: T - 8, y2: H - B }));
      const right = x(at) > W * 0.6;
      s.append(svg("text", { class: "ax strong", x: x(at) + (right ? -6 : 6), y: T - 10, "text-anchor": right ? "end" : "start" }, "Launch, " + nice(c.launched || d[at])));
      const seg = (cls, from, to, q) => s.append(svg("line", { class: cls, x1: x(from), x2: x(to), y1: y(q), y2: y(q) }));
      seg("avg", Math.max(0, at - c.window), at - 1, c.before);
      seg("exp", at, v.length - 1, c.expected);
      seg("avg", at, v.length - 1, c.after);
      s.append(svg("text", { class: "ax", x: L, y: H - 8 }, nice(d[0])), svg("text", { class: "ax", x: W - R, y: H - 8, "text-anchor": "end" }, nice(d[d.length - 1])));
      const cross = svg("line", { class: "cross", y1: T, y2: H - B, visibility: "hidden" });
      s.append(cross);
      s.addEventListener("pointermove", (e) => {
        const i = Math.min(v.length - 1, Math.max(0, Math.round(((e.clientX - s.getBoundingClientRect().left - L) / (W - L - R)) * (v.length - 1))));
        cross.setAttribute("x1", x(i));
        cross.setAttribute("x2", x(i));
        cross.setAttribute("visibility", "visible");
        tip.hidden = false;
        tip.textContent = `${nice(d[i])}: ${v[i] === null ? "missing" : num(v[i])}`;
        tip.style.left = Math.min(W - 130, Math.max(0, x(i) - 60)) + "px";
      });
      s.addEventListener("pointerleave", () => { cross.setAttribute("visibility", "hidden"); tip.hidden = true; });
      box.replaceChildren(s, tip);
    }
    new ResizeObserver(draw).observe(box);
    return fig;
  }

  function show(o) {
    const refused = o.kind === "refused";
    const box = $("answer");
    const copyBtn = h("button", { class: "btn ghost", type: "button", onclick: () => copy(summary(o), copyBtn) }, "Copy a short summary");
    box.replaceChildren(...[
      h("p", { class: "kicker" }, "Your answer"),
      h("h2", { id: "a-head" }, o.headline),
      h("p", { class: "lead" }, refused ? o.why : [o.range, " ", o.who]),
      o.chart ? chart(o.chart) : null,
      o.plain_comparison ? h("p", { class: "callout" }, "Just comparing the two groups would have said ", h("b", {}, o.plain_comparison), ". ",
        o.differed_on ? ["The groups weren't alike before the launch, most of all on ", h("b", {}, o.differed_on), ", so Ceteris compared people who were."] : "The groups were already much alike, so the two answers should be close.") : null,
      o.example && story ? h("p", { class: "callout" }, story.truth) : null,
      o.smallest ? h("p", {}, "That isn't the same as no effect. With this many customers, the difference would usually have to be about ", h("b", {}, o.smallest), " or more to show up.") : null,
      ...(refused ? [...list("What you can still say", o.can_say), ...list("What would settle it", o.settle)]
        : [h("h3", {}, "Before you rely on it"), o.rests_on ? h("p", {}, o.rests_on) : null, h("p", {}, o.doubts), ...list("What would settle it", o.settle)]),
      o.checks.length ? h("details", {}, h("summary", {}, "How Ceteris tried to break this answer"),
        h("ul", { class: "plain checks" }, o.checks.map((c) => h("li", {}, h("b", {}, c.question), " ", c.plain)))) : null,
      o.notes && o.notes.length ? h("p", { class: "small muted" }, "While reading your file: " + o.notes.join(" ")) : null,
      h("div", { class: "actions" }, copyBtn, h("button", { class: "btn ghost", type: "button", onclick: () => save(o.report) }, "Download the full report")),
      o.example ? h("p", {}, h("label", { class: "btn ink", for: "file" }, "Now try your own file")) : LOCAL ? null : useful(),
    ].filter(Boolean));
    box.hidden = false;
    box.focus({ preventScroll: true });
    box.scrollIntoView({ block: "start" });
  }

  async function openExample(name) {
    const mine = ++turn;
    $("file-status").textContent = "Loading the example…";
    try {
      const all = await fetch("examples.json").then((r) => r.json());
      const r = await fetch(all[name].file);
      if (!r.ok) throw new Error();
      const csv = await r.blob();
      if (mine !== turn) return; // they picked a file of their own meanwhile
      openFile(new File([csv], all[name].file, { type: "text/csv" }), all[name]);
    } catch {
      if (mine === turn) $("file-status").textContent = "Couldn't load the example. Try again in a minute.";
    }
  }

  $("file").addEventListener("change", (e) => { const f = e.target.files[0]; e.target.value = ""; if (f) openFile(f); });
  for (const b of document.querySelectorAll("[data-example]")) b.addEventListener("click", () => openExample(b.dataset.example));
  $("use-paste").addEventListener("click", () => {
    if (!$("paste").value.trim()) { $("paste").focus(); return; }
    openFile(new File([$("paste").value], "pasted cells", { type: "text/csv" }));
  });
  form.addEventListener("change", (e) => {
    if (e.target.closest(".ticks-list")) $("known").checked = false; // it was said about the earlier ticks
    if (e.target.id !== "known") refresh();
    turn++; // a check still running answers the earlier choices
    $("answer").hidden = true;
    problem("");
  });
  // Drop a file anywhere on the page.
  let over = 0;
  const holdsFile = (e) => e.dataTransfer && [...e.dataTransfer.types].includes("Files");
  const lit = (on) => { over = on ? over : 0; $("drop-zone").classList.toggle("over", on); };
  addEventListener("dragenter", (e) => { if (holdsFile(e)) { over++; lit(true); } });
  addEventListener("dragleave", (e) => { if (holdsFile(e) && --over <= 0) lit(false); });
  addEventListener("dragover", (e) => { if (holdsFile(e)) e.preventDefault(); });
  addEventListener("drop", (e) => { if (!holdsFile(e)) return; e.preventDefault(); lit(false); if (e.dataTransfer.files[0]) openFile(e.dataTransfer.files[0]); });
  // Nothing is kept, so leaving with half the answers filled in would lose them.
  addEventListener("beforeunload", (e) => { if (file && !story && $("answer").hidden) e.preventDefault(); });
  form.addEventListener("submit", (e) => { e.preventDefault(); run(false); });
  $("drop").addEventListener("click", () => run(true));
  // check?try=picked opens an example straight away: the links on the other pages use it.
  const first = new URLSearchParams(location.search).get("try");
  if (first === "picked" || first === "everybody") openExample(first);
})();
