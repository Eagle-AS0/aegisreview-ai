/* ============================================================
   AegisReview AI — landing page interactions
   Intro panel, shader-ribbon hero (WebGL with canvas-2D
   fallback), parallax stars, four independent track
   animations, spectrum field, scroll reveals and nav. Every canvas animation is
   registered with one rAF loop, paused off-screen via
   IntersectionObserver, cleaned up on resize, and rendered
   as a single static frame under prefers-reduced-motion.
   ============================================================ */
(function () {
  "use strict";
  var reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  /* ---------- theme: follow the stored dashboard preference ---------- */
  try {
    var stored = localStorage.getItem("aegis.theme");
    if (stored) document.documentElement.setAttribute("data-theme", stored);
  } catch (e) { /* storage unavailable — dark default */ }

  /* ---------- intro panel ---------- */
  var intro = document.getElementById("intro");
  function dismissIntro() {
    if (!intro || intro.dataset.done) return;
    intro.dataset.done = "1";
    intro.classList.add("done");
    document.body.classList.remove("intro-active");
    document.body.classList.add("ready");
    var el = intro;
    setTimeout(function () { if (el.parentNode) el.parentNode.removeChild(el); }, 750);
  }
  if (intro && !reduce) {
    document.body.classList.add("intro-active");
    setTimeout(dismissIntro, 1550);
    intro.addEventListener("pointerdown", dismissIntro, { once: true });
    window.addEventListener("keydown", dismissIntro, { once: true });
  } else {
    if (intro && intro.parentNode) intro.parentNode.removeChild(intro);
    document.body.classList.add("ready");
  }

  /* ---------- headline: character-by-character entrance (42ms steps) ----------
     Words are wrapped in .word spans (inline-block, nowrap) so a line can
     only break BETWEEN words — the animated .char spans must never split a
     word across lines. Real spaces are kept between word spans. */
  var headline = document.getElementById("hero-headline");
  if (headline && !reduce) {
    var text = headline.textContent.trim();
    headline.textContent = "";
    var wrap = document.createElement("span");
    wrap.setAttribute("aria-hidden", "true");
    var charIndex = 0;
    text.split(/\s+/).forEach(function (word, wi, arr) {
      var w = document.createElement("span");
      w.className = "word";
      word.split("").forEach(function (ch) {
        var s = document.createElement("span");
        s.className = "char";
        s.textContent = ch;
        s.style.setProperty("--cd", (charIndex++ * 42) + "ms");
        w.appendChild(s);
      });
      wrap.appendChild(w);
      if (wi < arr.length - 1) wrap.appendChild(document.createTextNode(" "));
    });
    headline.appendChild(wrap);
  }

  /* ---------- scroll reveals (once, threshold 0.16) ---------- */
  var revealEls = document.querySelectorAll("[data-reveal]");
  if (reduce || !("IntersectionObserver" in window)) {
    revealEls.forEach(function (el) { el.classList.add("in"); });
  } else {
    var rio = new IntersectionObserver(function (entries) {
      entries.forEach(function (en) {
        if (en.isIntersecting) { en.target.classList.add("in"); rio.unobserve(en.target); }
      });
    }, { threshold: 0.16, rootMargin: "0px 0px -8% 0px" });
    revealEls.forEach(function (el) { rio.observe(el); });
  }

  /* ---------- nav: scrolled state + mobile menu ---------- */
  var nav = document.getElementById("l-nav");
  function onScrollNav() { if (nav) nav.classList.toggle("scrolled", window.scrollY > 24); }
  onScrollNav();
  window.addEventListener("scroll", onScrollNav, { passive: true });

  var links = document.getElementById("l-links");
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

  /* ================================================================
     Canvas animation registry
     ================================================================ */
  var DPR = Math.min(window.devicePixelRatio || 1, 1.75);
  var anims = [];   // { el, draw(t, w, h), visible }
  var rafId = null;

  function fit(canvas) {
    var w = canvas.clientWidth || canvas.parentElement.clientWidth || 300;
    var h = canvas.clientHeight || canvas.parentElement.clientHeight || 150;
    var cw = Math.round(w * DPR), ch = Math.round(h * DPR);
    if (canvas.width !== cw || canvas.height !== ch) { canvas.width = cw; canvas.height = ch; }
    return { w: w, h: h };
  }

  function loop(ts) {
    var t = ts / 1000;
    var anyVisible = false;
    anims.forEach(function (a) {
      if (a.visible) { anyVisible = true; a.draw(t); }
    });
    rafId = anyVisible ? requestAnimationFrame(loop) : null;
  }
  function kick() { if (!rafId && !reduce) rafId = requestAnimationFrame(loop); }

  function register(canvas, draw, rootEl) {
    if (!canvas) return;
    var entry = { el: canvas, draw: draw, visible: false };
    anims.push(entry);
    function renderStatic() {
      var s = fit(canvas);
      draw(0.0001, s);
    }
    entry.renderStatic = renderStatic;
    if (reduce) { renderStatic(); return; }
    if ("IntersectionObserver" in window) {
      var io = new IntersectionObserver(function (entries) {
        entries.forEach(function (en) {
          entry.visible = en.isIntersecting;
          if (entry.visible) kick();
        });
      }, { threshold: 0.08 });
      io.observe(rootEl || canvas);
    } else {
      entry.visible = true; kick();
    }
  }

  /* ================================================================
     Hero: WebGL sine ribbons (additive) with 2-D fallback
     ================================================================ */
  var heroCanvas = document.getElementById("hero-canvas");
  var heroSection = document.querySelector(".l-hero");
  var gl = null, glProg = null, glLoc = null;
  if (heroCanvas && !reduce) {
    try { gl = heroCanvas.getContext("webgl", { antialias: true, alpha: false }) || heroCanvas.getContext("experimental-webgl"); } catch (e) { gl = null; }
  }
  if (gl) {
    var VERT = "attribute vec2 p; void main(){ gl_Position = vec4(p, 0.0, 1.0); }";
    var FRAG = [
      "precision highp float;",
      "uniform vec2 u_res; uniform float u_t;",
      "float ribbon(vec2 uv, float center, float amp, float freq, float speed, float phase, float width){",
      "  float env = 0.62 + 0.38 * sin(uv.x * 2.4 - u_t * 0.32 + phase);",
      "  float y = center + amp * sin(uv.x * freq + u_t * speed + phase) * env;",
      "  float d = (uv.y - y) / width;",
      "  return exp(-d * d);",
      "}",
      "void main(){",
      "  vec2 uv = gl_FragCoord.xy / u_res;",
      "  vec2 v = vec2(uv.x, 1.0 - uv.y);",
      "  vec3 col = vec3(0.020, 0.024, 0.051);",
      "  vec2 c = (v - vec2(0.5, 0.46)) * vec2(1.25, 1.9);",
      "  col += vec3(0.10, 0.11, 0.26) * exp(-dot(c, c) * 2.1);",
      "  float ends = smoothstep(0.0, 0.16, v.x) * smoothstep(1.0, 0.84, v.x);",
      "  col += vec3(0.36, 0.36, 0.95) * ribbon(v, 0.60, 0.075, 6.3, 0.55, 0.0, 0.050) * 0.85 * ends;",
      "  col += vec3(0.63, 0.40, 0.95) * ribbon(v, 0.475, 0.105, 4.4, 0.38, 2.1, 0.068) * 0.70 * ends;",
      "  col += vec3(0.24, 0.79, 0.90) * ribbon(v, 0.355, 0.060, 8.2, 0.68, 4.0, 0.040) * 0.75 * ends;",
      "  float vig = 1.0 - 0.55 * smoothstep(0.45, 1.05, length((v - vec2(0.5, 0.48)) * vec2(1.15, 1.45)));",
      "  col *= vig;",
      "  gl_FragColor = vec4(col, 1.0);",
      "}"
    ].join("\n");
    function shader(type, src) {
      var s = gl.createShader(type);
      gl.shaderSource(s, src); gl.compileShader(s);
      return gl.getShaderParameter(s, gl.COMPILE_STATUS) ? s : null;
    }
    try {
      var vs = shader(gl.VERTEX_SHADER, VERT), fs = shader(gl.FRAGMENT_SHADER, FRAG);
      if (vs && fs) {
        glProg = gl.createProgram();
        gl.attachShader(glProg, vs); gl.attachShader(glProg, fs);
        gl.linkProgram(glProg);
        if (gl.getProgramParameter(glProg, gl.LINK_STATUS)) {
          gl.useProgram(glProg);
          var buf = gl.createBuffer();
          gl.bindBuffer(gl.ARRAY_BUFFER, buf);
          gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);
          var loc = gl.getAttribLocation(glProg, "p");
          gl.enableVertexAttribArray(loc);
          gl.vertexAttribPointer(loc, 2, gl.FLOAT, false, 0, 0);
          glLoc = { res: gl.getUniformLocation(glProg, "u_res"), t: gl.getUniformLocation(glProg, "u_t") };
        } else { gl = null; }
      } else { gl = null; }
    } catch (e) { gl = null; }
    if (!gl && heroCanvas) { /* fall through to the 2-D path below */ }
  }

  function drawHero2D(ctx, w, h, t) {
    ctx.fillStyle = "#05060c";
    ctx.fillRect(0, 0, w, h);
    var glow = ctx.createRadialGradient(w * 0.5, h * 0.46, 0, w * 0.5, h * 0.46, Math.max(w, h) * 0.55);
    glow.addColorStop(0, "rgba(88,92,200,0.20)");
    glow.addColorStop(1, "rgba(88,92,200,0)");
    ctx.fillStyle = glow;
    ctx.fillRect(0, 0, w, h);
    var ribbons = [
      { c: 0.60, amp: 0.075, f: 6.3, s: 0.55, ph: 0.0, col: "99,102,241", lw: 26, a: 0.16 },
      { c: 0.475, amp: 0.105, f: 4.4, s: 0.38, ph: 2.1, col: "167,139,250", lw: 34, a: 0.13 },
      { c: 0.355, amp: 0.060, f: 8.2, s: 0.68, ph: 4.0, col: "34,211,238", lw: 18, a: 0.18 }
    ];
    ctx.save();
    ctx.globalCompositeOperation = "lighter";
    ribbons.forEach(function (r) {
      [r.lw, 2.5].forEach(function (lw, pass) {
        ctx.beginPath();
        for (var x = -10; x <= w + 10; x += 6) {
          var u = x / w;
          var env = 0.62 + 0.38 * Math.sin(u * 2.4 - t * 0.32 + r.ph);
          var y = h * r.c + Math.sin(u * r.f + t * r.s + r.ph) * env * h * r.amp;
          if (x === -10) ctx.moveTo(x, y); else ctx.lineTo(x, y);
        }
        ctx.lineWidth = lw;
        ctx.lineCap = "round";
        ctx.strokeStyle = "rgba(" + r.col + "," + (pass === 0 ? r.a : Math.min(1, r.a + 0.55)) + ")";
        ctx.stroke();
      });
    });
    ctx.restore();
    var vig = ctx.createRadialGradient(w * 0.5, h * 0.48, Math.min(w, h) * 0.42, w * 0.5, h * 0.48, Math.max(w, h) * 0.78);
    vig.addColorStop(0, "rgba(0,0,0,0)");
    vig.addColorStop(1, "rgba(3,4,8,0.55)");
    ctx.fillStyle = vig;
    ctx.fillRect(0, 0, w, h);
  }

  if (heroCanvas) {
    if (gl && glProg) {
      register(heroCanvas, function (t) {
        var s = fit(heroCanvas);
        gl.viewport(0, 0, heroCanvas.width, heroCanvas.height);
        gl.uniform2f(glLoc.res, heroCanvas.width, heroCanvas.height);
        gl.uniform1f(glLoc.t, t);
        gl.drawArrays(gl.TRIANGLES, 0, 3);
        void s;
      }, heroSection);
    } else {
      var heroCtx = heroCanvas.getContext("2d");
      if (heroCtx) {
        register(heroCanvas, function (t) {
          var s = fit(heroCanvas);
          heroCtx.setTransform(DPR, 0, 0, DPR, 0, 0);
          drawHero2D(heroCtx, s.w, s.h, reduce ? 1.4 : t);
        }, heroSection);
      }
    }
  }

  /* ================================================================
     Four-track engine tiles — one animation per tile
     ================================================================ */
  function trackBase(ctx, w, h) {
    ctx.clearRect(0, 0, w, h);
    ctx.fillStyle = "#080a12";
    ctx.fillRect(0, 0, w, h);
  }
  var trackDraws = {
    /* 1 — travelling waveform */
    wave: function (ctx, w, h, t) {
      trackBase(ctx, w, h);
      var mid = h / 2;
      [[0, "rgba(99,102,241,0.92)", 1.8, 26], [2.2, "rgba(34,211,238,0.55)", 1.3, 18]].forEach(function (cfg) {
        ctx.beginPath();
        for (var x = 0; x <= w; x += 3) {
          var u = x / w;
          var y = mid + Math.sin(u * 9 - t * 2.1 + cfg[0]) * cfg[3] * (0.55 + 0.45 * Math.sin(u * 3.2 - t * 0.7 + cfg[0]))
                  + Math.sin(u * 23 - t * 3.4 + cfg[0]) * 4;
          if (x === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
        }
        ctx.strokeStyle = cfg[1]; ctx.lineWidth = cfg[2]; ctx.stroke();
      });
      ctx.fillStyle = "rgba(226,231,245,0.5)";
      for (var gx = 0; gx <= w; gx += w / 8) ctx.fillRect(gx, h - 12, 1, 5);
    },
    /* 2 — oscillating two-row block grid (taint propagation) */
    blocks: function (ctx, w, h, t) {
      trackBase(ctx, w, h);
      var cols = 14, rows = 2, gap = 5;
      var bw = (w - gap * (cols + 1)) / cols;
      var base1 = h * 0.52, base2 = h * 0.86, maxH = h * 0.30;
      for (var r = 0; r < rows; r++) {
        for (var c = 0; c < cols; c++) {
          var ph = c * 0.55 + r * 1.9;
          var v = 0.5 + 0.5 * Math.sin(t * 1.9 + ph + Math.sin(t * 0.6 + c * 0.3) * 1.4);
          var bh = 4 + v * maxH * (r === 0 ? 1 : 0.72);
          var x = gap + c * (bw + gap);
          var yBase = r === 0 ? base1 : base2;
          var hot = v > 0.78;
          ctx.fillStyle = r === 0
            ? (hot ? "rgba(99,102,241,0.95)" : "rgba(99,102,241," + (0.25 + v * 0.5) + ")")
            : (hot ? "rgba(34,211,238,0.85)" : "rgba(34,211,238," + (0.16 + v * 0.38) + ")");
          ctx.beginPath();
          ctx.rect(x, yBase - bh, bw, bh);
          ctx.fill();
        }
      }
    },
    /* 3 — four horizontal lines, different frequencies (risk scoring) */
    lines: function (ctx, w, h, t) {
      trackBase(ctx, w, h);
      var cfgs = [
        { y: 0.24, f: 3.2, s: 1.1, a: 7, col: "99,102,241" },
        { y: 0.42, f: 5.8, s: 1.7, a: 9, col: "167,139,250" },
        { y: 0.60, f: 8.6, s: 2.4, a: 6, col: "34,211,238" },
        { y: 0.78, f: 13.0, s: 3.1, a: 4, col: "148,163,184" }
      ];
      cfgs.forEach(function (cfg) {
        ctx.beginPath();
        for (var x = 0; x <= w; x += 3) {
          var u = x / w;
          var y = h * cfg.y + Math.sin(u * cfg.f * 2.2 + t * cfg.s) * cfg.a + Math.sin(u * cfg.f * 5.1 - t * cfg.s * 1.6) * cfg.a * 0.35;
          if (x === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
        }
        ctx.strokeStyle = "rgba(" + cfg.col + ",0.9)";
        ctx.lineWidth = 1.6;
        ctx.stroke();
      });
    },
    /* 4 — circular ring with sweeping arc and centre dot (verification loop) */
    ring: function (ctx, w, h, t) {
      trackBase(ctx, w, h);
      var cx = w / 2, cy = h / 2, r = Math.min(w, h) * 0.34;
      ctx.beginPath();
      ctx.arc(cx, cy, r, 0, Math.PI * 2);
      ctx.strokeStyle = "rgba(148,163,184,0.22)";
      ctx.lineWidth = 2;
      ctx.stroke();
      var start = t * 0.9 - Math.PI / 2;
      ctx.beginPath();
      ctx.arc(cx, cy, r, start, start + 1.9);
      ctx.strokeStyle = "#6366f1";
      ctx.lineWidth = 3;
      ctx.lineCap = "round";
      ctx.stroke();
      ctx.beginPath();
      ctx.arc(cx, cy, 3 + Math.sin(t * 2.4) * 1.1, 0, Math.PI * 2);
      ctx.fillStyle = "#22d3ee";
      ctx.fill();
    }
  };

  /* ================================================================
     Parallax stars: three depth layers that drift, twinkle and
     shift with pointer + scroll at different rates; an occasional
     shooting star. Layered above the ribbons, below the veil.
     Static single frame under prefers-reduced-motion (registry).
     ================================================================ */
  var starsCanvas = document.getElementById("stars-canvas");
  if (starsCanvas) {
    var starCtx = starsCanvas.getContext("2d");
    if (starCtx) {
      var STAR_LAYERS = [
        { depth: 0.22, count: 110, rMin: 0.5, rMax: 1.0, alpha: 0.55 },
        { depth: 0.55, count: 64, rMin: 0.9, rMax: 1.6, alpha: 0.75 },
        { depth: 1.0, count: 26, rMin: 1.4, rMax: 2.3, alpha: 0.95 }
      ];
      var STAR_COLORS = ["226,232,255", "226,232,255", "165,180,252", "103,232,249"];
      var starField = [];
      var starW = 0, starH = 0;
      var starSeed = 1234567;
      function srand() {
        starSeed = (starSeed * 1664525 + 1013904223) % 4294967296;
        return starSeed / 4294967296;
      }
      function buildStars(w, h) {
        starField = [];
        starSeed = 987654321;
        var scale = Math.min(1.6, Math.max(0.45, (w * h) / (1600 * 900)));
        STAR_LAYERS.forEach(function (layer) {
          var n = Math.round(layer.count * scale);
          for (var i = 0; i < n; i++) {
            starField.push({
              x: srand() * w,
              y: srand() * h,
              r: layer.rMin + srand() * (layer.rMax - layer.rMin),
              depth: layer.depth,
              base: layer.alpha * (0.55 + srand() * 0.45),
              tw: 0.5 + srand() * 1.8,
              ph: srand() * 6.2832,
              vx: (srand() - 0.5) * 6 * (0.3 + layer.depth),
              vy: (srand() - 0.5) * 3 * (0.3 + layer.depth),
              col: STAR_COLORS[Math.floor(srand() * STAR_COLORS.length)]
            });
          }
        });
        starW = w;
        starH = h;
      }
      var parTX = 0, parTY = 0, parX = 0, parY = 0, starLastT = 0;
      if (!reduce && heroSection) {
        heroSection.addEventListener("pointermove", function (e) {
          parTX = (e.clientX / Math.max(1, window.innerWidth) - 0.5) * 2;
          parTY = (e.clientY / Math.max(1, window.innerHeight) - 0.5) * 2;
        }, { passive: true });
      }
      var shooter = null, nextShoot = 3.5;
      register(starsCanvas, function (t) {
        var s = fit(starsCanvas);
        var w = s.w, h = s.h;
        if (w !== starW || h !== starH) buildStars(w, h);
        var dt = (starLastT && t > starLastT) ? Math.min(0.05, t - starLastT) : 0.016;
        starLastT = t;
        if (!reduce) {
          var k = Math.min(1, dt * 3.5);
          parX += (parTX - parX) * k;
          parY += (parTY - parY) * k;
        }
        var scrollOff = reduce ? 0 : Math.min(window.scrollY || 0, h) * 0.14;
        starCtx.setTransform(DPR, 0, 0, DPR, 0, 0);
        starCtx.clearRect(0, 0, w, h);
        for (var i = 0; i < starField.length; i++) {
          var st = starField[i];
          if (!reduce) {
            st.x += st.vx * dt;
            st.y += st.vy * dt;
            if (st.x < -24) st.x = w + 24; else if (st.x > w + 24) st.x = -24;
            if (st.y < -24) st.y = h + 24; else if (st.y > h + 24) st.y = -24;
          }
          var ox = parX * 16 * st.depth;
          var oy = parY * 10 * st.depth - scrollOff * st.depth;
          var a = st.base * (0.72 + 0.28 * Math.sin(t * st.tw + st.ph));
          starCtx.fillStyle = "rgba(" + st.col + "," + a.toFixed(3) + ")";
          starCtx.beginPath();
          starCtx.arc(st.x + ox, st.y + oy, st.r, 0, 6.2832);
          starCtx.fill();
          if (st.r > 1.9) {
            /* soft halo on the brightest near stars */
            starCtx.fillStyle = "rgba(" + st.col + "," + (a * 0.16).toFixed(3) + ")";
            starCtx.beginPath();
            starCtx.arc(st.x + ox, st.y + oy, st.r * 3.1, 0, 6.2832);
            starCtx.fill();
          }
        }
        /* shooting star: occasional diagonal streak with a fading trail */
        if (!reduce) {
          if (!shooter && t > nextShoot) {
            var ang = 0.62 + Math.random() * 0.18;
            var spd = 380 + Math.random() * 160;
            shooter = {
              x: w * (0.45 + Math.random() * 0.5),
              y: h * (0.06 + Math.random() * 0.26),
              vx: -Math.cos(ang) * spd,
              vy: Math.sin(ang) * spd,
              t0: t
            };
          }
          if (shooter) {
            var age = t - shooter.t0;
            var life = 0.85;
            if (age < 0 || age >= life) {
              shooter = null;
              nextShoot = t + 4 + Math.random() * 6;
            } else {
              var hx = shooter.x + shooter.vx * age;
              var hy = shooter.y + shooter.vy * age;
              var tx2 = hx - shooter.vx * 0.16;
              var ty2 = hy - shooter.vy * 0.16;
              var fade = Math.sin((age / life) * Math.PI);
              var grad = starCtx.createLinearGradient(tx2, ty2, hx, hy);
              grad.addColorStop(0, "rgba(165,180,252,0)");
              grad.addColorStop(0.75, "rgba(199,210,254," + (0.55 * fade).toFixed(3) + ")");
              grad.addColorStop(1, "rgba(255,255,255," + (0.95 * fade).toFixed(3) + ")");
              starCtx.strokeStyle = grad;
              starCtx.lineWidth = 1.7;
              starCtx.lineCap = "round";
              starCtx.beginPath();
              starCtx.moveTo(tx2, ty2);
              starCtx.lineTo(hx, hy);
              starCtx.stroke();
              starCtx.fillStyle = "rgba(255,255,255," + (0.9 * fade).toFixed(3) + ")";
              starCtx.beginPath();
              starCtx.arc(hx, hy, 1.8, 0, 6.2832);
              starCtx.fill();
            }
          }
        }
      }, heroSection);
    }
  }

  document.querySelectorAll(".track-canvas").forEach(function (canvas) {
    var kind = canvas.getAttribute("data-track");
    var draw = trackDraws[kind];
    if (!draw) return;
    var ctx2d = canvas.getContext("2d");
    if (!ctx2d) return;
    register(canvas, function (t) {
      var s = fit(canvas);
      ctx2d.setTransform(DPR, 0, 0, DPR, 0, 0);
      draw(ctx2d, s.w, s.h, reduce ? 1.2 : t);
    });
  });

  /* ================================================================
     Spectrum field — 72 bars, one selected band, live Hz readout
     ================================================================ */
  var specCanvas = document.getElementById("spectrum-canvas");
  var hzEl = document.getElementById("spectrum-hz");

  /* ---------- selected band ↔ vulnerability list row sync ---------- */
  var bandRows = Array.prototype.slice.call(
    document.querySelectorAll(".detect-list li[data-band]"));
  var bandCaption = document.querySelector(".spectrum-caption");
  var lastBandRow = -1;
  function rowForCentre(centre) {
    if (!bandRows.length) return -1;
    var MIN = 19, MAX = 49;                       // sweep range of the band centre
    var frac = (Math.min(Math.max(centre, MIN), MAX) - MIN) / (MAX - MIN);
    return Math.min(bandRows.length - 1, Math.floor(frac * bandRows.length));
  }
  function syncBand(centre) {
    var idx = rowForCentre(centre);
    if (idx === lastBandRow || idx < 0) return;
    bandRows.forEach(function (li, i) { li.classList.toggle("active", i === idx); });
    if (bandCaption) {
      var row = bandRows[idx];
      if (row) bandCaption.textContent =
        "finding spectrum — selected band: " +
        row.getAttribute("data-band").toLowerCase() + " · " +
        row.getAttribute("data-cwe").toLowerCase();
    }
    lastBandRow = idx;
  }

  if (specCanvas) {
    var sctx = specCanvas.getContext("2d");
    if (sctx) {
      var lastHz = "";
      register(specCanvas, function (t) {
        var s = fit(specCanvas);
        var w = s.w, h = s.h;
        sctx.setTransform(DPR, 0, 0, DPR, 0, 0);
        sctx.clearRect(0, 0, w, h);
        sctx.fillStyle = "#080a12";
        sctx.fillRect(0, 0, w, h);
        var N = 72;
        var scanT = reduce ? 0.8 : t;
        var centre = 34 + Math.sin(scanT * 0.16) * 15;      // selected-band centre sweeps slowly
        var half = 4.5;                                      // 9-bar selected band
        var baseY = h - 34, topY = 18;
        var slot = w / N;
        var barW = Math.max(2, slot - 2.5);
        for (var i = 0; i < N; i++) {
          var env = Math.exp(-Math.pow((i - 30) / 15, 2)) * 0.78
                  + Math.exp(-Math.pow((i - 53) / 9, 2)) * 0.42 + 0.07;
          var lvl = env * (0.72 + 0.22 * Math.sin(scanT * 1.3 + i * 0.55) + 0.11 * Math.sin(scanT * 3.1 + i * 1.7));
          lvl = Math.max(0.04, Math.min(1, lvl));
          var bh = lvl * (baseY - topY);
          var x = i * slot + (slot - barW) / 2;
          var selected = Math.abs(i - centre) <= half;
          sctx.fillStyle = selected ? "#6366f1" : "rgba(148,163,255,0.20)";
          sctx.fillRect(x, baseY - bh, barW, bh);
        }
        /* stroked marker around the selected band */
        var mx = (centre - half - 0.5) * slot + 1;
        var mw = (half * 2 + 1) * slot - 2;
        sctx.strokeStyle = "rgba(129,140,248,0.95)";
        sctx.lineWidth = 1.5;
        sctx.strokeRect(mx, 10, mw, baseY - 10 + 12);
        /* log-scale frequency of the band centre: 20 Hz – 20 kHz */
        var freq = 20 * Math.pow(1000, centre / (N - 1));
        var label = freq >= 1000 ? (freq / 1000).toFixed(2) + " kHz" : Math.round(freq) + " Hz";
        if (hzEl && label !== lastHz) { lastHz = label; hzEl.textContent = label; }
        /* keep the vulnerability list in sync with the selected band: the
           band centre sweeps 19..49, mapped onto the 8 detect-list rows */
        syncBand(centre);
      }, specCanvas.parentElement);
    }
  }

  /* ---------- resize: refit every canvas; static redraw if reduced ---------- */
  var resizeTimer = null;
  window.addEventListener("resize", function () {
    clearTimeout(resizeTimer);
    resizeTimer = setTimeout(function () {
      anims.forEach(function (a) { if (a.renderStatic) a.renderStatic(); });
      kick();
    }, 120);
  }, { passive: true });

  kick();
})();
