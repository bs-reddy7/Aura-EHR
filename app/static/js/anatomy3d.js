/* AURA public pages: shared helpers for the 3D anatomy illustrations.
 * Loads the compact "aura-mesh-1" bundles built by tools/build_anatomy.py from same-origin
 * static files, and sets up a transparent, render-on-demand Three.js viewer.
 * Presentation only: no storage, no HTML injection, no external requests. */
import * as THREE from "../vendor/three-0.187.0/three.module.js";

export { THREE };

export function reducedMotion() {
  return window.matchMedia("(prefers-reduced-motion: reduce)");
}

export function webglAvailable() {
  try {
    const c = document.createElement("canvas");
    return !!(window.WebGLRenderingContext && (c.getContext("webgl2") || c.getContext("webgl")));
  } catch (e) {
    return false;
  }
}

/* Fetch a bundle and return { manifest, meshes: Map(name -> THREE.Mesh) }.
 * Geometry is expressed in normalised units: the bundle's longest half-extent is 1. */
export async function loadBundle(jsonUrl, binUrl, materialFor) {
  const [manifest, buffer] = await Promise.all([
    fetch(jsonUrl, { credentials: "same-origin" }).then((r) => {
      if (!r.ok) throw new Error("model manifest unavailable");
      return r.json();
    }),
    fetch(binUrl, { credentials: "same-origin" }).then((r) => {
      if (!r.ok) throw new Error("model data unavailable");
      return r.arrayBuffer();
    }),
  ]);
  if (manifest.format !== "aura-mesh-1") throw new Error("unexpected model format");
  const meshes = new Map();
  for (const g of manifest.groups) {
    const q = new Int16Array(buffer, g.positions, g.vertices * 3);
    const positions = new Float32Array(q.length);
    for (let i = 0; i < q.length; i++) positions[i] = q[i] / 32767;
    const IndexArray = g.indexType === "u16" ? Uint16Array : Uint32Array;
    const geometry = new THREE.BufferGeometry();
    geometry.setAttribute("position", new THREE.BufferAttribute(positions, 3));
    geometry.setIndex(new THREE.BufferAttribute(new IndexArray(buffer, g.indices, g.faces * 3), 1));
    geometry.computeVertexNormals();
    const mesh = new THREE.Mesh(geometry, materialFor(g));
    mesh.name = g.name;
    mesh.userData = { layer: g.layer, role: g.role };
    meshes.set(g.name, mesh);
  }
  return { manifest, meshes };
}

/* Transparent renderer + camera + studio lighting, resized with its canvas, drawing only on request. */
export function createViewer(canvas, { fov = 30, distance = 4.2 } = {}) {
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true, powerPreference: "low-power" });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.setClearColor(0x000000, 0);

  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(fov, 1, 0.1, 50);
  camera.position.set(0, 0, distance);

  scene.add(new THREE.HemisphereLight(0xffffff, 0x3a2a2a, 1.15));
  const key = new THREE.DirectionalLight(0xffffff, 2.3);
  key.position.set(2.5, 3, 4);
  scene.add(key);
  const fill = new THREE.DirectionalLight(0xffffff, 0.6);
  fill.position.set(-3, 0.5, 2);
  scene.add(fill);
  const rim = new THREE.DirectionalLight(0x9fe8cf, 1.1); // faint emerald rim, matches the AURA accent
  rim.position.set(-2, 2, -3);
  scene.add(rim);

  let frame = 0;
  let drawHook = null;
  function draw(now) {
    frame = 0;
    const again = drawHook ? drawHook(now) : false;
    renderer.render(scene, camera);
    if (again) request();
  }
  function request() {
    if (!frame) frame = requestAnimationFrame(draw);
  }
  function resize() {
    const w = canvas.clientWidth;
    const h = canvas.clientHeight;
    if (!w || !h) return;
    renderer.setSize(w, h, false);
    camera.aspect = w / h;
    camera.updateProjectionMatrix();
    request();
  }
  new ResizeObserver(resize).observe(canvas);
  resize();

  return {
    THREE, renderer, scene, camera,
    onDraw(fn) { drawHook = fn; },
    request,
  };
}

/* Physically based materials with a light clear-coat, tuned to read on both light and dark pages. */
export function anatomyMaterial(color, opts = {}) {
  return new THREE.MeshPhysicalMaterial({
    color, roughness: 0.5, metalness: 0, clearcoat: 0.35, clearcoatRoughness: 0.5, ...opts,
  });
}
