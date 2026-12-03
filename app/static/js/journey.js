/* AURA Journey: scene switching, scroll parallax and the time-of-day hospital window.
   Vanilla JS, CSP-safe: only sets data attributes, CSS custom properties and textContent.
   No network requests: time and season come from the visitor's own clock.
   Demo override for presentations: ?time=dawn|day|dusk|night&season=winter|spring|summer|autumn */
(function () {
  "use strict";

  var root = document.querySelector("[data-jx]");
  if (!root) { return; }

  var scenes = Array.prototype.slice.call(root.querySelectorAll("[data-jx-scene]"));
  var dots = Array.prototype.slice.call(root.querySelectorAll("[data-jx-dot]"));
  var progress = root.querySelector(".jx-progress");
  var clockLabel = root.querySelector("[data-jx-clock]");
  var reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)");

  var TIMES = ["dawn", "day", "dusk", "night"];
  var SEASONS = ["winter", "spring", "summer", "autumn"];
  var TIME_LABEL = { dawn: "Sunrise", day: "Daytime", dusk: "Sunset", night: "Night" };
  var SEASON_LABEL = { winter: "winter, snowing", spring: "spring", summer: "summer", autumn: "autumn" };

  /* ---------------- time of day + season (allowlisted override only) ---------------- */
  function override(name, allowed) {
    var value = new URLSearchParams(window.location.search).get(name);
    return value && allowed.indexOf(value) !== -1 ? value : null;
  }

  function timeOfDay(hour) {
    if (hour >= 5 && hour < 8) { return "dawn"; }
    if (hour >= 8 && hour < 17) { return "day"; }
    if (hour >= 17 && hour < 20) { return "dusk"; }
    return "night";
  }

  function season(month) {
    if (month === 11 || month <= 1) { return "winter"; }
    if (month <= 4) { return "spring"; }
    if (month <= 7) { return "summer"; }
    return "autumn";
  }

  function pad(n) { return (n < 10 ? "0" : "") + n; }

  function updateWindow() {
    var now = new Date();
    var forcedTime = override("time", TIMES);
    var forcedSeason = override("season", SEASONS);
    var t = forcedTime || timeOfDay(now.getHours());
    var s = forcedSeason || season(now.getMonth());
    root.setAttribute("data-time", t);
    root.setAttribute("data-season", s);
    if (clockLabel) {
      var when = forcedTime || forcedSeason ? "Demo view" : "Your local time " + pad(now.getHours()) + ":" + pad(now.getMinutes());
      clockLabel.textContent = when + " · " + TIME_LABEL[t] + " · " + SEASON_LABEL[s];
    }
  }
  updateWindow();
  window.setInterval(updateWindow, 60000);
  // Enable scene/sky transitions only after the initial state has been applied.
  window.setTimeout(function () { root.classList.add("is-ready"); }, 120);

  /* ---------------- active scene (background + progress dots) ---------------- */
  function activate(name) {
    if (root.getAttribute("data-scene") === name) { return; }
    root.setAttribute("data-scene", name);
    dots.forEach(function (dot) {
      if (dot.getAttribute("data-jx-dot") === name) { dot.setAttribute("aria-current", "step"); }
      else { dot.removeAttribute("aria-current"); }
    });
  }

  /* ---------------- parallax: --jx-p in [-1, 1] per scene ---------------- */
  var ticking = false;
  function measure() {
    ticking = false;
    var vh = window.innerHeight || 1;
    var best = null;
    var bestDist = Infinity;
    scenes.forEach(function (scene) {
      var rect = scene.getBoundingClientRect();
      var centre = rect.top + rect.height / 2;
      var p = (centre - vh / 2) / vh;
      p = Math.max(-1, Math.min(1, p));
      var dist = Math.abs(p);
      if (dist < bestDist) { bestDist = dist; best = scene; }
      if (!reduceMotion.matches) {
        scene.style.setProperty("--jx-p", p.toFixed(3));
        scene.style.setProperty("--jx-a", dist.toFixed(3));
      }
    });
    if (best) { activate(best.getAttribute("data-jx-scene")); }

    if (progress) {
      var box = root.getBoundingClientRect();
      progress.classList.toggle("is-hidden", box.bottom < vh * 0.5 || box.top > vh * 0.5);
    }
  }

  function onScroll() {
    if (!ticking) {
      ticking = true;
      window.requestAnimationFrame(measure);
    }
  }

  function resetParallax() {
    if (reduceMotion.matches) {
      scenes.forEach(function (scene) {
        scene.style.removeProperty("--jx-p");
        scene.style.removeProperty("--jx-a");
      });
    }
    measure();
  }

  window.addEventListener("scroll", onScroll, { passive: true });
  window.addEventListener("resize", onScroll);
  if (reduceMotion.addEventListener) { reduceMotion.addEventListener("change", resetParallax); }
  measure();
})();
