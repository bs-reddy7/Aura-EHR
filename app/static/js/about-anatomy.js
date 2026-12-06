/* AURA About EHR: "Anatomy of a record" scroll story with a layered 3D body.
 * Layers appear in step order (skeleton -> nerves -> organs -> muscles -> skin -> clothes) and the body
 * turns a full revolution across the section. The model loads only when the section nears
 * the viewport. Without JS or WebGL the text steps still read normally.
 * prefers-reduced-motion: layers switch without fades, no rotation, no scan line. */
import { THREE, anatomyMaterial, createViewer, loadBundle, reducedMotion, webglAvailable } from "./anatomy3d.js";

const story = document.querySelector("[data-anatomy-story]");

const LAYERS = ["skeleton", "nerves", "organs", "muscles", "skin", "clothes"];
// BodyParts3D has the central nervous system only (brain, spinal cord), which sits inside the
// skull and spine; while nerves and organs are introduced the skeleton is shown as an x-ray ghost.
const GHOST = { layer: "skeleton", stages: [1, 2], opacity: 0.22 };
const SKIN_STAGE = LAYERS.indexOf("skin");
const COLORS = {
  bone: [0xe7e0cf, { roughness: 0.6, clearcoat: 0.15 }],
  nerve: [0xf2c230, { roughness: 0.35, emissive: 0x5a3c00 }],
  heart: [0xa3242c, { clearcoat: 0.6, roughness: 0.42 }],
  lung: [0xdf9a98, { roughness: 0.6 }],
  liver: [0x7a2e24, { clearcoat: 0.5 }],
  gut: [0xd98b74, { clearcoat: 0.5 }],
  kidney: [0x8c3a33, { clearcoat: 0.5 }],
  spleen: [0x6e3550, { clearcoat: 0.5 }],
  pancreas: [0xdcae76, {}],
  muscle: [0xa9443d, { roughness: 0.55, clearcoat: 0.25 }],
  skin: [0xd6b29a, { roughness: 0.7, clearcoat: 0.05, sheen: 0.4, sheenColor: 0xffe7d6 }],
  underwear: [0x3f3f46, { roughness: 0.85, clearcoat: 0, side: THREE.DoubleSide }],
  scrubs: [0x0f766e, { roughness: 0.85, clearcoat: 0, sheen: 0.5, sheenColor: 0x5eead4, side: THREE.DoubleSide }],
};
const FADE_MS = 700;

