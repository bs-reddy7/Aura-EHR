/* Development-only CSP violation monitor (loaded in <head> of the CSP spike page only).
   Records every securitypolicyviolation event; the self-test deliberately attempts an
   inline script and an inline style attribute to prove the policy is enforced. */
(function () {
  "use strict";
  var state = { unexpected: [], expected: [], selfTestRunning: false };
  window.AURA_CSP = state;

  document.addEventListener("securitypolicyviolation", function (event) {
    var record = {
      directive: event.effectiveDirective || event.violatedDirective,
      blocked: event.blockedURI || "(inline)",
      source: (event.sourceFile || "") + (event.lineNumber ? ":" + event.lineNumber : ""),
      sample: event.sample || ""
    };
    (state.selfTestRunning ? state.expected : state.unexpected).push(record);
    render();
  });

  function render() {
    var status = document.getElementById("csp-status");
    var list = document.getElementById("csp-violations");
    if (!status || !list) { return; }
    var count = state.unexpected.length;
    status.textContent = count === 0 ? "0 unexpected violations" : count + " unexpected violation(s)";
    status.setAttribute("data-state", count === 0 ? "ok" : "fail");
    list.replaceChildren();
    state.unexpected.forEach(function (v) {
      var li = document.createElement("li");
      li.className = "aura-mono";
      li.textContent = v.directive + " — " + v.blocked + " " + v.source + (v.sample ? " [" + v.sample + "]" : "");
      list.appendChild(li);
    });
  }

  function selfTest() {
    var out = document.getElementById("csp-selftest-result");
    state.selfTestRunning = true;
    window.__auraInlineRan = false;
    var script = document.createElement("script");
    script.textContent = "window.__auraInlineRan = true;";
    document.body.appendChild(script);
    var probe = document.createElement("div");
    probe.setAttribute("style", "width: 123px");
    document.body.appendChild(probe);
    window.setTimeout(function () {
      state.selfTestRunning = false;
      var scriptBlocked = window.__auraInlineRan === false;
      var styleBlocked = probe.style.width !== "123px";
      probe.remove();
      script.remove();
      if (out) {
        out.textContent = "Inline script " + (scriptBlocked ? "BLOCKED" : "EXECUTED") +
          " · inline style attribute " + (styleBlocked ? "BLOCKED" : "APPLIED") +
          " · " + state.expected.length + " expected violation event(s) recorded";
        out.setAttribute("data-state", scriptBlocked && styleBlocked ? "ok" : "fail");
      }
    }, 150);
  }

  document.addEventListener("DOMContentLoaded", function () {
    render();
    var btn = document.getElementById("csp-selftest");
    if (btn) { btn.addEventListener("click", selfTest); }
  });
})();
