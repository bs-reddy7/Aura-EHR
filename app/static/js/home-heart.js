/* AURA Home: 3D heart background that beats as the page scrolls.
 * Each scroll step queues one "lub-dub" contraction; scrolling faster raises the rate.
 * The heart turns with page position and fades back behind content after the hero.
 * prefers-reduced-motion: a still heart, no beat, no turn. No WebGL: the canvas stays hidden. */
import { anatomyMaterial, createViewer, loadBundle, reducedMotion, webglAvailable } from "./anatomy3d.js";

const canvas = document.querySelector("[data-heart-canvas]");
const hero = document.querySelector("[data-heart-hero]");

const COLORS = { myocardium: 0xa3242c, artery: 0xd4413c, vein: 0x3c5db4 };
const BEAT_MS = 560;      // one lub-dub
const STEP_PX = 120;      // scroll distance that triggers a beat
const MIN_GAP_MS = 300;   // fastest possible rate (~200 bpm)

function contraction(t) { // t in [0, 1] -> 0..~1, two Gaussian pulses (S1 "lub", S2 "dub")
  const lub = Math.exp(-(((t - 0.16) / 0.085) ** 2));
  const dub = 0.55 * Math.exp(-(((t - 0.48) / 0.075) ** 2));
  return lub + dub;
}

async function main() {
  if (!canvas || !webglAvailable()) return;
  const motion = reducedMotion();
  let viewer, THREE, heart;
  try {
    viewer = createViewer(canvas, { fov: 28, distance: 4.6 });
    THREE = viewer.THREE;
    const { meshes } = await loadBundle(canvas.dataset.modelJson, canvas.dataset.modelBin,
      (g) => anatomyMaterial(COLORS[g.role] ?? 0xb0b0b0, g.role === "myocardium" ? { clearcoat: 0.6, roughness: 0.42 } : {}));
    heart = new THREE.Group();
    meshes.forEach((m) => heart.add(m));
  } catch (e) {
    canvas.hidden = true;
    return;
  }

  // Centre on the heart wall (great vessels extend above it) and stand it upright (source is Z-up).
  const wall = heart.getObjectByName("wall");
  wall.geometry.computeBoundingBox();
  const c = new THREE.Vector3();
  wall.geometry.boundingBox.getCenter(c);
  heart.position.set(-c.x, -c.y, -c.z);
  const upright = new THREE.Group();
  upright.rotation.x = -Math.PI / 2;
  upright.add(heart);
  const beatGroup = new THREE.Group();
  beatGroup.add(upright);
  const turn = new THREE.Group();
  turn.add(beatGroup);
  turn.scale.setScalar(1.15);
  viewer.scene.add(turn);

  let beatStart = -1;
  let lastBeat = -Infinity;
  let lastY = window.scrollY;
  let travelled = 0;

  function update(now) {
    const max = Math.max(1, document.documentElement.scrollHeight - window.innerHeight);
    const p = window.scrollY / max;
    if (!motion.matches) {
      turn.rotation.y = -0.35 + p * Math.PI * 2;
      turn.rotation.x = 0.1;
    } else {
      turn.rotation.set(0.1, -0.35, 0);
    }
    // Fade behind content once the hero has scrolled away.
    const heroH = hero ? hero.offsetHeight : window.innerHeight;
    const fade = Math.min(1, Math.max(0, window.scrollY / (heroH * 0.75)));
    canvas.style.setProperty("--heart-fade", fade.toFixed(3));

    let k = 0;
    if (beatStart >= 0) {
      const t = (now - beatStart) / BEAT_MS;
      if (t >= 1) beatStart = -1;
      else k = contraction(t);
    }
    // Ventricles shorten and slightly widen as they contract.
    beatGroup.scale.set(1 + 0.025 * k, 1 - 0.07 * k, 1 + 0.025 * k);
    return beatStart >= 0;
  }
  viewer.onDraw(update);

  window.addEventListener("scroll", () => {
    const y = window.scrollY;
    travelled += Math.abs(y - lastY);
    lastY = y;
    const now = performance.now();
    if (!motion.matches && travelled >= STEP_PX && beatStart < 0 && now - lastBeat >= MIN_GAP_MS) {
      travelled = 0;
      beatStart = lastBeat = now;
    }
    viewer.request();
  }, { passive: true });
  if (motion.addEventListener) motion.addEventListener("change", () => viewer.request());

  viewer.request();
  canvas.classList.add("is-ready");
}

main();