function init() {
  if (!story) return;
  const stageEl = story.querySelector("[data-anatomy-figure]");
  const canvas = story.querySelector("[data-anatomy-canvas]");
  const scan = story.querySelector(".aura-anatomy-scan");
  const steps = Array.from(story.querySelectorAll("[data-anatomy-step]"));
  const buttons = Array.from(story.querySelectorAll("[data-anatomy-goto]"));
  const motion = reducedMotion();
  let current = -1;
  let viewer = null;
  let layerMeshes = null; // layer name -> Mesh[]
  const fades = new Map(); // mesh -> { from, to, start }

  story.classList.add("is-enhanced");

  function playScan() {
    if (!scan || motion.matches) return;
    scan.classList.remove("is-scanning");
    void scan.offsetWidth; // restart the CSS animation
    scan.classList.add("is-scanning");
  }

  function applyLayers(animate) {
    if (!layerMeshes) return;
    const now = performance.now();
    LAYERS.forEach((name, i) => {
      let target = i <= current ? 1 : 0;
      if (target && name === GHOST.layer && GHOST.stages.includes(current)) target = GHOST.opacity;
      // Once the skin is on, the inner layers are hidden (they would only poke through the
      // simplified skin as specks) and they come back when scrolling up again.
      if (target && current >= SKIN_STAGE && i < SKIN_STAGE) target = 0;
      for (const mesh of layerMeshes.get(name) || []) {
        const from = mesh.material.opacity;
        if (!animate || motion.matches) {
          setOpacity(mesh, target);
          fades.delete(mesh);
        } else if (from !== target) {
          fades.set(mesh, { from, to: target, start: now });
        }
      }
    });
    viewer.request();
  }

  function setOpacity(mesh, o) {
    mesh.material.opacity = o;
    mesh.visible = o > 0.001;
    const transparent = o < 0.999;
    if (mesh.material.transparent !== transparent) {
      mesh.material.transparent = transparent;
      mesh.material.depthWrite = !transparent;
      mesh.material.needsUpdate = true;
    }
  }

  function setStage(index) {
    if (index === current) return;
    const first = current === -1;
    current = index;
    stageEl.setAttribute("data-stage", String(index));
    steps.forEach((s, i) => s.classList.toggle("is-active", i === index));
    buttons.forEach((b, i) => {
      if (i === index) b.setAttribute("aria-current", "step");
      else b.removeAttribute("aria-current");
      b.classList.toggle("is-done", i < index);
    });
    applyLayers(!first);
    if (!first) playScan();
  }

  function progress() {
    const vh = window.innerHeight || document.documentElement.clientHeight;
    const rect = story.getBoundingClientRect();
    const travel = rect.height - vh;
    return travel > 0 ? Math.min(1, Math.max(0, -rect.top / travel)) : 0;
  }

  let ticking = false;
  function onScroll() {
    if (ticking) return;
    ticking = true;
    requestAnimationFrame(() => {
      ticking = false;
      const vh = window.innerHeight || document.documentElement.clientHeight;
      let stage = 0;
      steps.forEach((s, i) => { if (s.getBoundingClientRect().top < vh * 0.6) stage = i; });
      setStage(stage);
      if (viewer) viewer.request();
    });
  }

  async function mount() {
    if (!canvas || !webglAvailable()) {
      stageEl.classList.add("is-unavailable");
      return;
    }
    try {
      viewer = createViewer(canvas, { fov: 26, distance: 4.7 });
      const { meshes } = await loadBundle(canvas.dataset.modelJson, canvas.dataset.modelBin, (g) => {
        const [color, opts] = COLORS[g.role] || [0xb0b0b0, {}];
        return anatomyMaterial(color, { ...opts, transparent: true, opacity: 0 });
      });
      const THREE = viewer.THREE;
      const body = new THREE.Group();
      layerMeshes = new Map(LAYERS.map((l) => [l, []]));
      meshes.forEach((m) => {
        m.visible = false;
        body.add(m);
        if (layerMeshes.has(m.userData.layer)) layerMeshes.get(m.userData.layer).push(m);
      });
      // Draw outer layers last so fading skin/muscle blend over the inner anatomy.
      LAYERS.forEach((l, i) => layerMeshes.get(l).forEach((m) => { m.renderOrder = i; }));
      const upright = new THREE.Group();
      upright.rotation.x = -Math.PI / 2; // source data is Z-up
      upright.add(body);
      const turn = new THREE.Group();
      turn.add(upright);
      viewer.scene.add(turn);

      viewer.onDraw((now) => {
        turn.rotation.y = motion.matches ? 0 : progress() * Math.PI * 2;
        let running = false;
        fades.forEach((f, mesh) => {
          const t = Math.min(1, (now - f.start) / FADE_MS);
          const e = 1 - Math.pow(1 - t, 3);
          setOpacity(mesh, f.from + (f.to - f.from) * e);
          if (t >= 1) fades.delete(mesh);
          else running = true;
        });
        return running;
      });
      applyLayers(false);
      stageEl.classList.add("is-ready");
    } catch (e) {
      stageEl.classList.add("is-unavailable");
    }
  }

  buttons.forEach((btn) => {
    btn.addEventListener("click", () => {
      const step = steps[Number(btn.getAttribute("data-anatomy-goto"))];
      if (!step) return;
      step.scrollIntoView({ behavior: motion.matches ? "auto" : "smooth", block: "center" });
      step.focus({ preventScroll: true });
    });
  });

  window.addEventListener("scroll", onScroll, { passive: true });
  window.addEventListener("resize", onScroll);
  if (motion.addEventListener) motion.addEventListener("change", () => { applyLayers(false); onScroll(); });

  // Load the 2 MB model only when the section approaches the viewport.
  const io = new IntersectionObserver((entries) => {
    if (entries.some((e) => e.isIntersecting)) {
      io.disconnect();
      mount();
    }
  }, { rootMargin: "600px 0px" });
  io.observe(story);

  setStage(0);
}

init();
