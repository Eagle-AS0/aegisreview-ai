/* ============================================================
   AegisReview AI — landing page interactions
   Scroll reveals, sliding nav bead, FAQ accordion, count-ups,
   sticky workflow step sync, hero preview parallax.
   ============================================================ */
(function () {
  "use strict";
  var reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  /* ---------- theme: follow the stored dashboard preference ---------- */
  try {
    var stored = localStorage.getItem("aegis.theme");
    if (stored) document.documentElement.setAttribute("data-theme", stored);
  } catch (e) { /* storage unavailable — dark default */ }

  /* ---------- scroll reveals ---------- */
  var revealEls = document.querySelectorAll("[data-reveal]");
  if (reduce) {
    revealEls.forEach(function (el) { el.classList.add("in"); });
  } else if ("IntersectionObserver" in window) {
    var io = new IntersectionObserver(function (entries) {
      entries.forEach(function (en) {
        if (en.isIntersecting) {
          en.target.classList.add("in");
          io.unobserve(en.target);
        }
      });
    }, { threshold: 0.16, rootMargin: "0px 0px -8% 0px" });
    revealEls.forEach(function (el) { io.observe(el); });
  } else {
    revealEls.forEach(function (el) { el.classList.add("in"); });
  }

  /* ---------- animated count-ups ---------- */
  function countUp(el) {
    var target = parseInt(el.getAttribute("data-count"), 10) || 0;
    if (reduce || target === 0) { el.textContent = String(target); return; }
    var dur = 1400, t0 = null;
    function step(t) {
      if (!t0) t0 = t;
      var p = Math.min((t - t0) / dur, 1);
      var eased = 1 - Math.pow(1 - p, 3);
      el.textContent = String(Math.round(target * eased));
      if (p < 1) requestAnimationFrame(step);
    }
    requestAnimationFrame(step);
  }
  var counters = document.querySelectorAll("[data-count]");
  if ("IntersectionObserver" in window) {
    var cio = new IntersectionObserver(function (entries) {
      entries.forEach(function (en) {
        if (en.isIntersecting) { countUp(en.target); cio.unobserve(en.target); }
      });
    }, { threshold: 0.5 });
    counters.forEach(function (el) { cio.observe(el); });
  } else {
    counters.forEach(countUp);
  }

  /* ---------- nav: scrolled state + sliding bead ---------- */
  var nav = document.getElementById("l-nav");
  function onScroll() {
    if (nav) nav.classList.toggle("scrolled", window.scrollY > 24);
  }
  onScroll();
  window.addEventListener("scroll", onScroll, { passive: true });

  var links = document.getElementById("l-links");
  var bead = document.getElementById("l-bead");
  if (links && bead && !reduce) {
    links.addEventListener("pointermove", function (ev) {
      var a = ev.target.closest("a");
      if (!a) return;
      var lr = links.getBoundingClientRect(), ar = a.getBoundingClientRect();
      bead.style.width = ar.width + "px";
      bead.style.transform = "translateX(" + (ar.left - lr.left - 4) + "px)";
      bead.classList.add("on");
    });
    links.addEventListener("pointerleave", function () { bead.classList.remove("on"); });
  }

  /* ---------- mobile menu ---------- */
  var burger = document.getElementById("l-burger");
  if (burger && links) {
    burger.addEventListener("click", function () {
      var open = links.classList.toggle("open");
      burger.setAttribute("aria-expanded", String(open));
    });
    links.addEventListener("click", function (ev) {
      if (ev.target.tagName === "A") {
        links.classList.remove("open");
        burger.setAttribute("aria-expanded", "false");
      }
    });
  }

  /* ---------- FAQ accordion ---------- */
  document.querySelectorAll(".l-faq-item").forEach(function (item) {
    var btn = item.querySelector("button");
    if (!btn) return;
    btn.addEventListener("click", function () {
      var open = item.classList.toggle("open");
      btn.setAttribute("aria-expanded", String(open));
    });
  });

  /* ---------- sticky workflow: sync visual to step in view ---------- */
  var wfSteps = document.querySelectorAll(".wf-step");
  var wfScreens = document.querySelectorAll(".wf-screen");
  if (wfSteps.length && wfScreens.length && "IntersectionObserver" in window) {
    function setStep(n) {
      wfScreens.forEach(function (s) {
        s.classList.toggle("on", s.getAttribute("data-step") === String(n));
      });
      wfSteps.forEach(function (s) {
        s.classList.toggle("active", s.getAttribute("data-step") === String(n));
      });
    }
    setStep(0);
    var wio = new IntersectionObserver(function (entries) {
      entries.forEach(function (en) {
        if (en.isIntersecting) setStep(en.target.getAttribute("data-step"));
      });
    }, { threshold: 0.55, rootMargin: "-18% 0px -32% 0px" });
    wfSteps.forEach(function (s) { wio.observe(s); });
  } else if (wfScreens.length) {
    wfScreens[0].classList.add("on");
  }

  /* ---------- 2.5D motion: hero depth parallax + preview tilt ----------
     Three depth planes follow the pointer (far grid → mid orbs → near
     text) while the product window tilts in3D and settles from a deeper
     angle as it scrolls into view. Transform/opacity only, rAF-lerped,
     desktop pointers only, fully disabled under prefers-reduced-motion. */
  var hero = document.querySelector(".l-hero");
  var preview = document.getElementById("l-preview");
  var fine = window.matchMedia("(pointer: fine)").matches;

  if (!reduce && (hero || preview)) {
    var mx = 0, my = 0, tmx = 0, tmy = 0;          // hero pointer (−0.5…0.5)
    var trx = 0, tryY = 0, ttrx = 0, ttry = 0;      // preview tilt (deg)
    var srx = 9;                                    // scroll settle (deg)
    var raf = null;

    function frame() {
      mx += (tmx - mx) * 0.055;
      my += (tmy - my) * 0.055;
      trx += (ttrx - trx) * 0.085;
      tryY += (ttry - tryY) * 0.085;
      if (hero) {
        hero.style.setProperty("--mx", mx.toFixed(4));
        hero.style.setProperty("--my", my.toFixed(4));
      }
      if (preview) {
        var win = preview.querySelector(".lp-window");
        if (win) {
          win.style.setProperty("--trx", trx.toFixed(3));
          win.style.setProperty("--try", tryY.toFixed(3));
          win.style.setProperty("--srx", srx.toFixed(3));
        }
      }
      var settled = Math.abs(tmx - mx) < 0.001 && Math.abs(tmy - my) < 0.001 &&
                    Math.abs(ttrx - trx) < 0.03 && Math.abs(ttry - tryY) < 0.03;
      raf = settled ? null : requestAnimationFrame(frame);
    }
    function kick() { if (!raf) raf = requestAnimationFrame(frame); }

    if (hero && fine) {
      hero.addEventListener("pointermove", function (ev) {
        var r = hero.getBoundingClientRect();
        tmx = (ev.clientX - r.left) / r.width - 0.5;
        tmy = (ev.clientY - r.top) / r.height - 0.5;
        kick();
      });
      hero.addEventListener("pointerleave", function () { tmx = 0; tmy = 0; kick(); });
    }

    if (preview && fine) {
      preview.addEventListener("pointermove", function (ev) {
        var r = preview.getBoundingClientRect();
        var x = (ev.clientX - r.left) / r.width - 0.5;
        var y = (ev.clientY - r.top) / r.height - 0.5;
        ttrx = -y * 5;    // ±2.5° pitch
        ttry = x * 8;     // ±4° yaw
        kick();
      });
      preview.addEventListener("pointerleave", function () { ttrx = 0; ttry = 0; kick(); });
    }

    if (preview) {
      var settle = function () {
        var r = preview.getBoundingClientRect();
        var p = Math.min(Math.max(1 - r.top / (window.innerHeight * 0.95), 0), 1);
        srx = 9 - p * 5;   // enters at 9°, settles to 4°
        kick();
      };
      settle();
      window.addEventListener("scroll", settle, { passive: true });
    }
  }
})();
