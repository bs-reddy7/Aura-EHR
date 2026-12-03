/* AURA public-site motion: scroll reveals, ECG scroll progress, parallax for the floating
   medical graphics and a 3D tilt on feature cards. Decorative only.
   Vanilla JS, CSP-safe: sets classes and CSS custom properties, no network, no innerHTML.
   Does nothing when the visitor prefers reduced motion. */
(function () {
  "use strict";

  var root = document.documentElement;
  var reduce = window.matchMedia("(prefers-reduced-motion: reduce)");
  if (reduce.matches || document.body.classList.contains("jx-page")) { return; }
  root.classList.add("mo-js");

  /* ---------------- scroll reveals ---------------- */
  var targets = document.querySelectorAll(
    "main .aura-hero .container-xl > *, main .aura-section h2, main .aura-section .row > [class*='col'], " +
    "main .aura-section-tight .card, main .aura-prose > *, main .aura-toc, main .aura-auth-card"
  );
  var groupIndex = new Map();
  Array.prototype.forEach.call(targets, function (el) {
    var parent = el.parentElement;
    var i = groupIndex.get(parent) || 0;
    groupIndex.set(parent, i + 1);
    el.classList.add("mo-reveal");
    el.style.setProperty("--mo-d", Math.min(i, 6) * 0.08 + "s");
  });

  if ("IntersectionObserver" in window) {
    var io = new IntersectionObserver(function (entries) {
      entries.forEach(function (entry) {
        if (entry.isIntersecting) {
          entry.target.classList.add("is-in");
          io.unobserve(entry.target);
        }
      });
    }, { rootMargin: "0px 0px -8% 0px", threshold: 0.12 });
    Array.prototype.forEach.call(targets, function (el) { io.observe(el); });
  } else {
    Array.prototype.forEach.call(targets, function (el) { el.classList.add("is-in"); });
  }

  /* ---------------- ECG progress + parallax ---------------- */
  var trace = document.querySelector(".mo-progress-trace");
  var ticking = false;
  function onScroll() {
    if (ticking) { return; }
    ticking = true;
    window.requestAnimationFrame(function () {
      ticking = false;
      var max = Math.max(1, document.documentElement.scrollHeight - window.innerHeight);
      var p = Math.min(1, Math.max(0, window.scrollY / max));
      if (trace) { trace.style.strokeDashoffset = (1 - p).toFixed(4); }
      root.style.setProperty("--mo-y", Math.round(window.scrollY));
    });
  }
  window.addEventListener("scroll", onScroll, { passive: true });
  window.addEventListener("resize", onScroll);
  onScroll();

  /* ---------------- 3D tilt on feature cards (pointer devices only) ---------------- */
  if (window.matchMedia("(hover: hover)").matches) {
    Array.prototype.forEach.call(document.querySelectorAll(".aura-feature"), function (card) {
      card.addEventListener("pointermove", function (e) {
        var r = card.getBoundingClientRect();
        var x = (e.clientX - r.left) / r.width - 0.5;
        var y = (e.clientY - r.top) / r.height - 0.5;
        card.style.setProperty("--ry", (x * 8).toFixed(2) + "deg");
        card.style.setProperty("--rx", (-y * 8).toFixed(2) + "deg");
      });
      card.addEventListener("pointerleave", function () {
        card.style.setProperty("--ry", "0deg");
        card.style.setProperty("--rx", "0deg");
      });
    });
  }
})();
