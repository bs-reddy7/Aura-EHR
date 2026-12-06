/* AURA theme bootstrap — loaded synchronously in <head> to prevent a flash of the
   wrong theme. External file (CSP script-src 'self'); stores only UI preferences. */
(function () {
  "use strict";
  var THEME_KEY = "aura-theme";
  var SIDEBAR_KEY = "aura-sidebar";
  var root = document.documentElement;
  root.classList.add("aura-js"); /* lets CSS offer JS-only enhancements and no-JS fallbacks */
  /* Public site: choose the cinematic layout before first paint (site.js removes the
     class again if its motion libraries are unavailable). */
  try {
    if (window.matchMedia("(min-width: 1024px) and (prefers-reduced-motion: no-preference)").matches) {
      root.classList.add("aura-cinema");
    }
  } catch (e) { /* matchMedia unavailable */ }

  function read(key) {
    try { return window.localStorage.getItem(key); } catch (e) { return null; }
  }

  function systemTheme() {
    return window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  }

  function preference() {
    var value = read(THEME_KEY);
    return value === "light" || value === "dark" || value === "system" ? value : "system";
  }

  function apply(pref) {
    var effective = pref === "system" ? systemTheme() : pref;
    root.setAttribute("data-bs-theme", effective);
    root.setAttribute("data-theme-preference", pref);
    return effective;
  }

  apply(preference());
  if (read(SIDEBAR_KEY) === "collapsed") {
    root.setAttribute("data-sidebar", "collapsed");
  }

  window.AURA_THEME = {
    key: THEME_KEY,
    preference: preference,
    apply: apply,
    set: function (pref) {
      try { window.localStorage.setItem(THEME_KEY, pref); } catch (e) { /* storage disabled */ }
      var effective = apply(pref);
      document.dispatchEvent(new CustomEvent("aura:themechange", { detail: { preference: pref, theme: effective } }));
    }
  };

  if (window.matchMedia) {
    window.matchMedia("(prefers-color-scheme: dark)").addEventListener("change", function () {
      if (preference() === "system") {
        var effective = apply("system");
        document.dispatchEvent(new CustomEvent("aura:themechange", { detail: { preference: "system", theme: effective } }));
      }
    });
  }
})();
