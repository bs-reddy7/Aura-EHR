/* Patient intake helpers (work without WebGL). Server-side validation stays authoritative.
   - ICD-10-GM code -> suggested SNOMED CT body site (same rules as app/clinical/terminology.py)
   - laterality required only for paired body sites
   - "No known allergies" and the allergy list are mutually exclusive
   - live vital-sign alerts (LOINC thresholds from the server)
   - findings panel + state for the 3D twin (events: aura:intake-change / aura:twin-pick)
   Vanilla JS, CSP-safe: textContent only, no inline handlers, no network requests. */
(function () {
  "use strict";

  var form = document.querySelector("[data-ix-form]");
  var dataNode = document.getElementById("twin-data");
  if (!form || !dataNode) { return; }
  var data = JSON.parse(dataNode.textContent);

  var icdInput = form.querySelector("[data-ix-icd]");
  var siteSelect = form.querySelector("[data-ix-site]");
  var severitySelect = form.querySelector("[data-ix-severity]");
  var sideGroup = form.querySelector("[data-ix-side]");
  var sideInputs = sideGroup ? Array.prototype.slice.call(sideGroup.querySelectorAll("input[type=radio]")) : [];
  var suggestNode = form.querySelector("[data-ix-suggest]");
  var nka = document.getElementById("no_known_allergies");
  var allergies = form.querySelector("[data-ix-allergies]");
  var vitalInputs = Array.prototype.slice.call(form.querySelectorAll("[data-ix-vital]"));
  var vitalAlertsNode = form.querySelector("[data-ix-vital-alerts]");

  var regionsByCode = {};
  Object.keys(data.regions).forEach(function (id) { regionsByCode[data.regions[id].code] = data.regions[id]; });
  var vitalsByField = {};
  data.vitals.forEach(function (v) { vitalsByField[v.field] = v; });

  var siteWasAutoFilled = false;

  function normaliseIcd(code) { return (code || "").trim().toUpperCase().replace(/\s+/g, ""); }

  function suggestRegion(code) {
    code = normaliseIcd(code);
    if (data.icd[code]) { return data.icd[code].region; }
    var category = code.slice(0, 3);
    for (var i = 0; i < data.icdRanges.length; i++) {
      var r = data.icdRanges[i];
      if (category.length === 3 && category >= r[0] && category <= r[1]) { return r[2]; }
    }
    return null;
  }

  function currentRegion() { return regionsByCode[siteSelect.value] || null; }

  function currentSide() {
    for (var i = 0; i < sideInputs.length; i++) { if (sideInputs[i].checked) { return sideInputs[i].value; } }
    return null;
  }

  function vitalAlerts() {
    var alerts = [];
    vitalInputs.forEach(function (input) {
      var v = vitalsByField[input.getAttribute("data-ix-vital")];
      var raw = input.value.trim();
      if (!v || !v.organ || raw === "" || !/^[0-9]+(\.[0-9]+)?$/.test(raw)) { return; }
      var value = parseFloat(raw);
      if (value < v.minimum || value > v.maximum) { return; }  // the server reports it as invalid
      if (v.alert_low !== null && value < v.alert_low) { alerts.push({ field: v.field, organ: v.organ, dir: "low", text: v.label + " low (" + value + " " + v.unit_label + ")" }); }
      else if (v.alert_high !== null && value > v.alert_high) { alerts.push({ field: v.field, organ: v.organ, dir: "high", text: v.label + " high (" + value + " " + v.unit_label + ")" }); }
    });
    return alerts;
  }

  function state() {
    var region = currentRegion();
    var code = normaliseIcd(icdInput.value);
    return {
      region: region ? region.region : null,
      side: region && region.lateral ? currentSide() : null,
      severity: severitySelect.value || null,
      icd: code || null,
      diagnosis: data.icd[code] ? data.icd[code].display : null,
      alerts: vitalAlerts()
    };
  }

  /* ---------------- UI updates ---------------- */
  function setText(selector, text) {
    var node = document.querySelector(selector);
    if (node) { node.textContent = text; }
  }

  function updateSideGroup() {
    var region = currentRegion();
    var paired = !!(region && region.lateral);
    sideInputs.forEach(function (input) {
      input.disabled = !paired;
      if (!paired) { input.checked = false; }
    });
    if (sideGroup) {
      sideGroup.classList.toggle("is-disabled", !paired);
      sideGroup.setAttribute("aria-disabled", paired ? "false" : "true");
    }
  }

  function updateSuggestion() {
    var code = normaliseIcd(icdInput.value);
    var region = suggestRegion(code);
    var chosen = currentRegion();
    if (!code) { suggestNode.textContent = ""; return; }
    var dx = data.icd[code] ? code + " — " + data.icd[code].display : code;
    if (!region) { suggestNode.textContent = dx + ". No body site suggestion for this code."; return; }
    var label = data.regions[region].label.toLowerCase();
    if (chosen && chosen.region !== region) {
      suggestNode.textContent = dx + " usually concerns the " + label + ", but you chose " + chosen.label.toLowerCase() + ". Please double-check.";
      suggestNode.classList.add("is-warning");
    } else {
      suggestNode.textContent = dx + " → body site " + label + (siteWasAutoFilled ? " (suggested from the code)" : "") + ".";
      suggestNode.classList.remove("is-warning");
    }
  }

  function applyIcdSuggestion() {
    var region = suggestRegion(icdInput.value);
    if (region && (!siteSelect.value || siteWasAutoFilled)) {
      siteSelect.value = data.regions[region].code;
      siteWasAutoFilled = true;
      updateSideGroup();
    }
  }

  function updateAllergies() {
    if (!nka || !allergies) { return; }
    allergies.disabled = nka.checked;
  }

  function updateFindings(s) {
    var region = s.region ? data.regions[s.region] : null;
    var site = region ? (s.side === "both" ? "Both " + region.label.toLowerCase() + "s" : (s.side ? (s.side === "left" ? "Left " : "Right ") + region.label.toLowerCase() : region.label)) : "—";
    if (region && region.lateral && !s.side) { site += " (side?)"; }
    setText("[data-twin-site]", site);
    setText("[data-twin-dx]", s.icd ? (s.icd + (s.diagnosis ? " — " + s.diagnosis : "")) : "—");
    setText("[data-twin-sev]", s.severity ? s.severity.charAt(0).toUpperCase() + s.severity.slice(1) : "—");
    var alertText = s.alerts.length ? s.alerts.map(function (a) { return a.text; }).join("; ") : "None";
    setText("[data-twin-vitals]", alertText);
    if (vitalAlertsNode) { vitalAlertsNode.textContent = s.alerts.length ? "Out of range: " + alertText + "." : ""; }
  }

  function emit() {
    var s = state();
    updateFindings(s);
    window.AURA_INTAKE.current = s;
    document.dispatchEvent(new CustomEvent("aura:intake-change", { detail: s }));
  }

  window.AURA_INTAKE = { data: data, current: null, suggestRegion: suggestRegion };

  /* ---------------- events ---------------- */
  icdInput.addEventListener("input", function () { applyIcdSuggestion(); updateSuggestion(); emit(); });
  icdInput.addEventListener("change", function () { applyIcdSuggestion(); updateSuggestion(); emit(); });
  siteSelect.addEventListener("change", function () { siteWasAutoFilled = false; updateSideGroup(); updateSuggestion(); emit(); });
  severitySelect.addEventListener("change", emit);
  sideInputs.forEach(function (input) { input.addEventListener("change", emit); });
  vitalInputs.forEach(function (input) { input.addEventListener("input", emit); });
  if (nka) { nka.addEventListener("change", updateAllergies); }

  // A click on the twin selects the body site (and side) in the form.
  document.addEventListener("aura:twin-pick", function (event) {
    var region = data.regions[event.detail.region];
    if (!region) { return; }
    siteSelect.value = region.code;
    siteWasAutoFilled = false;
    updateSideGroup();
    if (region.lateral && event.detail.side) {
      sideInputs.forEach(function (input) { input.checked = input.value === event.detail.side; });
    }
    updateSuggestion();
    emit();
  });

  /* ---------------- fictional examples (demo aid; values are synthetic) ---------------- */
  var EXAMPLES = {
    fracture: {
      family_name: "Mustermann", given_name: "Erika", gender: "female", birth_date: "1968-04-12",
      postal_code: "10115", city: "Berlin", country: "DE", language: "de",
      icd_code: "S82.1", laterality: "left", severity: "severe", verification_status: "confirmed",
      no_known_allergies: true, heart_rate: "104", systolic_bp: "142", diastolic_bp: "88",
      body_temperature: "37.4", oxygen_saturation: "97", note: "Fictional example: fall from a bicycle."
    },
    cardiac: {
      family_name: "Mustermann", given_name: "Max", gender: "male", birth_date: "1957-09-30",
      postal_code: "80331", city: "München", country: "DE", language: "de",
      icd_code: "I21.9", severity: "severe", verification_status: "provisional",
      allergies: "Penicillin (rash)", heart_rate: "128", systolic_bp: "85", diastolic_bp: "55",
      oxygen_saturation: "90", respiratory_rate: "24", body_temperature: "36.8",
      note: "Fictional example: chest pain for 40 minutes."
    },
    pneumonia: {
      family_name: "Musterfrau", given_name: "Lena", gender: "female", birth_date: "1990-01-22",
      postal_code: "50667", city: "Köln", country: "DE", language: "en",
      icd_code: "J18.9", laterality: "right", severity: "moderate", verification_status: "confirmed",
      no_known_allergies: true, heart_rate: "112", respiratory_rate: "28", oxygen_saturation: "89",
      body_temperature: "38.9", note: "Fictional example: fever and productive cough for 3 days."
    }
  };

  function fillExample(name) {
    var ex = EXAMPLES[name];
    if (!ex) { return; }
    form.reset();
    Object.keys(ex).forEach(function (key) {
      if (key === "laterality" || key === "gender" || key === "verification_status") { return; }
      var el = form.elements.namedItem(key);
      if (!el) { return; }
      if (el.type === "checkbox") { el.checked = !!ex[key]; } else { el.value = ex[key]; }
    });
    ["gender", "verification_status"].forEach(function (key) {
      Array.prototype.forEach.call(form.querySelectorAll('input[name="' + key + '"]'), function (r) { r.checked = r.value === ex[key]; });
    });
    var synthetic = document.getElementById("synthetic_only");
    if (synthetic) { synthetic.checked = true; }
    siteSelect.value = "";
    siteWasAutoFilled = false;
    applyIcdSuggestion();
    updateSideGroup();
    sideInputs.forEach(function (input) { input.checked = input.value === ex.laterality; });
    updateAllergies();
    updateSuggestion();
    emit();
  }

  Array.prototype.forEach.call(document.querySelectorAll("[data-ix-example]"), function (button) {
    button.addEventListener("click", function () { fillExample(button.getAttribute("data-ix-example")); });
  });

  /* ---------------- initial state (also after a server round trip) ---------------- */
  updateSideGroup();
  updateAllergies();
  updateSuggestion();
  emit();

  // ?example=fracture|cardiac|pneumonia pre-fills a fictional patient (allowlisted keys only).
  var params = new URLSearchParams(window.location.search);
  var requested = params.get("example");
  if (requested && Object.prototype.hasOwnProperty.call(EXAMPLES, requested)) { fillExample(requested); }

  // ?site=<SNOMED code>&side=left|right (from the anatomy explorer); allowlisted values only.
  var site = params.get("site");
  if (!requested && site && Object.prototype.hasOwnProperty.call(regionsByCode, site) && !siteSelect.value) {
    siteSelect.value = site;
    updateSideGroup();
    var side = params.get("side");
    if (side === "left" || side === "right" || side === "both") {
      sideInputs.forEach(function (input) { input.checked = input.value === side; });
    }
    updateSuggestion();
    emit();
  }

  var summary = document.querySelector("[data-ix-error-summary]");
  if (summary) { summary.focus(); }
})();
