/* AegisReview API product page — copy buttons + scroll reveal.
   Progressive enhancement only: all content is readable without JS. */
(function () {
  "use strict";
  var reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  /* --- copy buttons on code panels --- */
  document.querySelectorAll("[data-copy-target]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      var el = document.getElementById(btn.getAttribute("data-copy-target"));
      if (!el || !navigator.clipboard) return;
      navigator.clipboard.writeText(el.innerText.trim()).then(function () {
        var prev = btn.textContent;
        btn.textContent = "Copied";
        setTimeout(function () { btn.textContent = prev; }, 1600);
      }).catch(function () { /* clipboard unavailable — leave text selectable */ });
    });
  });

  /* --- language tabs (documentation page); independent of motion prefs --- */
  var tabBtns = document.querySelectorAll("[data-ap-tab]");
  if (tabBtns.length) {
    var tabPanels = document.querySelectorAll("[data-ap-panel]");
    var activateTab = function (name) {
      tabBtns.forEach(function (b) { b.classList.toggle("on", b.getAttribute("data-ap-tab") === name); });
      tabPanels.forEach(function (p) { p.hidden = p.getAttribute("data-ap-panel") !== name; });
    };
    tabBtns.forEach(function (b) {
      b.addEventListener("click", function () { activateTab(b.getAttribute("data-ap-tab")); });
    });
    activateTab("curl");
  }

  /* --- reveal on scroll (skipped entirely for reduced-motion users) --- */
  if (reduced || !("IntersectionObserver" in window)) return;
  document.documentElement.classList.add("ap-js");
  var io = new IntersectionObserver(function (entries) {
    entries.forEach(function (entry) {
      if (entry.isIntersecting) {
        entry.target.classList.add("in");
        io.unobserve(entry.target);
      }
    });
  }, { threshold: 0.12 });
  document.querySelectorAll("[data-reveal]").forEach(function (el) { io.observe(el); });
})();
