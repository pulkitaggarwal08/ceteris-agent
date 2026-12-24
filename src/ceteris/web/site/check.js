"use strict";
// Check your own launch (ADR-057). The file goes to this site's server for each step and is never saved there.
// Everything from the file or the server is shown as text, never as HTML.
(function () {
  const $ = (id) => document.getElementById(id);
  const form = $("form");
  let file = null;
  let cols = [];
  let turn = 0; // ignore a reply that belongs to an earlier file or check

  const EXAMPLE = {
    change: "new_onboarding", result: "retained_d30", how: "targeted",
    decided: ["platform", "acquisition_channel"], traits: ["signup_week", "pre_signup_visits"],
  };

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

  async function post(path, body) {
    let r;
    try {
      r = await fetch("/api/hosted/check/" + path, { method: "POST", credentials: "same-origin", headers: { "X-Ceteris": "1" }, body });
    } catch {
      throw new Error("Couldn't reach the server. Check your connection and try again.");
    }
    let data = null;
    try { data = await r.json(); } catch { /* not JSON: handled below */ }
    if (!r.ok) {
      const e = new Error(data && typeof data.detail === "string" ? data.detail : "Something went wrong on our side. Try again in a minute.");
      e.canDrop = Boolean(data && data.can_drop_rows);
      throw e;
    }
    return data;
  }

  // The free server takes a while; say so rather than leaving the page still.
  function waiting(el, first) {
    el.textContent = first;
    const t = setTimeout(() => { el.textContent = first + " The free server is slow; this can take a minute."; }, 6000);
    return () => { clearTimeout(t); el.textContent = ""; };
  }

  function options(sel, names, empty) {
    const old = sel.value;
    sel.replaceChildren(h("option", { value: "" }, empty), ...names.map((n) => h("option", { value: n }, n)));
    if (names.includes(old)) sel.value = old;
  }

  const how = () => (form.querySelector("input[name=how]:checked") || {}).value || "";
  const ticked = (id) => [...$(id).querySelectorAll("input:checked")].map((x) => x.value);

  function ticks(id, list, keep) {
    $(id).replaceChildren(...list.map((c) => h("label", { class: "tick" },
      h("input", { type: "checkbox", value: c.name, checked: c.usable && keep.includes(c.name), disabled: !c.usable }),
      h("span", {}, c.name, c.usable ? null : h("small", {}, " (can't be used: " + c.why_not + ")")))));
  }

  function refresh() {
    const change = $("change").value, result = $("result").value, kind = how();
    const c = cols.find((x) => x.name === change);
    const ask = Boolean(c && c.values && !(c.values.every((v) => ["0", "1", "0.0", "1.0"].includes(v))));
    $("f-got").hidden = !ask;
    if (ask && $("got").dataset.for !== change) {
      options($("got"), c.values, "Choose");
      $("got").value = c.got_it_guess || "";
      $("got").dataset.for = change;
    }
    const picked = kind === "targeted" || kind === "opt_in";
    const dated = kind === "staggered";
    $("f-decided").hidden = !picked;
    $("f-dated").hidden = !dated;
    $("s-traits").hidden = kind === "unknown" || !kind;
    const numbers = cols.filter((x) => x.number && x.name !== change && x.name !== result).map((x) => x.name);
    options($("before"), numbers, "Choose");
    options($("before2"), numbers.filter((n) => n !== $("before").value), "Choose");
    options($("group"), cols.map((x) => x.name).filter((n) => n !== change && n !== result), "None");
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

  async function openFile(f, prefill) {
    const mine = ++turn;
    file = null;
    form.hidden = true;
    $("answer").hidden = true;
    problem("");
    if (f.size > 5 * 1024 * 1024) { $("file-status").textContent = "That file is larger than 5 MB. Keep only the columns you need, or a random sample of rows."; return; }
    const done = waiting($("file-status"), "Reading " + f.name + "…");
    try {
      const got = await post("columns", f);
      if (mine !== turn) return;
      done();
      file = f;
      cols = got.columns;
      form.reset();
      for (const id of ["change", "result", "before", "before2", "group", "test", "got"]) { $(id).replaceChildren(); delete $(id).dataset.for; }
      $("decided").replaceChildren();
      $("traits").replaceChildren();
      const two = cols.filter((c) => c.two_values).map((c) => c.name);
      if (!two.length) {
        $("file-status").textContent = "No column in this file has exactly two values, so nothing says who got the launch and who didn't. Add a yes/no column and choose the file again. If everybody got it, there is nobody to compare them with, and this page can't judge it.";
        file = null;
        return;
      }
      options($("change"), two, "Choose");
      options($("result"), cols.filter((c) => c.number || c.two_values).map((c) => c.name), "Choose");
      form.hidden = false;
      if (prefill) {
        $("change").value = prefill.change;
        $("result").value = prefill.result;
        form.querySelector(`input[name=how][value=${prefill.how}]`).checked = true;
        refresh();
        for (const [id, names] of [["decided", prefill.decided], ["traits", prefill.traits]]) {
          for (const x of $(id).querySelectorAll("input")) x.checked = names.includes(x.value);
          refresh();
        }
        $("known").checked = true;
      }
      refresh();
      $("file-status").textContent = `${f.name}: ${got.rows.toLocaleString()} rows, ${cols.length} columns.` +
        (prefill ? " A made-up app gave its new onboarding mostly to iPhone users and people from paid ads. The answers below are filled in; press Check my launch." : "");
      $("h-what").scrollIntoView({ block: "start" });
    } catch (e) {
      if (mine !== turn) return;
      done();
      $("file-status").textContent = e.message;
    }
  }

  function missing() {
    if (!$("change").value) return ["Choose the column that says who got the launch.", "change"];
    if (!$("f-got").hidden && !$("got").value) return ["Choose the value that means they got it.", "got"];
    if (!$("result").value) return ["Choose the result you care about.", "result"];
    if ($("change").value === $("result").value) return ["The launch and the result must be different columns.", "result"];
    if (!how()) return ["Say how people ended up with it.", "how"];
    if (!$("f-decided").hidden && !ticked("decided").length && !$("other").value.trim()) return ["Say what decided who got it. If it isn't in your file, name it.", "other"];
    if (!$("f-dated").hidden && !$("before").value) return ["Choose the result measured just before the launch.", "before"];
    if (!$("f-dated").hidden && !$("before2").value) return ["Choose the earlier measurement too.", "before2"];
    if (!$("s-traits").hidden && !$("f-known").hidden && !$("known").checked) return ["Confirm that everything you ticked was known before the launch.", "known"];
    return null;
  }

  async function run(drop) {
    const m = missing();
    if (m) {
      problem(m[0]);
      const el = $(m[1]);
      (el.matches("fieldset") ? el.querySelector("input") : el).focus();
      return;
    }
    problem("");
    const mine = ++turn;
    const kind = how(), picked = !$("f-decided").hidden, dated = !$("f-dated").hidden;
    const answers = {
      change: $("change").value, result: $("result").value, how: kind,
      got_it: $("f-got").hidden ? null : $("got").value,
      decided_by: picked ? ticked("decided") : [], decided_by_other: picked ? $("other").value.trim() : "",
      traits: kind === "unknown" ? [] : ticked("traits"), known_before: $("known").checked,
      before: dated ? $("before").value : "", before_that: dated ? $("before2").value : "", group: dated ? $("group").value : "",
      test_on: kind === "unknown" ? "" : $("test").value, drop_rows: drop,
    };
    $("go").disabled = $("drop").disabled = true;
    $("answer").hidden = true;
    const done = waiting($("run-status"), "Comparing people who are alike, then trying to break the answer…");
    try {
      const out = await post("run", new Blob([JSON.stringify(answers) + "\n", file]));
      if (mine === turn) show(out);
    } catch (e) {
      if (mine === turn) problem(e.message, e.canDrop);
    } finally {
      done();
      $("go").disabled = $("drop").disabled = false;
    }
  }

  function save(text) {
    const url = URL.createObjectURL(new Blob([text], { type: "text/markdown" }));
    const a = h("a", { href: url, download: "launch-check.md" });
    document.body.append(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  function useful() {
    const box = h("p", { class: "small", role: "status" });
    const say = async (yes) => {
      box.textContent = "Thank you.";
      try { await post("useful?yes=" + yes); } catch { /* only a count; nothing to fix for the visitor */ }
    };
    box.append("Was this useful? ", h("button", { class: "textbtn", type: "button", onclick: () => say(true) }, "Yes"), " ",
      h("button", { class: "textbtn", type: "button", onclick: () => say(false) }, "No"));
    return box;
  }

  function list(title, items) {
    return items && items.length ? [h("h3", {}, title), h("ul", { class: "plain" }, items.map((x) => h("li", {}, x)))] : [];
  }

  function show(o) {
    const refused = o.kind === "refused";
    const box = $("answer");
    box.replaceChildren(...[
      h("p", { class: "kicker" }, "Your answer"),
      h("h2", { id: "a-head" }, o.headline),
      refused ? h("p", { class: "lead" }, o.why) : h("p", { class: "lead" }, o.range, " ", o.who),
      o.plain_comparison ? h("p", { class: "callout" }, "Comparing the two groups as they are would have said ", h("b", {}, o.plain_comparison), ". They were different kinds of people to begin with, so Ceteris compared people who were alike.") : null,
      ...(refused ? [...list("What you can still say", o.can_say), ...list("What would settle it", o.settle)]
        : [h("h3", {}, "Before you rely on it"), h("p", {}, o.rests_on), h("p", {}, o.doubts)]),
      o.checks.length ? h("details", {}, h("summary", {}, "How Ceteris tried to break this answer"),
        h("ul", { class: "plain checks" }, o.checks.map((c) => h("li", {}, h("b", {}, c.question), " ", c.plain)))) : null,
      h("div", { class: "actions" },
        h("button", { class: "btn ink", type: "button", onclick: () => save(o.report) }, "Download the full report"),
        h("a", { class: "btn ghost", href: "https://github.com/pulkitaggarwal08/ceteris-agent/issues", rel: "noopener", target: "_blank" }, "Report a problem")),
      o.example ? null : useful(),
    ].filter(Boolean));
    box.hidden = false;
    box.focus({ preventScroll: true });
    box.scrollIntoView({ block: "start" });
  }

  $("file").addEventListener("change", (e) => { const f = e.target.files[0]; e.target.value = ""; if (f) openFile(f); });
  $("example").addEventListener("click", async () => {
    try {
      const r = await fetch("example-launch.csv");
      if (!r.ok) throw new Error();
      openFile(new File([await r.blob()], "example-launch.csv", { type: "text/csv" }), EXAMPLE);
    } catch {
      $("file-status").textContent = "Couldn't load the example. Try again in a minute.";
    }
  });
  form.addEventListener("change", (e) => { if (e.target.id !== "known") refresh(); $("answer").hidden = true; problem(""); });
  form.addEventListener("submit", (e) => { e.preventDefault(); run(false); });
  $("drop").addEventListener("click", () => run(true));
})();
