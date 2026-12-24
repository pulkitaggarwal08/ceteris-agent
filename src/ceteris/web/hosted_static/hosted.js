"use strict";
// Web version only (ADR-045): the start gate, the session bar and "Delete my data now".
// The app itself (/static/app.js) is loaded only once a session exists. Text nodes only, never innerHTML.

window.CETERIS_WEB = true; // app.js reads this to say where data is kept on the web
(function () {
  const bar = document.getElementById("web-bar");
  const main = document.getElementById("app-main");
  document.body.classList.add("gate");

  function h(tag, props, ...kids) {
    const el = document.createElement(tag);
    for (const [k, v] of Object.entries(props || {})) {
      if (v === undefined || v === null || v === false) continue;
      if (k === "class") el.className = v;
      else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
      else el.setAttribute(k, v === true ? "" : v);
    }
    for (const kid of kids.flat()) {
      if (kid === null || kid === undefined || kid === false) continue;
      el.append(kid instanceof Node ? kid : document.createTextNode(String(kid)));
    }
    return el;
  }

  async function call(method, body) {
    const r = await fetch("/api/hosted/session", {
      method, credentials: "same-origin",
      headers: method === "GET" ? {} : { "X-Ceteris": "1", "Content-Type": "application/json" },
      body: body ? JSON.stringify(body) : undefined,
    });
    let data = null;
    try { data = await r.json(); } catch { /* not JSON */ }
    if (!r.ok) throw new Error((data && data.detail) || `Request failed (${r.status})`);
    return data;
  }

  function dur(m) { return m >= 60 ? `${Math.floor(m / 60)} h ${m % 60} min` : `${m} min`; }
  function hours(x) { return x === 1 ? "1 hour" : `${x} hours`; }

  function gate(st, error) {
    document.body.classList.add("gate");
    main.hidden = true;
    const start = h("button", { class: "btn primary", type: "button", onclick: async () => {
      start.disabled = true; start.textContent = "Starting…";
      try { open(await call("POST")); } catch (e) { gate(st, e.message); }
    } }, "Start");
    const own = st.uploads !== false;
    bar.replaceChildren(h("div", { class: "web-gate" },
      h("p", { class: "web-kicker" }, "Ceteris on the web"),
      h("h1", { id: "gate-title" }, "Did your launch work?"),
      h("p", { class: "lead" }, own
        ? "Try it on a made-up shop, or upload your own CSV exports and launch notes. You get how much the launch changed your numbers, or a plain \"your data can't tell\" and what to do next time."
        : "You're a PM at Marigold Pantry, a made-up grocery shop. Check three claims about its launches, look through its data, and see what Ceteris reads. Nothing is connected to a real company."),
      h("h2", {}, "Before you start"),
      h("ul", { class: "web-facts" },
        own ? h("li", {}, `Your files go to a private folder on our server for this visit only. They are deleted ${hours(st.session_hours)} after you start, ${st.idle_minutes} minutes after you leave, or when you press "Delete my data".`)
            : h("li", {}, `Your questions and results are kept for this visit only, and deleted ${hours(st.session_hours)} after you start or ${st.idle_minutes} minutes after you leave.`),
        h("li", {}, "The AI is Google's Gemini, on its free tier. It sees your question, the notes it reads, table and column names, category labels and totals, never data rows. On the free tier Google may use what it sees, so don't type anything confidential."),
        own ? h("li", {}, `Limits: files up to ${st.max_upload_mb} MB and ${Number(st.max_rows).toLocaleString()} rows, ${st.questions_per_session} questions per visit.`)
            : h("li", {}, `${st.questions_per_session} questions per visit. For your own launch, use Check your launch on the main site.`),
        h("li", {}, "One cookie keeps your visit together. No accounts, no tracking.")),
      error ? h("p", { class: "alert", role: "alert" }, error) : null,
      h("div", { class: "web-actions" }, start,
        h("a", { class: "btn", href: "/check" }, "Use your own data"),
        h("a", { class: "link", href: "/" }, "Home"))));
    bar.setAttribute("aria-labelledby", "gate-title");
  }

  function line(st) {
    const del = h("button", { class: "btn small", type: "button", onclick: async () => {
      if (!window.confirm("Delete everything from this visit now? Uploads, workspaces and saved answers are removed and can't be recovered.")) return;
      try { await call("DELETE"); } catch { /* reload either way */ }
      window.location.reload();
    } }, "Delete my data");
    bar.removeAttribute("aria-labelledby");
    bar.replaceChildren(h("div", { class: "web-line" },
      h("span", { class: "web-pill" }, "Your visit"),
      h("span", {}, `Deleted after ${st.idle_minutes} minutes away, or in ${dur(st.at_the_latest_minutes)} at the latest. ${st.questions_left} of ${st.questions_per_session} questions left.`),
      st.ai_note ? h("span", { class: "web-note" }, st.ai_note) : null,
      h("span", { class: "web-spacer" }),
      h("a", { class: "link", href: "/" }, "Home"),
      del));
  }

  let loaded = false;
  function open(st) {
    document.body.classList.remove("gate");
    main.hidden = false;
    line(st);
    window.CETERIS_NO_UPLOADS = st.uploads === false; // app.js hides the upload controls
    if (!loaded) {
      loaded = true;
      document.body.append(h("script", { src: "/static/app.js" }));
    }
  }

  async function refresh() {
    try {
      const st = await call("GET");
      if (st.active) open(st); else if (loaded) window.location.reload(); else gate(st);
    } catch (e) {
      if (!loaded) gate({ session_hours: 3, idle_minutes: 60, max_upload_mb: 10, max_rows: 200000, questions_per_session: 6 }, e.message);
    }
  }

  refresh();
  setInterval(() => { if (loaded) refresh(); }, 15000);
})();
