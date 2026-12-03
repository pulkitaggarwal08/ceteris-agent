"use strict";
// Theme (follows the system until the visitor picks one) and the small-screen menu. No tracking, no third parties.
(function () {
  const root = document.documentElement;
  let saved = null;
  try { saved = localStorage.getItem("ceteris-theme"); } catch { /* storage blocked: follow the system */ }
  

  function current() {
    const set = root.getAttribute("data-theme");
    if (set) return set;
    return window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  }

  function label(btn) {
    const next = current() === "dark" ? "light" : "dark";
    btn.setAttribute("aria-label", `Switch to ${next} theme`);
    btn.setAttribute("title", `Switch to ${next} theme`);
  }

  document.addEventListener("DOMContentLoaded", function () {
    // The hero chart draws itself once (CSS does the motion; reduced-motion users see it drawn).
    requestAnimationFrame(function () { requestAnimationFrame(function () { root.classList.add("ready"); }); });
    const btn = document.querySelector(".theme");
    if (btn) {
      label(btn);
      btn.addEventListener("click", function () {
        const next = current() === "dark" ? "light" : "dark";
        root.setAttribute("data-theme", next);
        try { localStorage.setItem("ceteris-theme", next); } catch { /* fine: this visit only */ }
        label(btn);
      });
    }
    const menu = document.querySelector(".menu");
    const nav = document.getElementById("site-nav");
    if (menu && nav) {
      menu.addEventListener("click", function () {
        const open = nav.classList.toggle("open");
        menu.setAttribute("aria-expanded", String(open));
      });
      document.addEventListener("keydown", function (e) {
        if (e.key === "Escape" && nav.classList.contains("open")) {
          nav.classList.remove("open");
          menu.setAttribute("aria-expanded", "false");
          menu.focus();
        }
      });
    }
  });
})();
