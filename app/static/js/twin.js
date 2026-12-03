/* AURA digital twin: stylised anatomical 3D human (three.js r169, vendored) that highlights
   the coded body site, its severity and out-of-range vital signs from the intake form.

   Visual layers (non-pickable): translucent skin with a neon outline, fibre-textured
   muscles, skeleton (ribs, spine, pelvis) and organs. Clinical logic lives in invisible
   "region volumes" (one per SNOMED CT body site and side) that are picked and lit up, so
   the look of the body can change without touching the coding.

   - Reads state from window.AURA_INTAKE / "aura:intake-change" (static/js/intake.js).
   - Clicking the body emits "aura:twin-pick" so the form selects that SNOMED CT site.
   CSP-safe ES module: no inline code, no network requests, no innerHTML. Respects
   prefers-reduced-motion. Orientation only: the model is not anatomically exact. */
import * as THREE from "../vendor/three-0.169.0/three.module.min.js";
import { addStage, buildAnatomy } from "./anatomy-model.js";

const stage = document.querySelector("[data-twin]");
const intake = window.AURA_INTAKE;

if (stage && intake) {
  start();
}

function start() {
  const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
  const data = intake.data;

  /* ---------------- renderer (fails gracefully without WebGL) ---------------- */
  let renderer;
  try {
    renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, powerPreference: "low-power" });
  } catch (err) {
    const msg = document.createElement("p");
    msg.className = "ix-stage-msg";
    msg.textContent = "3D view unavailable (WebGL is turned off or unsupported). The form works without it.";
    stage.appendChild(msg);
    document.querySelectorAll(".ix-toolbar button").forEach((b) => { b.disabled = true; });
    return;
  }
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.2;
  renderer.domElement.className = "ix-canvas";
  stage.appendChild(renderer.domElement);

  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(30, 1, 0.05, 50);

  const { halo } = addStage(THREE, scene);

  /* ---------------- shared anatomical model (static/js/anatomy-model.js) ---------------- */
  const model = buildAnatomy(THREE, { withProxies: true });
  const { body, visual, proxies, organParts } = model;
  scene.add(body);

  const LAYER_OPACITY = {
    skin: { skin: 0.42, outline: 0.35, muscle: 0.35, organ: 0.3, bone: 0.12, vessel: 0.1, nerve: 0.08 },
    muscle: { skin: 0.12, outline: 0.28, muscle: 0.9, organ: 0.55, bone: 0.2, vessel: 0.35, nerve: 0.25 },
    organ: { skin: 0.06, outline: 0.22, muscle: 0.12, organ: 0.95, bone: 0.45, vessel: 0.6, nerve: 0.45 },
  };
  let layer = "muscle";
  const S = (r) => new THREE.SphereGeometry(r, 24, 18);

  /* ---------------- highlight marker ---------------- */
  const marker = new THREE.Group();
  const markerRing = new THREE.Mesh(new THREE.TorusGeometry(0.09, 0.006, 12, 64), new THREE.MeshBasicMaterial({ color: 0xffffff, transparent: true, opacity: 0.9, depthTest: false }));
  const markerDot = new THREE.Mesh(S(0.012), new THREE.MeshBasicMaterial({ color: 0xffffff, depthTest: false }));
  markerRing.renderOrder = markerDot.renderOrder = 10;
  marker.add(markerRing, markerDot);
  marker.visible = false;
  scene.add(marker);

  const SEVERITY_COLOR = { mild: 0xfbbf24, moderate: 0xf97316, severe: 0xef4444 };
  const DEFAULT_COLOR = 0x38bdf8;   // site chosen, severity not yet
  const VITAL_COLOR = 0xe879f9;
  const FEVER_COLOR = 0xfb923c;
  const COLD_COLOR = 0x60a5fa;

  let highlighted = [];   // proxies or organs that carry the finding
  let pulseTargets = [];

  function resetAll() {
    const op = LAYER_OPACITY[layer];
    Object.keys(visual).forEach((kind) => visual[kind].forEach((m) => {
      m.material.opacity = op[kind];
      if (m.userData.baseColor !== undefined) { m.material.color.setHex(m.userData.baseColor); }
      if (m.material.emissive) { m.material.emissive.setHex(m.userData.baseEmissive); m.material.emissiveIntensity = m.userData.baseIntensity; }
      m.visible = op[kind] > 0.01;
    }));
    proxies.forEach((p) => { p.material.opacity = 0; });
  }

  function glow(mesh, color, intensity) {
    if (mesh.userData.kind === "proxy") {
      mesh.material.color.setHex(color);
      mesh.material.opacity = 0.32;
      return;
    }
    mesh.material.color.setHex(color);
    if (mesh.material.emissive) { mesh.material.emissive.setHex(color); mesh.material.emissiveIntensity = intensity || 0.9; }
    mesh.material.opacity = Math.max(mesh.material.opacity, 0.95);
    mesh.visible = true;
  }

  /* ---------------- camera rig ---------------- */
  const rig = { theta: 0, phi: 0.12, dist: 3.6, target: new THREE.Vector3(0, 0.92, 0) };
  const goal = { theta: 0, phi: 0.12, dist: 3.6, target: new THREE.Vector3(0, 0.92, 0) };
  let autoSpin = false;

  function placeCamera() {
    const c = Math.cos(rig.phi);
    camera.position.set(
      rig.target.x + rig.dist * Math.sin(rig.theta) * c,
      rig.target.y + rig.dist * Math.sin(rig.phi),
      rig.target.z + rig.dist * Math.cos(rig.theta) * c
    );
    camera.lookAt(rig.target);
  }

  function centreOf(meshes) {
    const box = new THREE.Box3();
    meshes.forEach((m) => box.expandByObject(m));
    return box.getCenter(new THREE.Vector3());
  }

  function focusOn(meshes) {
    if (!meshes.length) {
      goal.target.set(0, 0.92, 0);
      goal.dist = 3.6;
      return;
    }
    const centre = centreOf(meshes);
    // Lean towards the finding but keep the whole body (≈1.8 m) in frame.
    goal.target.set(centre.x * 0.3, 0.2 * centre.y + 0.8 * 0.92, 0);
    goal.dist = 3.3;
    const region = meshes[0].userData.region;
    if (region === "back" || region === "kidney") { goal.theta = Math.PI; }
    else if (Math.abs(centre.x) > 0.15 && meshes.length === 1) { goal.theta = centre.x > 0 ? 0.55 : -0.55; }
    else { goal.theta = 0; }
  }

  /* ---------------- apply intake state ---------------- */
  function describe(s) {
    if (!s || !s.region) { return "3D body model. No body site selected."; }
    const label = data.regions[s.region].label.toLowerCase();
    const side = s.side === "both" ? "both " : (s.side ? s.side + " " : "");
    let text = "3D body model. Highlighted: " + side + label;
    if (s.severity) { text += ", " + s.severity; }
    if (s.icd) { text += ", " + s.icd; }
    if (s.alerts && s.alerts.length) { text += ". Vital alerts: " + s.alerts.map((a) => a.text).join("; "); }
    return text + ".";
  }

  const matchesSide = (m, side) => !side || side === "both" || !m.userData.side || m.userData.side === side;
  let lastState = null;

  function apply(s) {
    lastState = s;
    resetAll();
    highlighted = [];
    pulseTargets = [];
    const color = s && s.severity ? SEVERITY_COLOR[s.severity] : DEFAULT_COLOR;

    if (s && s.region) {
      if (s.region === "skin") {
        visual.skin.forEach((m) => { glow(m, color, 0.8); m.material.opacity = 0.5; });
        highlighted = visual.skin.slice();
      } else if (data.regions[s.region].organ) {
        highlighted = organParts.filter((m) => m.userData.region === s.region && matchesSide(m, s.side));
        highlighted.forEach((m) => glow(m, color, 1.1));
      } else {
        highlighted = proxies.filter((p) => p.userData.region === s.region && matchesSide(p, s.side));
        highlighted.forEach((p) => glow(p, color));
        visual.muscle.filter((m) => m.userData.region === s.region && matchesSide(m, s.side)).forEach((m) => { glow(m, color, 0.9); pulseTargets.push(m); });
      }
      pulseTargets = pulseTargets.concat(highlighted);
    }

    (s && s.alerts ? s.alerts : []).forEach((a) => {
      if (a.organ === "skin") {
        const tint = a.dir === "high" ? FEVER_COLOR : COLD_COLOR;
        visual.skin.forEach((m) => { if (highlighted.indexOf(m) === -1) { m.material.emissive.setHex(tint); m.material.emissiveIntensity = 0.7; } });
        visual.outline.forEach((m) => { m.material.color.setHex(tint); });
        return;
      }
      organParts.filter((m) => m.userData.region === a.organ).forEach((m) => {
        if (highlighted.indexOf(m) === -1) { glow(m, VITAL_COLOR, 1.1); pulseTargets.push(m); }
      });
    });

    if (highlighted.length && s.region !== "skin") {
      marker.position.copy(centreOf(highlighted));
      markerRing.material.color.setHex(color);
      markerDot.material.color.setHex(color);
      marker.visible = true;
    } else {
      marker.visible = false;
    }
    focusOn(s && s.region && s.region !== "skin" ? highlighted : []);
    if (reduceMotion.matches) { Object.assign(rig, { theta: goal.theta, phi: goal.phi, dist: goal.dist }); rig.target.copy(goal.target); }
    stage.setAttribute("aria-label", describe(s));
    requestRender();
  }

  document.addEventListener("aura:intake-change", (e) => apply(e.detail));

  /* ---------------- interaction ---------------- */
  const raycaster = new THREE.Raycaster();
  const pointer = new THREE.Vector2();
  let drag = null;

  stage.addEventListener("pointerdown", (e) => {
    drag = { x: e.clientX, y: e.clientY, theta: goal.theta, phi: goal.phi, moved: false };
    stage.setPointerCapture(e.pointerId);
  });
  stage.addEventListener("pointermove", (e) => {
    if (!drag) { return; }
    const dx = e.clientX - drag.x;
    const dy = e.clientY - drag.y;
    if (Math.abs(dx) + Math.abs(dy) > 4) { drag.moved = true; }
    goal.theta = drag.theta - dx * 0.01;
    goal.phi = Math.max(-0.25, Math.min(0.7, drag.phi + dy * 0.006));
    if (reduceMotion.matches) { rig.theta = goal.theta; rig.phi = goal.phi; }
    requestRender();
  });
  stage.addEventListener("pointerup", (e) => {
    const wasClick = drag && !drag.moved;
    drag = null;
    if (!wasClick) { return; }
    const rect = renderer.domElement.getBoundingClientRect();
    pointer.x = ((e.clientX - rect.left) / rect.width) * 2 - 1;
    pointer.y = -((e.clientY - rect.top) / rect.height) * 2 + 1;
    raycaster.setFromCamera(pointer, camera);
    const hits = raycaster.intersectObjects(layer === "organ" ? organParts : proxies, false);
    if (hits.length) {
      const ud = hits[0].object.userData;
      document.dispatchEvent(new CustomEvent("aura:twin-pick", { detail: { region: ud.region, side: ud.side } }));
    }
  });
  stage.addEventListener("pointercancel", () => { drag = null; });

  stage.addEventListener("keydown", (e) => {
    const step = 0.3;
    if (e.key === "ArrowLeft") { goal.theta -= step; }
    else if (e.key === "ArrowRight") { goal.theta += step; }
    else if (e.key === "ArrowUp") { goal.phi = Math.min(0.7, goal.phi + 0.1); }
    else if (e.key === "ArrowDown") { goal.phi = Math.max(-0.25, goal.phi - 0.1); }
    else if (e.key === "+" || e.key === "=") { goal.dist = Math.max(1.4, goal.dist - 0.3); }
    else if (e.key === "-") { goal.dist = Math.min(5, goal.dist + 0.3); }
    else if (e.key === "Home") { setView("front"); }
    else { return; }
    e.preventDefault();
    if (reduceMotion.matches) { Object.assign(rig, { theta: goal.theta, phi: goal.phi, dist: goal.dist }); }
    requestRender();
  });

  const VIEWS = { front: 0, back: Math.PI, left: Math.PI / 2, right: -Math.PI / 2 };
  const viewButtons = Array.prototype.slice.call(document.querySelectorAll("[data-twin-view]"));
  function setView(name) {
    goal.theta = VIEWS[name];
    goal.phi = 0.12;
    viewButtons.forEach((b) => b.setAttribute("aria-pressed", b.getAttribute("data-twin-view") === name ? "true" : "false"));
    if (reduceMotion.matches) { rig.theta = goal.theta; rig.phi = goal.phi; }
    requestRender();
  }
  viewButtons.forEach((b) => b.addEventListener("click", () => setView(b.getAttribute("data-twin-view"))));
  document.querySelectorAll("[data-twin-zoom]").forEach((b) => b.addEventListener("click", () => {
    goal.dist = b.getAttribute("data-twin-zoom") === "in" ? Math.max(1.4, goal.dist - 0.4) : Math.min(5, goal.dist + 0.4);
    if (reduceMotion.matches) { rig.dist = goal.dist; }
    requestRender();
  }));
  const spinButton = document.querySelector("[data-twin-spin]");
  if (spinButton) {
    if (reduceMotion.matches) { spinButton.disabled = true; spinButton.title = "Disabled because reduced motion is on"; }
    spinButton.addEventListener("click", () => {
      autoSpin = !autoSpin;
      spinButton.setAttribute("aria-pressed", autoSpin ? "true" : "false");
      requestRender();
    });
  }
  const layerButtons = Array.prototype.slice.call(document.querySelectorAll("[data-twin-layer]"));
  function setLayer(name) {
    layer = name;
    layerButtons.forEach((b) => b.setAttribute("aria-pressed", b.getAttribute("data-twin-layer") === name ? "true" : "false"));
    apply(lastState);
  }
  layerButtons.forEach((b) => b.addEventListener("click", () => setLayer(b.getAttribute("data-twin-layer"))));

  /* ---------------- sizing + render loop ---------------- */
  function resize() {
    const w = stage.clientWidth;
    const h = stage.clientHeight;
    if (!w || !h) { return; }
    renderer.setSize(w, h, false);
    camera.aspect = w / h;
    camera.updateProjectionMatrix();
    requestRender();
  }
  new ResizeObserver(resize).observe(stage);

  let visible = true;
  new IntersectionObserver((entries) => {
    visible = entries[0].isIntersecting;
    if (visible) { requestRender(); }
  }).observe(stage);

  let frameRequested = false;
  function requestRender() {
    if (!frameRequested && visible) {
      frameRequested = true;
      requestAnimationFrame(frame);
    }
  }

  const clock = new THREE.Clock();
  function frame() {
    frameRequested = false;
    const t = clock.getElapsedTime();
    const ease = reduceMotion.matches ? 1 : 0.12;
    if (autoSpin && !drag) { goal.theta += 0.006; }
    rig.theta += (goal.theta - rig.theta) * ease;
    rig.phi += (goal.phi - rig.phi) * ease;
    rig.dist += (goal.dist - rig.dist) * ease;
    rig.target.lerp(goal.target, ease);
    placeCamera();

    let animating = autoSpin || Math.abs(goal.theta - rig.theta) > 1e-3 || Math.abs(goal.dist - rig.dist) > 1e-3 || rig.target.distanceTo(goal.target) > 1e-3 || Math.abs(goal.phi - rig.phi) > 1e-3;
    if (!reduceMotion.matches) {
      const pulse = 0.65 + 0.35 * Math.sin(t * 4);
      pulseTargets.forEach((m) => {
        if (m.userData.kind === "proxy") { m.material.opacity = 0.18 + 0.22 * pulse; }
        else if (m.material.emissive) { m.material.emissiveIntensity = 0.5 + 0.7 * pulse; }
      });
      const s = 1 + 0.25 * Math.sin(t * 3);
      markerRing.scale.set(s, s, s);
      markerRing.material.opacity = 0.9 - 0.5 * (s - 1) / 0.25;
      halo.material.opacity = 0.35 + 0.25 * pulse;
      // Breathing: chest and lungs rise and fall gently.
      const breath = 1 + 0.012 * Math.sin(t * 1.6);
      body.scale.set(breath, 1, breath);
      animating = true;
    }
    if (layer !== "organ") {
      const sx = Math.sin(rig.theta);
      const sz = Math.cos(rig.theta);
      const base = LAYER_OPACITY[layer].muscle;
      visual.muscle.forEach((m) => {
        if (!m.userData.facing || pulseTargets.indexOf(m) !== -1) { return; }
        const dot = m.userData.facing[0] * sx + m.userData.facing[1] * sz;
        m.material.opacity = dot < -0.3 ? base * 0.22 : base;
      });
    }
    marker.quaternion.copy(camera.quaternion);
    renderer.render(scene, camera);
    if (animating) { requestRender(); }
  }

  resize();
  apply(intake.current);
  frame();  // draw the first frame synchronously (no blank stage before the first animation frame)
}
