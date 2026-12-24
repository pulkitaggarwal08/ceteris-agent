"use strict";
// The small-screen menu and the home page's drawing. No tracking, no third parties.
document.addEventListener("DOMContentLoaded", function () {
  // The scale draws itself once (CSS does the motion; people who prefer less motion see it drawn).
  requestAnimationFrame(function () { requestAnimationFrame(function () { document.documentElement.classList.add("ready"); }); });
  const menu = document.querySelector(".menu");
  const nav = document.getElementById("site-nav");
  if (!menu || !nav) return;
  menu.addEventListener("click", function () {
    menu.setAttribute("aria-expanded", String(nav.classList.toggle("open")));
  });
  document.addEventListener("keydown", function (e) {
    if (e.key === "Escape" && nav.classList.contains("open")) {
      nav.classList.remove("open");
      menu.setAttribute("aria-expanded", "false");
      menu.focus();
    }
  });
});
