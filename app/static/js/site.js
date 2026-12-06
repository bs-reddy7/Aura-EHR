/* AURA public site behaviour: header state, motion pause, the browser-only integrity
   simulation, the About pages' reveals, interactions and team gallery, and — on the
   home page — the cinematic scroll story (GSAP ScrollTrigger + Lenis + optional WebGL heart).
   Vanilla JS, no innerHTML, no requests except same-origin static assets. Every feature
   degrades to a readable static page when this file, GSAP, Lenis or WebGL is missing. */
(function () {
  "use strict";

  var root = document.documentElement;
  var reduceQuery = window.matchMedia("(prefers-reduced-motion: reduce)");
  var MOTION_KEY = "aura-motion";
  var CINEMA_QUERY = "(min-width: 1024px) and (prefers-reduced-motion: no-preference)";
  var heart = null;          // WebGL controller (home page, cinematic mode)
  var motionPaused = false;

  function each(selector, fn, scope) {
    Array.prototype.forEach.call((scope || document).querySelectorAll(selector), fn);
  }
  function store(key, value) {
    try { if (value === null) { localStorage.removeItem(key); } else { localStorage.setItem(key, value); } } catch (e) { /* storage disabled */ }
  }
  function read(key) {
    try { return localStorage.getItem(key); } catch (e) { return null; }
  }
  function currentTheme() { return root.getAttribute("data-bs-theme") === "dark" ? "dark" : "light"; }

  /* ---------------- Header: transparent at the top, hairline once scrolled ---------------- */
  var header = document.querySelector("[data-aura-site-header]");
  if (header) {
    var ticking = false;
    var syncHeader = function () {
      var y = window.scrollY;
      header.classList.toggle("is-scrolled", y > 8);
      header.classList.toggle("is-top", y <= 8);
      ticking = false;
    };
    window.addEventListener("scroll", function () {
      if (!ticking) { ticking = true; window.requestAnimationFrame(syncHeader); }
    }, { passive: true });
    syncHeader();
  }

  /* ---------------- Decorative motion: pause control (WCAG 2.2.2) ---------------- */
  var toggle = document.querySelector("[data-aura-motion-toggle]");
  function setPaused(paused, persist) {
    motionPaused = paused;
    root.classList.toggle("aura-motion-paused", paused);
    if (toggle) {
      toggle.setAttribute("aria-pressed", paused ? "true" : "false");
      var label = toggle.querySelector("[data-aura-motion-label]");
      if (label) { label.textContent = paused ? "Play motion" : "Pause motion"; }
    }
    if (heart) { heart.setPaused(paused); }
    if (persist) { store(MOTION_KEY, paused ? "paused" : null); }
  }
  function syncToggleVisibility() {
    if (toggle) { toggle.hidden = reduceQuery.matches; }
  }
  if (toggle) {
    toggle.addEventListener("click", function () {
      setPaused(toggle.getAttribute("aria-pressed") !== "true", true);
    });
    syncToggleVisibility();
    reduceQuery.addEventListener("change", syncToggleVisibility);
  }
  setPaused(read(MOTION_KEY) === "paused", false);

  /* Stop heartbeat-line loops while they are off screen. */
  if ("IntersectionObserver" in window) {
    var pulseObserver = new IntersectionObserver(function (entries) {
      entries.forEach(function (entry) { entry.target.classList.toggle("is-offscreen", !entry.isIntersecting); });
    });
    each("[data-aura-pulse]", function (el) { pulseObserver.observe(el); });
  }

  /* ---------------- About AURA: team gallery (works without the motion libraries) ----------------
     ≥ 1024 px: an expanding portrait gallery — hovering (mouse) or focusing a panel expands it;
     clicking or Enter/Space reveals the member's contribution details. Below 1024 px: an
     accordion. Without JavaScript every detail is shown (the markup starts expanded). */
  var team = document.querySelector("[data-team]");
  if (team) { initTeam(team); }

  function initTeam(list) {
    var members = Array.prototype.slice.call(list.querySelectorAll("[data-team-member]"));
    var wide = window.matchMedia("(min-width: 1024px)");
    var hoverTimer = null;
    function parts(li) { return { trigger: li.querySelector(".t-trigger"), more: li.querySelector(".t-more") }; }
    function setOpen(li, open) {
      var p = parts(li);
      li.classList.toggle("is-open", open);
      p.trigger.setAttribute("aria-expanded", open ? "true" : "false");
      p.more.hidden = !open;
    }
    function setActive(li) {
      members.forEach(function (m) {
        if (m !== li && m.classList.contains("is-open")) { setOpen(m, false); }
        m.classList.toggle("is-active", m === li);
      });
    }
    members = members.filter(function (li) { var p = parts(li); return p.trigger && p.more; });
    members.forEach(function (li, i) {
      var p = parts(li);
      setOpen(li, false);
      p.trigger.addEventListener("click", function () {
        if (wide.matches && !li.classList.contains("is-active")) { setActive(li); setOpen(li, true); return; }
        setOpen(li, !li.classList.contains("is-open"));
      });
      /* the whole panel is a pointer target; the button stays the keyboard and AT control */
      li.addEventListener("click", function (e) { if (!p.trigger.contains(e.target)) { p.trigger.click(); } });
      li.addEventListener("pointerenter", function (e) {
        if (!wide.matches || e.pointerType !== "mouse") { return; }
        clearTimeout(hoverTimer);
        hoverTimer = setTimeout(function () { if (!li.classList.contains("is-active")) { setActive(li); } }, 90);
      });
      li.addEventListener("pointerleave", function () { clearTimeout(hoverTimer); });
      p.trigger.addEventListener("focus", function () {
        if (wide.matches && !li.classList.contains("is-active")) { setActive(li); }
      });
      p.trigger.addEventListener("keydown", function (e) {
        var n = members.length, next = null;
        if (e.key === "ArrowRight" || e.key === "ArrowDown") { next = members[(i + 1) % n]; }
        else if (e.key === "ArrowLeft" || e.key === "ArrowUp") { next = members[(i - 1 + n) % n]; }
        else if (e.key === "Home") { next = members[0]; }
        else if (e.key === "End") { next = members[n - 1]; }
        else if (e.key === "Escape" && li.classList.contains("is-open")) { e.preventDefault(); setOpen(li, false); }
        if (next) { e.preventDefault(); parts(next).trigger.focus(); }
      });
    });
    list.classList.add("is-ready");
  }

  /* ---------------- About pages: reveals and interactions (no motion library needed) ----------------
     Everything is visible by default. With motion allowed, blocks not yet seen are hidden
     until they first enter the viewport (or have been scrolled past) and then stay visible:
     nothing depends on precise scroll timing. */
  var revealables = document.querySelectorAll("[data-rise], [data-stagger], [data-draw]");
  if (revealables.length && "IntersectionObserver" in window && !reduceQuery.matches) {
    root.classList.add("aura-reveal");
    var revealObserver = new IntersectionObserver(function (entries) {
      entries.forEach(function (entry) {
        if (!entry.isIntersecting && entry.boundingClientRect.top > 0) { return; }
        var el = entry.target;
        revealObserver.unobserve(el);
        el.classList.add("is-in");
        setTimeout(function () { el.classList.add("is-settled"); }, 2600);
      });
    }, { rootMargin: "0px 0px -6% 0px" });
    Array.prototype.forEach.call(revealables, function (el) { revealObserver.observe(el); });
  }

  /* About EHR: paper documents ⇄ structured record (switch; plays once when first seen) */
  each("[data-e-docs]", function (docs) {
    var sw = docs.parentNode.querySelector("[data-e-switch]");
    var buttons = sw ? sw.querySelectorAll("[data-e-state]") : [];
    var touched = false;
    function setState(state) {
      docs.setAttribute("data-state", state);
      Array.prototype.forEach.call(buttons, function (b) {
        b.setAttribute("aria-pressed", b.getAttribute("data-e-state") === state ? "true" : "false");
      });
    }
    if (sw) {
      sw.hidden = false;
      Array.prototype.forEach.call(buttons, function (b) {
        b.addEventListener("click", function () { touched = true; setState(b.getAttribute("data-e-state")); });
      });
    }
    if (!reduceQuery.matches && "IntersectionObserver" in window) {
      setState("paper");
      var docsObserver = new IntersectionObserver(function (entries) {
        if (!entries[0].isIntersecting) { return; }
        docsObserver.disconnect();
        setTimeout(function () { if (!touched) { setState("digital"); } }, 1300);
      }, { threshold: 0.35 });
      docsObserver.observe(docs);
    }
  });

  /* Hovering a text item highlights its part of an illustration (pointer enhancement only). */
  function linkHighlight(listSel, itemAttr, targetSel) {
    var target = document.querySelector(targetSel);
    var list = document.querySelector(listSel);
    if (!target || !list) { return; }
    each("[" + itemAttr + "]", function (item) {
      item.addEventListener("pointerenter", function () {
        target.setAttribute("data-hl", item.getAttribute(itemAttr));
        item.classList.add("is-hl");
      });
      item.addEventListener("pointerleave", function () {
        target.removeAttribute("data-hl");
        item.classList.remove("is-hl");
      });
    }, list);
  }
  linkHighlight("[data-e-nodes]", "data-node", "[data-e-net]");
  linkHighlight("[data-e-pillars]", "data-ring", "[data-e-trust]");

  /* About AURA hero: the sculpture's layers follow the pointer at different depths
     (fine pointers, motion allowed, not paused; CSSOM custom properties only). */
  each("[data-lotus]", function (sculpture) {
    if (reduceQuery.matches || !window.matchMedia("(hover: hover) and (pointer: fine)").matches) { return; }
    var area = sculpture.closest("section") || document.body;
    var frame = null, nx = 0, ny = 0;
    function apply() {
      frame = null;
      sculpture.style.setProperty("--px", nx.toFixed(3));
      sculpture.style.setProperty("--py", ny.toFixed(3));
    }
    area.addEventListener("pointermove", function (e) {
      if (motionPaused) { return; }
      var r = area.getBoundingClientRect();
      nx = Math.max(-1, Math.min(1, ((e.clientX - r.left) / r.width) * 2 - 1));
      ny = Math.max(-1, Math.min(1, ((e.clientY - r.top) / r.height) * 2 - 1));
      if (!frame) { frame = window.requestAnimationFrame(apply); }
    });
    area.addEventListener("pointerleave", function () { nx = 0; ny = 0; if (!frame) { frame = window.requestAnimationFrame(apply); } });
  });

  /* Cards: soft light follows the pointer; module panels tilt slightly (CSSOM only). */
  if (window.matchMedia("(hover: hover) and (pointer: fine)").matches) {
    each(".p-card", function (card) {
      var tilt = card.classList.contains("a-feature") && !reduceQuery.matches;
      card.addEventListener("pointermove", function (e) {
        var r = card.getBoundingClientRect();
        var x = (e.clientX - r.left) / r.width, y = (e.clientY - r.top) / r.height;
        card.style.setProperty("--mx", (x * 100).toFixed(1) + "%");
        card.style.setProperty("--my", (y * 100).toFixed(1) + "%");
        if (tilt) {
          card.style.setProperty("--ry", ((x - 0.5) * 5).toFixed(2) + "deg");
          card.style.setProperty("--rx", ((0.5 - y) * 4).toFixed(2) + "deg");
        }
      });
      card.addEventListener("pointerleave", function () {
        card.style.removeProperty("--rx");
        card.style.removeProperty("--ry");
      });
    });
  }

  /* About AURA: architecture layers. Hover previews a layer; Enter/Space/click pins it. */
  each("[data-arch-scene]", function (scene) {
    var diagram = scene.querySelector("[data-arch-diagram]");
    var buttons = scene.querySelectorAll("[data-arch-key]");
    if (!diagram || !buttons.length) { return; }
    var pinned = null;
    function show(key) {
      if (key) { diagram.setAttribute("data-active", key); } else { diagram.removeAttribute("data-active"); }
    }
    Array.prototype.forEach.call(buttons, function (b) {
      var key = b.getAttribute("data-arch-key");
      b.addEventListener("click", function () {
        pinned = pinned === key ? null : key;
        Array.prototype.forEach.call(buttons, function (o) {
          o.setAttribute("aria-pressed", o.getAttribute("data-arch-key") === pinned ? "true" : "false");
        });
        show(pinned);
      });
      b.addEventListener("pointerenter", function (e) { if (e.pointerType === "mouse") { show(key); } });
      b.addEventListener("pointerleave", function (e) { if (e.pointerType === "mouse") { show(pinned); } });
    });
  });

  /* ---------------- Integrity simulation (educational, browser-only) ---------------- */
  var sim = document.querySelector("[data-aura-sim]");
  if (sim) { initSimulation(sim); }

  function initSimulation(el) {
    var controls = el.querySelector("[data-aura-sim-controls]");
    var tamperBtn = el.querySelector("[data-aura-sim-tamper]");
    var resetBtn = el.querySelector("[data-aura-sim-reset]");
    var value = el.querySelector("[data-aura-sim-value]");
    var stored = el.querySelector("[data-aura-sim-stored]");
    var computed = el.querySelector("[data-aura-sim-computed]");
    var title = el.querySelector("[data-aura-sim-title]");
    var text = el.querySelector("[data-aura-sim-text]");
    var stepAlter = el.querySelector('[data-aura-sim-step="alter"]');
    var stepVerify = el.querySelector('[data-aura-sim-step="verify"]');
    if (!controls || !tamperBtn || !resetBtn || !value || !stored || !computed) { return; }

    var okGroups = computed.getAttribute("data-ok").split(" ");
    var badGroups = computed.getAttribute("data-bad").split(" ");
    var timer = null;

    function render(node, groups, compareTo) {
      while (node.firstChild) { node.removeChild(node.firstChild); }
      groups.forEach(function (g, i) {
        var span = document.createElement("span");
        span.className = "s-hex-g" + (compareTo && compareTo[i] !== g ? " is-diff" : "");
        span.textContent = g;
        node.appendChild(span);
        if (i < groups.length - 1) { node.appendChild(document.createTextNode(" ")); }
      });
    }

    function scramble(done) {
      if (reduceQuery.matches) { done(); return; }
      var hex = "0123456789abcdef";
      var frames = 0;
      clearInterval(timer);
      timer = setInterval(function () {
        frames += 1;
        var noisy = badGroups.map(function (g, i) {
          if (frames > 4 + i * 1.5) { return g; }
          return g.replace(/./g, function () { return hex.charAt(Math.floor(Math.random() * 16)); });
        });
        render(computed, noisy, null);
        if (frames > 4 + badGroups.length * 1.5) { clearInterval(timer); done(); }
      }, 45);
    }

    function setStatus(state) {
      el.setAttribute("data-state", state);
      var tampered = state === "tampered";
      if (stepAlter) { stepAlter.classList.toggle("is-alert", tampered); }
      if (stepVerify) {
        stepVerify.classList.toggle("is-alert", tampered);
        stepVerify.classList.toggle("is-done", !tampered);
      }
      title.textContent = tampered ? "Signatures differ." : "Signatures match.";
      text.textContent = tampered
        ? "AURA would withhold this record and report it in AURA Sentinel."
        : "The record is verified and disclosed.";
    }

    function tamper() {
      tamperBtn.disabled = true;
      value.textContent = "181";
      el.setAttribute("data-state", "altering");
      if (stepAlter) { stepAlter.classList.add("is-alert"); }
      scramble(function () {
        render(computed, badGroups, okGroups);
        setStatus("tampered");
        resetBtn.disabled = false;
        resetBtn.focus();
      });
    }

    function reset() {
      clearInterval(timer);
      value.textContent = "131";
      render(computed, okGroups, null);
      setStatus("verified");
      resetBtn.disabled = true;
      tamperBtn.disabled = false;
      tamperBtn.focus();
    }

    render(stored, okGroups, null);
    render(computed, okGroups, null);
    controls.hidden = false;
    tamperBtn.addEventListener("click", tamper);
    resetBtn.addEventListener("click", reset);
  }

  /* ---------------- Scroll motion (GSAP + ScrollTrigger, Lenis) ---------------- */
  var gsap = window.gsap;
  var ScrollTrigger = window.ScrollTrigger;
  var story = document.querySelector("[data-aura-story]");
  if (!gsap || !ScrollTrigger) { root.classList.remove("aura-cinema"); return; }

  /* ScrollTrigger briefly writes an empty style attribute on <body> when none exists;
     give it a CSSOM-set one first so nothing is parsed as an inline style (CSP). */
  document.body.style.setProperty("--aura-st", "1");
  gsap.registerPlugin(ScrollTrigger);

  var lenis = null;
  var lenisRaf = null;
  var mm = gsap.matchMedia();

  mm.add("(prefers-reduced-motion: no-preference)", function () {
    /* Smooth wheel scrolling only for fine pointers; touch and keyboard stay native. */
    if (window.Lenis && window.matchMedia("(pointer: fine)").matches) {
      lenis = new window.Lenis({ lerp: 0.12, smoothWheel: true, wheelMultiplier: 1 });
      lenis.on("scroll", ScrollTrigger.update);
      lenisRaf = function (time) { lenis.raf(time * 1000); };
      gsap.ticker.add(lenisRaf);
      gsap.ticker.lagSmoothing(0);
    }

    /* Masked heading lines rise into place as they enter the viewport. */
    each("[data-x-reveal]", function (line) {
      gsap.fromTo(line, { yPercent: 110 }, {
        yPercent: 0, ease: "none",
        scrollTrigger: { trigger: line.parentNode, start: "top 94%", end: "top 62%", scrub: 0.6 }
      });
    });

    /* About pages: copy reveals and single-beat rules */
    each("[data-reveal]", function (node) {
      gsap.from(node, {
        y: 28, autoAlpha: 0, duration: 1.1, ease: "power3.out",
        scrollTrigger: { trigger: node, start: "top 88%", once: true }
      });
    });
    each("[data-aura-draw]", function (path) {
      gsap.fromTo(path, { strokeDashoffset: 1 }, {
        strokeDashoffset: 0, ease: "none",
        scrollTrigger: { trigger: path.closest("svg"), start: "top 92%", end: "top 45%", scrub: 0.8 }
      });
    });

    return function () {
      if (lenisRaf) { gsap.ticker.remove(lenisRaf); lenisRaf = null; }
      if (lenis) { lenis.destroy(); lenis = null; }
    };
  });

  /* About pages: subtle parallax on decorative layers only (transform; content never hidden). */
  mm.add("(min-width: 1024px) and (prefers-reduced-motion: no-preference)", function () {
    each("[data-parallax]", function (el) {
      var d = parseFloat(el.getAttribute("data-parallax")) || 0;
      gsap.fromTo(el, { y: -d }, {
        y: d, ease: "none",
        scrollTrigger: { trigger: el.closest("section") || el, start: "top bottom", end: "bottom top", scrub: true }
      });
    });
  });

  if (!story) { root.classList.remove("aura-cinema"); return; }

  mm.add(CINEMA_QUERY, function () {
    root.classList.add("aura-cinema");
    var teardown = buildCinema(story);
    return function () {
      teardown();
      root.classList.remove("aura-cinema");
    };
  });
  if (!window.matchMedia(CINEMA_QUERY).matches) { root.classList.remove("aura-cinema"); }

  /* =====================================================================
     Cinematic story
     ===================================================================== */
  function buildCinema(storyEl) {
    var wrap = storyEl.querySelector("[data-aura-heart-wrap]");
    var canvas = storyEl.querySelector("[data-aura-heart]");
    var glows = storyEl.querySelectorAll(".x-atmos .x-glow");
    var orbit = storyEl.querySelector(".x-orbit");
    var ecg = storyEl.querySelector(".x-ecg");
    var gaugeFill = storyEl.querySelector("[data-x-gauge-fill]");
    var gaugeLinks = storyEl.querySelectorAll("[data-x-gauge-link]");
    var panels = {};
    each("[data-x-panel]", function (p) { panels[p.getAttribute("data-x-panel")] = p; }, storyEl);
    var chapters = [];
    each("[data-x-chapter]", function (el) { chapters.push({ key: el.getAttribute("data-x-chapter"), el: el }); }, storyEl);

    var state = { x: 0, y: -0.06, scale: 0.86, rotX: 0, rotY: 0, rotZ: 0, silver: 0, shield: 0, glow: 1, flight: 0, recede: 0 };
    var storyStills = storyEl.querySelectorAll(".x-heart-story");
    var webgl = false;
    var disposed = false;

    function pushState() {
      if (heart && webgl) {
        heart.setState(state);
      } else if (wrap) {
        /* Still-image fallback follows the same path (without rotation). */
        /* the still is drawn at the hero pose (y −0.06, scale 0.86); move it relative to that */
        gsap.set(wrap, { xPercent: state.x * 100, yPercent: -(state.y + 0.06) * 100, scale: state.scale / 0.86, transformOrigin: "50% 56%" });
        /* without WebGL the butterflies appear as the pre-rendered "story" still */
        if (storyStills.length) { gsap.set(storyStills, { autoAlpha: Math.min(1, Math.max(0, (state.flight - 0.08) * 4)) }); }
      }
    }

    /* ---- optional WebGL heart ---- */
    function webglAvailable() {
      try {
        var probe = document.createElement("canvas");
        return !!(probe.getContext("webgl2") || probe.getContext("webgl"));
      } catch (e) { return false; }
    }
    function loadHeart() {
      import(canvas.getAttribute("data-module")).then(function (mod) {
        if (disposed) { return; }
        heart = mod.mountHeart(canvas, { model: canvas.getAttribute("data-model"), theme: currentTheme(), paused: motionPaused });
        if (!heart) { return; }
        return heart.ready.then(function () {
          if (disposed) { return; }
          webgl = true;
          gsap.set(wrap, { clearProps: "transform" });
          if (storyStills.length) { gsap.set(storyStills, { clearProps: "all" }); }
          wrap.classList.add("has-webgl");
          pushState();
          watchPerformance();
        });
      }).catch(function () { useStill(); });
    }
    /* Load the WebGL module when the page is idle so it never delays first interaction;
       the pre-rendered still is shown meanwhile. */
    if (canvas && webglAvailable()) {
      if (window.requestIdleCallback) { window.requestIdleCallback(loadHeart, { timeout: 1500 }); }
      else { setTimeout(loadHeart, 400); }
    } else if (wrap) {
      wrap.classList.add("is-still");
    }
    function useStill() {
      webgl = false;
      if (wrap) { wrap.classList.add("is-still"); }
      if (heart) { heart.dispose(); heart = null; }
      if (wrap) { wrap.classList.remove("has-webgl"); }
      if (canvas) { canvas.classList.remove("is-ready"); }
      pushState();
    }
    /* If rendering is consistently slow (e.g. no GPU), fall back to the still image. */
    function watchPerformance() {
      var frames = 0, slow = 0, last = performance.now();
      function tick(now) {
        if (disposed || !webgl) { return; }
        var dt = now - last; last = now;
        if (dt < 500 && document.visibilityState === "visible") { frames += 1; if (dt > 50) { slow += 1; } }
        if (frames >= 150) { if (slow > 90) { useStill(); return; } frames = 0; slow = 0; }
        requestAnimationFrame(tick);
      }
      requestAnimationFrame(tick);
    }

    /* ---- poses per chapter (viewport fractions from the centre; radians) ---- */
    var POSES = {
      heartbeat: { x: 0, y: -0.06, scale: 0.86, rotX: 0, rotY: 0, silver: 0, shield: 0 },
      record: { x: -0.3, y: 0.01, scale: 0.78, rotX: 0.06, rotY: 0.95, silver: 0, shield: 0 },
      clinical: { x: 0.08, y: 0.01, scale: 0.58, rotX: 0, rotY: 2.05, silver: 0, shield: 0 },
      sentinel: { x: -0.25, y: 0.02, scale: 0.8, rotX: -0.04, rotY: 3.15, silver: 1, shield: 1 },
      intelligence: { x: 0.03, y: -0.2, scale: 0.44, rotX: 0.05, rotY: 4.15, silver: 0.25, shield: 0 }
    };

    var tl = null, trigger = null, pointerBound = null, quick = null;

    function build() {
      var vh = window.innerHeight;
      var total = Math.max(0.01, (storyEl.offsetHeight - vh) / vh);
      var starts = {};
      chapters.forEach(function (c) { starts[c.key] = c.el.offsetTop / vh; });
      tl = gsap.timeline({ paused: true, defaults: { ease: "none" } });

      /* Heart path */
      chapters.forEach(function (c, i) {
        if (i === 0 || !POSES[c.key]) { return; }
        var s = starts[c.key];
        tl.to(state, Object.assign({ duration: 0.8, ease: "power1.inOut", onUpdate: pushState }, POSES[c.key]), Math.max(0, s - 0.8));
        tl.to(state, { rotY: POSES[c.key].rotY + 0.35, duration: 0.9, onUpdate: pushState }, s);
      });
      if (starts.sentinel !== undefined) {
        tl.fromTo(state, { shield: 0 }, { shield: 1, duration: 0.6, onUpdate: pushState }, starts.sentinel - 0.3);
      }

      /* Lighting follows the heart */
      chapters.forEach(function (c, i) {
        if (i === 0 || !POSES[c.key]) { return; }
        tl.to(glows, { x: (POSES[c.key].x * 100) + "vw", duration: 0.8, ease: "power1.inOut" }, Math.max(0, starts[c.key] - 0.8));
      });

      /* 01 → 02: masked headline exits, hero furniture fades */
      tl.to("[data-x-hero-line]", { yPercent: -112, duration: 0.45, stagger: 0.08 }, 0.12);
      tl.to("[data-x-hero-foot], .x-annot", { autoAlpha: 0, y: -24, duration: 0.3 }, 0.05);
      if (ecg) { tl.to(ecg, { autoAlpha: 0, duration: 0.4 }, 0.35); }

      /* 01 → 02: butterflies emerge from behind the heart one by one and fly on towards
         the record chapter while the heart recedes (the stage decides who is visible
         when; nothing is shown at the very top). Fully scrubbed and reversible. */
      var flightEnd = (starts.record !== undefined ? starts.record : 1) + 0.5;
      tl.fromTo(state, { flight: 0 }, { flight: 1, duration: flightEnd - 0.04, onUpdate: pushState }, 0.04);
      tl.fromTo(state, { recede: 0 }, { recede: 0.4, duration: 0.7, ease: "power1.inOut", onUpdate: pushState }, 0.3);
      if (starts.clinical !== undefined) {
        tl.to(state, { recede: 0, duration: 0.8, ease: "power1.inOut", onUpdate: pushState }, starts.clinical - 0.8);
      }

      /* 02 Record: information pathways and record types */
      if (starts.record !== undefined) {
        var r = starts.record;
        tl.fromTo("[data-x-path]", { strokeDashoffset: 1 }, { strokeDashoffset: 0, duration: 0.5, stagger: 0.04 }, r - 0.35);
        tl.fromTo("[data-x-label]", { autoAlpha: 0, x: -12 }, { autoAlpha: 1, x: 0, duration: 0.3, stagger: 0.04 }, r - 0.15);
        var rEnd = (starts.clinical !== undefined ? starts.clinical : r + 1.2) - 0.85;
        tl.to("[data-x-path]", { strokeDashoffset: -1, duration: 0.4, stagger: 0.02 }, rEnd);
        tl.to("[data-x-label]", { autoAlpha: 0, x: 12, duration: 0.25, stagger: 0.02 }, rEnd);
      }

      /* 03 Clinical: real screenshots orbit the heart, some behind, some in front */
      if (starts.clinical !== undefined) {
        var c0 = starts.clinical;
        var cEnd = (starts.sentinel !== undefined ? starts.sentinel : c0 + 1.5) - 0.7;
        var orbitPanels = [
          ["dashboard", { z: -500, rotationY: -6, y: 50 }, { rotationY: -6 }, -0.5],
          ["timeline", { z: -700, rotationY: -40, x: 120 }, { rotationY: -24 }, -0.4],
          ["image", { z: -600, rotationY: 40, x: -120 }, { rotationY: 20 }, -0.32],
          ["vitals", { z: 500, rotationY: 34, x: -160 }, { rotationY: 14 }, -0.36],
          ["patient", { z: 600, rotationY: -36, x: 160 }, { rotationY: -16 }, -0.26]
        ];
        orbitPanels.forEach(function (o) {
          var p = panels[o[0]]; if (!p) { return; }
          tl.fromTo(p, Object.assign({ autoAlpha: 0, x: 0, y: 0 }, o[1]), Object.assign({ autoAlpha: 1, x: 0, y: 0, z: 0, duration: 0.55, ease: "power2.out" }, o[2]), c0 + o[3]);
          tl.to(p, { y: -28, duration: 0.9 }, c0 + 0.1);
          tl.to(p, { autoAlpha: 0, z: o[1].z > 0 ? 700 : -900, duration: 0.4, ease: "power1.in" }, cEnd);
        });
        if (orbit) {
          tl.fromTo(orbit, { autoAlpha: 0, scale: 0.9 }, { autoAlpha: 1, scale: 1, duration: 0.6 }, c0 - 0.45);
          tl.to(orbit, { autoAlpha: 0, duration: 0.4 }, cEnd);
        }
      }

      /* 04 Sentinel: protected record — silver material, lattice shield, Sentinel view */
      if (starts.sentinel !== undefined && panels.sentinel) {
        var s0 = starts.sentinel;
        var sEnd = (starts.intelligence !== undefined ? starts.intelligence : total + 0.2) - 0.6;
        tl.fromTo(panels.sentinel, { autoAlpha: 0, z: -600, rotationY: 40 }, { autoAlpha: 0.92, z: -120, rotationY: 22, duration: 0.6, ease: "power2.out" }, s0 - 0.45);
        tl.to(panels.sentinel, { autoAlpha: 0, z: -800, duration: 0.4 }, sEnd);
      }

      /* 05 Intelligence: the information settles into one flat, organised view */
      if (starts.intelligence !== undefined && panels.intelligence) {
        var i0 = starts.intelligence;
        tl.fromTo(panels.intelligence, { autoAlpha: 0, z: -500, rotationY: -28, rotationX: 8 }, { autoAlpha: 1, z: 0, rotationY: 0, rotationX: 0, duration: 0.7, ease: "power2.out" }, i0 - 0.6);
      }

      /* Story end: the stage gives way to the closing composition (which has its own heart) */
      tl.to([wrap, storyEl.querySelector(".x-panels-back"), storyEl.querySelector(".x-panels-front")], { autoAlpha: 0, duration: 0.14 }, Math.max(0, total - 0.14));
      tl.set({}, {}, total);

      trigger = ScrollTrigger.create({
        trigger: storyEl, start: "top top", end: "bottom bottom", scrub: 0.9, animation: tl,
        onUpdate: function (self) { updateGauge(self.progress, total, starts); }
      });
      updateGauge(0, total, starts);
      pushState();
    }

    function updateGauge(progress, total, starts) {
      if (gaugeFill) { gaugeFill.style.transform = "scaleY(" + progress.toFixed(4) + ")"; }  /* CSSOM: CSP-safe */
      var t = progress * total + 0.45;
      var active = chapters.length ? chapters[0].key : null;
      chapters.forEach(function (c) { if (t >= starts[c.key]) { active = c.key; } });
      Array.prototype.forEach.call(gaugeLinks, function (a) {
        if (a.getAttribute("data-x-gauge-link") === active) { a.setAttribute("aria-current", "true"); }
        else { a.removeAttribute("aria-current"); }
      });
    }

    /* Gentle pointer response: heart tilt and opposite parallax for panel layers */
    var front = storyEl.querySelector(".x-panels-front");
    var back = storyEl.querySelector(".x-panels-back");
    quick = {
      fx: front && gsap.quickTo(front, "x", { duration: 0.9, ease: "power3" }),
      fy: front && gsap.quickTo(front, "y", { duration: 0.9, ease: "power3" }),
      bx: back && gsap.quickTo(back, "x", { duration: 1.1, ease: "power3" }),
      by: back && gsap.quickTo(back, "y", { duration: 1.1, ease: "power3" })
    };
    pointerBound = function (e) {
      var nx = (e.clientX / window.innerWidth) * 2 - 1;
      var ny = (e.clientY / window.innerHeight) * 2 - 1;
      if (heart && webgl) { heart.setPointer(nx, ny); }
      if (quick.fx) { quick.fx(nx * -14); quick.fy(ny * -10); }
      if (quick.bx) { quick.bx(nx * 8); quick.by(ny * 6); }
    };
    window.addEventListener("pointermove", pointerBound, { passive: true });

    function onTheme() { if (heart) { heart.setTheme(currentTheme()); } }
    document.addEventListener("aura:themechange", onTheme);

    /* Rebuild when the viewport size changes (chapter offsets are in viewport heights). */
    var lastW = window.innerWidth, lastH = window.innerHeight, resizeTimer = null;
    function onResize() {
      clearTimeout(resizeTimer);
      resizeTimer = setTimeout(function () {
        if (Math.abs(window.innerWidth - lastW) < 2 && Math.abs(window.innerHeight - lastH) < 80) { return; }
        lastW = window.innerWidth; lastH = window.innerHeight;
        var p = trigger ? trigger.progress : 0;
        if (trigger) { trigger.kill(); }
        if (tl) { tl.kill(); }
        build();
        ScrollTrigger.refresh();
        if (trigger) { tl.progress(p); }
      }, 200);
    }
    window.addEventListener("resize", onResize);

    build();

    return function () {
      disposed = true;
      window.removeEventListener("pointermove", pointerBound);
      window.removeEventListener("resize", onResize);
      document.removeEventListener("aura:themechange", onTheme);
      if (trigger) { trigger.kill(); }
      if (tl) { tl.kill(); }
      if (heart) { heart.dispose(); heart = null; }
      if (wrap) { wrap.classList.remove("has-webgl", "is-still"); gsap.set(wrap, { clearProps: "transform" }); }
      gsap.set(storyEl.querySelectorAll("[data-x-panel], [data-x-label], [data-x-path], [data-x-hero-line], [data-x-hero-foot], .x-annot, .x-orbit, .x-ecg, .x-glow, .x-panels, .x-heart, .x-heart-story"), { clearProps: "all" });
    };
  }
})();
