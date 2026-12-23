/* Interactive sample demo — runs the real engine (via /api/demo) against
   bundled sample projects. Progress animation is simulated and labelled;
   findings are genuine engine output on sample code. */
(function () {
  "use strict";

  var esc = function (s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  };

  var sample = "web";
  var runBtn = document.getElementById("demo-run-btn");
  var retryBtn = document.getElementById("demo-retry");
  var progressBox = document.getElementById("demo-progress");
  var barFill = document.getElementById("demo-bar-fill");
  var stageEls = Array.prototype.slice.call(document.querySelectorAll("[data-stage]"));
  var errorBox = document.getElementById("demo-error");
  var results = document.getElementById("demo-results");
  var timer = null;
  var timers = [];

  document.querySelectorAll("[data-sample]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      sample = btn.getAttribute("data-sample");
      document.querySelectorAll("[data-sample]").forEach(function (b) {
        b.classList.toggle("on", b === btn);
      });
      run();
    });
  });
  runBtn.addEventListener("click", run);
  retryBtn.addEventListener("click", run);

  function setStage(idx, pct) {
    barFill.style.width = pct + "%";
    stageEls.forEach(function (li, i) {
      li.classList.toggle("active", i === idx);
      li.classList.toggle("done", i < idx);
    });
  }

  function startProgress() {
    progressBox.hidden = false;
    errorBox.hidden = true;
    var step = 0;
    var plan = [
      [0, 8], [0, 34], [1, 52], [1, 68], [2, 80], [3, 92],
    ];
    setStage(0, 8);
    timers.forEach(clearTimeout);
    timers = plan.map(function (p, i) {
      return setTimeout(function () { setStage(p[0], p[1]); }, 260 * (i + 1));
    });
  }

  function stopProgress(ok) {
    timers.forEach(clearTimeout);
    timers = [];
    if (ok) {
      setStage(stageEls.length, 100);
      setTimeout(function () { progressBox.hidden = true; }, 450);
    } else {
      progressBox.hidden = true;
      errorBox.hidden = false;
    }
  }

  var SEV_COLORS = {
    critical: "#f87171", high: "#fb923c", medium: "#fbbf24", low: "#60a5fa", info: "#a78bfa",
  };

  function statTile(value, label) {
    return '<div class="demo-stat"><b>' + esc(value) + '</b><span>' + esc(label) + "</span></div>";
  }

  function render(data) {
    document.getElementById("demo-title").textContent =
      "Sample results — " + (data.sample_label || "Sample");
    document.getElementById("demo-summary").innerHTML =
      "Score <strong>" + esc(data.score) + "</strong> · grade <strong>" + esc(data.grade) +
      "</strong> · " + esc(data.verdict) + " · " + esc(data.files_scanned) + " files · " +
      esc(data.lines_scanned) + " lines · " + esc(data.duration_ms) + " ms. " +
      "Rule-based findings from the bundled sample — open any finding for evidence and the fix.";

    var counts = {
      critical: data.n_critical, high: data.n_high, medium: data.n_medium,
      low: data.n_low, info: data.n_info,
    };
    document.getElementById("demo-stats").innerHTML =
      statTile(data.score + " / 100", "Security score") +
      statTile(data.findings.length, "Findings") +
      statTile(counts.critical, "Critical") +
      statTile(counts.high, "High") +
      statTile(data.files_scanned, "Files scanned");

    var max = Math.max(1, counts.critical, counts.high, counts.medium, counts.low, counts.info);
    document.getElementById("demo-sevbars").innerHTML = Object.keys(counts).map(function (sev) {
      var pct = Math.round((100 * counts[sev]) / max);
      return '<div class="demo-sevbar"><span>' + esc(sev) + "</span>" +
        '<div class="track"><div class="fill" data-w="' + pct + '" style="background:' +
        SEV_COLORS[sev] + '"></div></div><span>' + esc(counts[sev]) + "</span></div>";
    }).join("");
    requestAnimationFrame(function () {
      document.querySelectorAll(".demo-sevbar .fill").forEach(function (el) {
        el.style.width = el.getAttribute("data-w") + "%";
      });
    });

    var files = {};
    data.findings.forEach(function (f) { files[f.file] = (files[f.file] || 0) + 1; });
    var affected = Object.keys(files).sort();
    document.getElementById("demo-affected").textContent =
      affected.length + " affected file(s): " + affected.join(", ");

    document.getElementById("demo-findings").innerHTML = data.findings.map(function (f, i) {
      var confidence = { high: "Confirmed · high confidence", medium: "Likely · medium confidence",
        low: "Heuristic · low confidence" }[f.confidence] || f.confidence;
      return '<div class="demo-finding">' +
        '<button type="button" class="demo-finding-head" data-finding-toggle="' + i + '" aria-expanded="false">' +
        '<span class="demo-sev sev-' + esc(f.severity) + '">' + esc(f.severity) + "</span>" +
        '<span class="t">' + esc(f.title) + "</span>" +
        '<span class="loc">' + esc(f.file) + ":" + esc(f.line) + "</span></button>" +
        '<div class="demo-finding-body" id="demo-fb-' + i + '" hidden>' +
        '<p class="meta">' + esc(f.rule_id) + " · " + esc(f.cwe) + " · " + esc(confidence) + "</p>" +
        "<h5>What was found</h5><p>" + esc(f.message) + "</p>" +
        (f.why ? "<h5>Why it matters</h5><p>" + esc(f.why) + "</p>" : "") +
        (f.code ? "<h5>Evidence</h5><pre>" + esc(f.code) + "</pre>" : "") +
        (f.fix_hint ? "<h5>Recommended fix</h5><p>" + esc(f.fix_hint) + "</p>" : "") +
        (f.fix_example ? "<h5>Fixed example</h5><pre>" + esc(f.fix_example) + "</pre>" : "") +
        "</div></div>";
    }).join("");

    document.querySelectorAll("[data-finding-toggle]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        var body = document.getElementById("demo-fb-" + btn.getAttribute("data-finding-toggle"));
        var open = body.hidden;
        body.hidden = !open;
        btn.setAttribute("aria-expanded", String(open));
      });
    });

    ["pdf", "html", "json", "sarif"].forEach(function (fmt) {
      var a = document.getElementById("rep-" + fmt);
      if (a) a.href = "/api/demo/report?sample=" + encodeURIComponent(sample) + "&fmt=" + fmt;
    });

    results.hidden = false;
    results.scrollIntoView({ behavior: "smooth", block: "start" });
  }

  function run() {
    startProgress();
    runBtn.disabled = true;
    fetch("/api/demo?sample=" + encodeURIComponent(sample), { headers: { Accept: "application/json" } })
      .then(function (r) {
        if (!r.ok) throw new Error("HTTP " + r.status);
        return r.json();
      })
      .then(function (data) {
        stopProgress(true);
        render(data);
      })
      .catch(function () {
        stopProgress(false);
      })
      .finally(function () { runBtn.disabled = false; });
  }
})();
