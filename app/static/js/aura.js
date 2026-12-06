/* AURA shell behaviour: theme switch, collapsible sidebar, password helpers, toasts.
   Vanilla JS, no inline handlers, no innerHTML with untrusted data. */
(function () {
  "use strict";

  var root = document.documentElement;
  var desktop = window.matchMedia("(min-width: 992px)");

  /* ---------------- Theme switch (radiogroup) ---------------- */
  function syncThemeSwitches() {
    var pref = window.AURA_THEME ? window.AURA_THEME.preference() : "system";
    document.querySelectorAll("[data-aura-theme-switch] [data-theme-value]").forEach(function (btn) {
      var on = btn.getAttribute("data-theme-value") === pref;
      btn.setAttribute("aria-checked", on ? "true" : "false");
      btn.tabIndex = on ? 0 : -1;
    });
  }

  document.querySelectorAll("[data-aura-theme-switch]").forEach(function (group) {
    var buttons = Array.prototype.slice.call(group.querySelectorAll("[data-theme-value]"));
    buttons.forEach(function (btn, index) {
      btn.addEventListener("click", function () {
        window.AURA_THEME.set(btn.getAttribute("data-theme-value"));
        syncThemeSwitches();
      });
      btn.addEventListener("keydown", function (event) {
        var delta = event.key === "ArrowRight" || event.key === "ArrowDown" ? 1
          : event.key === "ArrowLeft" || event.key === "ArrowUp" ? -1 : 0;
        if (!delta) { return; }
        event.preventDefault();
        var next = buttons[(index + delta + buttons.length) % buttons.length];
        window.AURA_THEME.set(next.getAttribute("data-theme-value"));
        syncThemeSwitches();
        next.focus();
      });
    });
  });
  syncThemeSwitches();
  document.addEventListener("aura:themechange", syncThemeSwitches);

  /* ---------------- Sidebar ---------------- */
  var sidebar = document.getElementById("aura-sidebar");
  var backdrop = document.getElementById("aura-backdrop");
  var toggles = document.querySelectorAll("[data-aura-sidebar-toggle]");
  var lastToggle = null;

  function setToggleState(expanded) {
    toggles.forEach(function (t) { t.setAttribute("aria-expanded", expanded ? "true" : "false"); });
  }

  function isDrawerOpen() { return sidebar && sidebar.classList.contains("is-open"); }

  function openDrawer() {
    sidebar.classList.add("is-open");
    if (backdrop) { backdrop.hidden = false; }
    sidebar.removeAttribute("inert");
    setToggleState(true);
    var first = sidebar.querySelector("a, button");
    if (first) { first.focus(); }
  }

  function closeDrawer(restoreFocus) {
    sidebar.classList.remove("is-open");
    if (backdrop) { backdrop.hidden = true; }
    if (!desktop.matches) { sidebar.setAttribute("inert", ""); }
    setToggleState(false);
    if (restoreFocus && lastToggle) { lastToggle.focus(); }
  }

  function syncSidebarMode() {
    if (!sidebar) { return; }
    if (desktop.matches) {
      sidebar.classList.remove("is-open");
      sidebar.removeAttribute("inert");
      if (backdrop) { backdrop.hidden = true; }
      setToggleState(root.getAttribute("data-sidebar") !== "collapsed");
    } else {
      closeDrawer(false);
    }
  }

  if (sidebar) {
    toggles.forEach(function (toggle) {
      toggle.addEventListener("click", function () {
        lastToggle = toggle;
        if (desktop.matches) {
          var collapsed = root.getAttribute("data-sidebar") === "collapsed";
          if (collapsed) { root.removeAttribute("data-sidebar"); } else { root.setAttribute("data-sidebar", "collapsed"); }
          try { window.localStorage.setItem("aura-sidebar", collapsed ? "expanded" : "collapsed"); } catch (e) { /* ignore */ }
          setToggleState(collapsed);
        } else if (isDrawerOpen()) {
          closeDrawer(true);
        } else {
          openDrawer();
        }
      });
    });
    document.querySelectorAll("[data-aura-sidebar-close]").forEach(function (btn) {
      btn.addEventListener("click", function () { closeDrawer(true); });
    });
    if (backdrop) { backdrop.addEventListener("click", function () { closeDrawer(true); }); }
    document.addEventListener("keydown", function (event) {
      if (event.key === "Escape" && isDrawerOpen()) { closeDrawer(true); }
    });
    desktop.addEventListener("change", syncSidebarMode);
    syncSidebarMode();
  }

  /* ---------------- Password helpers ---------------- */
  document.querySelectorAll("[data-aura-password-toggle]").forEach(function (btn) {
    var input = document.getElementById(btn.getAttribute("aria-controls"));
    if (!input) { return; }
    btn.addEventListener("click", function () {
      var show = input.type === "password";
      input.type = show ? "text" : "password";
      btn.setAttribute("aria-pressed", show ? "true" : "false");
      btn.setAttribute("aria-label", show ? "Hide password" : "Show password");
      var use = btn.querySelector("use");
      if (use) {
        var href = use.getAttribute("href");
        use.setAttribute("href", href.replace(/#i-eye(-off)?$/, show ? "#i-eye-off" : "#i-eye"));
      }
    });
  });

  document.querySelectorAll("[data-aura-length-meter]").forEach(function (meter) {
    var input = document.getElementById(meter.getAttribute("data-for"));
    var min = parseInt(meter.getAttribute("data-min"), 10) || 15;
    var fill = meter.querySelector(".aura-meter-fill");
    var text = meter.querySelector("[data-aura-meter-text]");
    if (!input || !fill || !text) { return; }
    function update() {
      var length = Array.from(input.value).length;
      fill.style.width = Math.min(100, Math.round((length / min) * 100)) + "%"; /* CSSOM: CSP-safe */
      fill.classList.toggle("is-ok", length >= min);
      text.textContent = length >= min
        ? length + " characters — meets the " + min + "-character minimum"
        : length + " / " + min + " characters minimum";
    }
    input.addEventListener("input", update);
    update();
  });

  /* ---------------- Image upload preview (local only; nothing is sent until submit) ---------------- */
  document.querySelectorAll("input[type=file][data-aura-image-preview]").forEach(function (input) {
    var img = document.getElementById(input.getAttribute("data-aura-image-preview"));
    if (!img || !window.FileReader) { return; }
    input.addEventListener("change", function () {
      var file = input.files && input.files[0];
      img.classList.remove("is-visible");
      img.removeAttribute("src");
      if (!file || !/^image\/(jpeg|png)$/.test(file.type) || file.size > 5 * 1024 * 1024) { return; }
      var reader = new FileReader();
      reader.onload = function () {
        if (typeof reader.result === "string" && reader.result.indexOf("data:image/") === 0) {
          img.src = reader.result;            /* data: URL — allowed by img-src 'self' data: */
          img.classList.add("is-visible");
        }
      };
      reader.readAsDataURL(file);
    });
  });

  /* ---------------- Toasts ---------------- */
  window.AURA_TOAST = function (title, message) {
    var region = document.getElementById("aura-toast-region");
    var template = document.getElementById("aura-toast-template");
    if (!region || !template || !window.tabler) { return; }
    var node = template.content.firstElementChild.cloneNode(true);
    node.querySelector("[data-toast-title]").textContent = title;
    node.querySelector("[data-toast-body]").textContent = message;
    region.appendChild(node);
    var toast = new window.tabler.Toast(node, { delay: 4000 });
    node.addEventListener("hidden.bs.toast", function () { node.remove(); });
    toast.show();
  };

  document.querySelectorAll("[data-aura-toast-demo]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      window.AURA_TOAST(btn.getAttribute("data-toast-title") || "Notice", btn.getAttribute("data-toast-body") || "");
    });
  });
})();
