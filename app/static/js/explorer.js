/* AURA anatomy explorer: body systems on the shared 3D model (static/js/anatomy-model.js).
   - System buttons show/hide skeletal, muscular, cardiovascular, respiratory, nervous,
     digestive and urinary structures (others stay as a faint ghost).
   - Hover names a structure; click (or pick from the list) selects it and fills the
     details panel (description, SNOMED CT body site, related ICD-10-GM codes).
   The list beside the model is the keyboard / screen-reader path; the 3D view is visual.
   CSP-safe ES module: textContent only, no network requests, no innerHTML. */
import * as THREE from "../vendor/three-0.169.0/three.module.min.js";
import { addStage, buildAnatomy } from "./anatomy-model.js";

const root = document.querySelector("[data-ax]");
const dataNode = document.getElementById("anatomy-data");
if (root && dataNode) { start(JSON.parse(dataNode.textContent)); }

function start(data) {
  const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
  const partsById = {};
  data.parts.forEach((p) => { partsById[p.id] = p; });
  const systemsById = {};
  data.systems.forEach((s) => { systemsById[s.id] = s; });

  const active = new Set(["muscular"]);
  let showSkin = true;
  let selected = null;
  let hovered = null;

  /* ---------------- details panel + list (work without WebGL) ---------------- */
  const $ = (sel) => root.querySelector(sel);
  const systemButtons = Array.prototype.slice.call(root.querySelectorAll("[data-ax-system]"));
  const partButtons = Array.prototype.slice.call(root.querySelectorAll("[data-ax-part]"));
  const search = $("[data-ax-search]");
  const stage = $("[data-ax-stage]");
  const tip = $("[data-ax-tip]");

  function sideText(side) { return side ? (side === "left" ? "Left " : "Right ") : ""; }

  function showInfo(partId, side) {
    const p = partsById[partId];
    if (!p) { return; }
    const sys = systemsById[p.system];
    $("[data-ax-info-system]").textContent = sys.label + " system";
    $("[data-ax-info-name]").textContent = sideText(side) + (side ? p.name.charAt(0).toLowerCase() + p.name.slice(1) : p.name);
    $("[data-ax-info-text]").textContent = p.description;
    $("[data-ax-info-codes]").hidden = false;
    $("[data-ax-info-snomed]").textContent = p.snomed ? p.snomed.display + " — " + p.snomed.code : "—";
    const list = $("[data-ax-info-icd]");
    while (list.firstChild) { list.removeChild(list.firstChild); }
    if (!p.icd.length) {
      const li = document.createElement("li");
      li.textContent = "No linked code in the demo catalogue";
      list.appendChild(li);
    }
    p.icd.forEach((c) => {
      const li = document.createElement("li");
      const code = document.createElement("strong");
      code.textContent = c.code;
      li.appendChild(code);
      li.appendChild(document.createTextNode(" " + c.display));
      list.appendChild(li);
    });
    const link = $("[data-ax-intake]");
    if (p.snomed) {
      const url = new URL(link.getAttribute("href"), window.location.href);
      url.search = "";
      url.searchParams.set("site", p.snomed.code);
      if (side) { url.searchParams.set("side", side); }
      link.setAttribute("href", url.pathname + url.search);
      link.hidden = false;
    } else {
      link.hidden = true;
    }
    partButtons.forEach((b) => {
      if (b.getAttribute("data-ax-part") === partId) { b.setAttribute("aria-current", "true"); } else { b.removeAttribute("aria-current"); }
    });
  }

  function setSystems() {
    systemButtons.forEach((b) => b.setAttribute("aria-pressed", active.has(b.getAttribute("data-ax-system")) ? "true" : "false"));
    root.querySelectorAll("[data-ax-group]").forEach((g) => g.classList.toggle("is-off", !active.has(g.getAttribute("data-ax-group"))));
    if (viewer) { viewer.refresh(); }
  }

  systemButtons.forEach((b) => b.addEventListener("click", () => {
    const id = b.getAttribute("data-ax-system");
    if (active.has(id) && active.size > 1) { active.delete(id); } else { active.add(id); }
    setSystems();
  }));
  const skinToggle = $("[data-ax-skin]");
  skinToggle.addEventListener("change", () => { showSkin = skinToggle.checked; if (viewer) { viewer.refresh(); } });

  function selectPart(partId, side, fromList) {
    const p = partsById[partId];
    if (!p) { return; }
    if (!active.has(p.system)) { active.add(p.system); setSystems(); }
    selected = { partId, side: side || null };
    showInfo(partId, side);
    if (viewer) { viewer.select(selected, fromList); }
  }
  partButtons.forEach((b) => b.addEventListener("click", () => selectPart(b.getAttribute("data-ax-part"), null, true)));

  search.addEventListener("input", () => {
    const q = search.value.trim().toLowerCase();
    partButtons.forEach((b) => { b.parentElement.hidden = q !== "" && b.textContent.toLowerCase().indexOf(q) === -1; });
    root.querySelectorAll("[data-ax-group]").forEach((g) => {
      g.hidden = Array.prototype.every.call(g.querySelectorAll("li"), (li) => li.hidden);
    });
  });

  /* ---------------- 3D viewer ---------------- */
  const viewer = createViewer();
  setSystems();

  function createViewer() {
    let renderer;
    try {
      renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, powerPreference: "low-power" });
    } catch (err) {
      const msg = document.createElement("p");
      msg.className = "ix-stage-msg";
      msg.textContent = "3D view unavailable (WebGL is turned off or unsupported). Use the list to explore.";
      stage.appendChild(msg);
      root.querySelectorAll(".ix-toolbar button").forEach((b) => { b.disabled = true; });
      return null;
    }
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer.toneMapping = THREE.ACESFilmicToneMapping;
    renderer.toneMappingExposure = 1.2;
    renderer.domElement.className = "ix-canvas";
    stage.appendChild(renderer.domElement);

    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(30, 1, 0.05, 50);
    const { halo } = addStage(THREE, scene);
    const model = buildAnatomy(THREE);
    scene.add(model.body);
    const visual = model.visual;
    const pickable = [].concat(visual.muscle, visual.bone, visual.organ, visual.vessel, visual.nerve);

    const FULL = { muscle: 0.92, bone: 0.95, organ: 0.95, vessel: 0.95, nerve: 0.95 };
    const GHOST = { muscle: 0.05, bone: 0.06, organ: 0.06, vessel: 0, nerve: 0 };

    function isOn(m) { return m.userData.system && active.has(m.userData.system); }

    function refresh() {
      const skinOpacity = showSkin ? (active.has("muscular") ? 0.1 : 0.16) : 0;
      visual.skin.forEach((m) => { m.material.opacity = skinOpacity; m.visible = showSkin; });
      visual.outline.forEach((m) => { m.material.opacity = showSkin ? 0.3 : 0; m.visible = showSkin; });
      pickable.forEach((m) => {
        const on = isOn(m);
        m.material.color.setHex(m.userData.baseColor);
        m.material.emissive.setHex(m.userData.baseEmissive);
        m.material.emissiveIntensity = m.userData.baseIntensity;
        m.material.opacity = on ? FULL[m.userData.kind] : GHOST[m.userData.kind];
        m.material.depthWrite = on;
        m.visible = m.material.opacity > 0.01;
      });
      highlight();
      const names = Array.from(active).map((id) => systemsById[id].label.toLowerCase());
      stage.setAttribute("aria-label", "3D anatomical model showing the " + names.join(", ") + " system" + (names.length > 1 ? "s" : "") + "." + (selected ? " Selected: " + $("[data-ax-info-name]").textContent + "." : ""));
      requestRender();
    }

    const SELECT_COLOR = 0x22d3ee;
    const HOVER_BOOST = 0.9;
    let pulse = [];

    function meshesOf(sel) {
      return (model.parts.get(sel.partId) || []).filter((m) => !sel.side || !m.userData.side || m.userData.side === sel.side);
    }

    function highlight() {
      pulse = [];
      if (hovered && (!selected || hovered.partId !== selected.partId || hovered.side !== selected.side)) {
        meshesOf(hovered).forEach((m) => { m.material.emissiveIntensity = HOVER_BOOST; });
      }
      if (selected) {
        meshesOf(selected).forEach((m) => {
          m.material.emissive.setHex(SELECT_COLOR);
          m.material.emissiveIntensity = 0.9;
          m.material.opacity = 1;
          m.material.depthWrite = true;
          m.visible = true;
          pulse.push(m);
        });
      }
    }

    /* ---------------- camera rig ---------------- */
    const HOME = { theta: 0, phi: 0.12, dist: 3.6, y: 0.92 };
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
    function snap() {
      if (reduceMotion.matches) { Object.assign(rig, { theta: goal.theta, phi: goal.phi, dist: goal.dist }); rig.target.copy(goal.target); }
      requestRender();
    }

    function focus(sel) {
      const meshes = meshesOf(sel);
      if (!meshes.length) { return; }
      const box = new THREE.Box3();
      meshes.forEach((m) => box.expandByObject(m));
      const c = box.getCenter(new THREE.Vector3());
      const size = box.getSize(new THREE.Vector3()).length();
      goal.target.set(c.x * 0.6, c.y, c.z * 0.3);
      goal.dist = Math.max(1.5, Math.min(3.2, 1.3 + size * 2.2));
      const p = partsById[sel.partId];
      const backSide = ["spine", "spinal_cord", "erector_spinae", "latissimus", "gluteus", "hamstrings", "gastrocnemius", "kidneys", "sciatic", "triceps"];
      goal.theta = backSide.indexOf(p.id) !== -1 ? Math.PI : (Math.abs(c.x) > 0.15 && meshes.length < 4 ? (c.x > 0 ? 0.5 : -0.5) : 0);
      snap();
    }

    function select(sel) {
      refresh();
      focus(sel);
    }

    /* ---------------- interaction ---------------- */
    const raycaster = new THREE.Raycaster();
    const pointer = new THREE.Vector2();
    let drag = null;

    function pick(e) {
      const rect = renderer.domElement.getBoundingClientRect();
      pointer.x = ((e.clientX - rect.left) / rect.width) * 2 - 1;
      pointer.y = -((e.clientY - rect.top) / rect.height) * 2 + 1;
      raycaster.setFromCamera(pointer, camera);
      const hits = raycaster.intersectObjects(pickable.filter((m) => m.visible && isOn(m)), false);
      return hits.length ? hits[0].object.userData : null;
    }

    stage.addEventListener("pointerdown", (e) => {
      drag = { x: e.clientX, y: e.clientY, theta: goal.theta, phi: goal.phi, moved: false };
      stage.setPointerCapture(e.pointerId);
    });
    stage.addEventListener("pointermove", (e) => {
      if (drag) {
        const dx = e.clientX - drag.x;
        const dy = e.clientY - drag.y;
        if (Math.abs(dx) + Math.abs(dy) > 4) { drag.moved = true; }
        goal.theta = drag.theta - dx * 0.01;
        goal.phi = Math.max(-0.25, Math.min(0.7, drag.phi + dy * 0.006));
        tip.hidden = true;
        snap();
        return;
      }
      const ud = pick(e);
      const next = ud ? { partId: ud.partId, side: ud.side } : null;
      if (JSON.stringify(next) !== JSON.stringify(hovered)) {
        hovered = next;
        refresh();
      }
      if (ud) {
        const p = partsById[ud.partId];
        tip.textContent = sideText(ud.side) + (ud.side ? p.name.charAt(0).toLowerCase() + p.name.slice(1) : p.name);
        const rect = stage.getBoundingClientRect();
        tip.style.setProperty("--x", (e.clientX - rect.left) + "px");
        tip.style.setProperty("--y", (e.clientY - rect.top) + "px");
        tip.hidden = false;
        stage.classList.add("is-pointing");
      } else {
        tip.hidden = true;
        stage.classList.remove("is-pointing");
      }
    });
    stage.addEventListener("pointerleave", () => { hovered = null; tip.hidden = true; refresh(); });
    stage.addEventListener("pointerup", (e) => {
      const wasClick = drag && !drag.moved;
      drag = null;
      if (!wasClick) { return; }
      const ud = pick(e);
      if (ud) { selectPart(ud.partId, ud.side, false); }
    });
    stage.addEventListener("pointercancel", () => { drag = null; });

    stage.addEventListener("keydown", (e) => {
      if (e.key === "ArrowLeft") { goal.theta -= 0.3; }
      else if (e.key === "ArrowRight") { goal.theta += 0.3; }
      else if (e.key === "ArrowUp") { goal.phi = Math.min(0.7, goal.phi + 0.1); }
      else if (e.key === "ArrowDown") { goal.phi = Math.max(-0.25, goal.phi - 0.1); }
      else if (e.key === "+" || e.key === "=") { goal.dist = Math.max(1.2, goal.dist - 0.3); }
      else if (e.key === "-") { goal.dist = Math.min(5, goal.dist + 0.3); }
      else { return; }
      e.preventDefault();
      snap();
    });

    const VIEWS = { front: 0, back: Math.PI, left: Math.PI / 2, right: -Math.PI / 2 };
    const viewButtons = Array.prototype.slice.call(root.querySelectorAll("[data-ax-view]"));
    viewButtons.forEach((b) => b.addEventListener("click", () => {
      goal.theta = VIEWS[b.getAttribute("data-ax-view")];
      goal.phi = HOME.phi;
      viewButtons.forEach((o) => o.setAttribute("aria-pressed", o === b ? "true" : "false"));
      snap();
    }));
    root.querySelectorAll("[data-ax-zoom]").forEach((b) => b.addEventListener("click", () => {
      goal.dist = b.getAttribute("data-ax-zoom") === "in" ? Math.max(1.2, goal.dist - 0.4) : Math.min(5, goal.dist + 0.4);
      snap();
    }));
    const spin = $("[data-ax-spin]");
    if (reduceMotion.matches) { spin.disabled = true; spin.title = "Disabled because reduced motion is on"; }
    spin.addEventListener("click", () => {
      autoSpin = !autoSpin;
      spin.setAttribute("aria-pressed", autoSpin ? "true" : "false");
      requestRender();
    });
    $("[data-ax-reset]").addEventListener("click", () => {
      Object.assign(goal, { theta: HOME.theta, phi: HOME.phi, dist: HOME.dist });
      goal.target.set(0, HOME.y, 0);
      viewButtons.forEach((o) => o.setAttribute("aria-pressed", o.getAttribute("data-ax-view") === "front" ? "true" : "false"));
      snap();
    });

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

      // Dim muscles on the far side of the body so the back does not show through.
      const sx = Math.sin(rig.theta);
      const sz = Math.cos(rig.theta);
      visual.muscle.forEach((m) => {
        if (!m.userData.facing || !isOn(m) || pulse.indexOf(m) !== -1) { return; }
        const dot = m.userData.facing[0] * sx + m.userData.facing[1] * sz;
        m.material.opacity = dot < -0.3 ? FULL.muscle * 0.2 : FULL.muscle;
      });

      let animating = autoSpin || Math.abs(goal.theta - rig.theta) > 1e-3 || Math.abs(goal.dist - rig.dist) > 1e-3 || rig.target.distanceTo(goal.target) > 1e-3 || Math.abs(goal.phi - rig.phi) > 1e-3;
      if (!reduceMotion.matches) {
        const p = 0.65 + 0.35 * Math.sin(t * 4);
        pulse.forEach((m) => { m.material.emissiveIntensity = 0.45 + 0.7 * p; });
        halo.material.opacity = 0.35 + 0.25 * p;
        const breath = 1 + 0.012 * Math.sin(t * 1.6);
        model.body.scale.set(breath, 1, breath);
        animating = true;
      }
      renderer.render(scene, camera);
      if (animating) { requestRender(); }
    }

    resize();
    frame();
    return { refresh, select };
  }
}
