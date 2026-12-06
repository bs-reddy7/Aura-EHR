/* AURA heart stage — source for static/js/heart-stage.js (bundled with esbuild; see
   frontend/heart/README.md).

   Renders the BodyParts3D-derived heart (CC BY 4.0) as an intact, frosted-jade sculpture
   with luminous coronary arteries, and a few original butterflies that emerge from behind
   it as the visitor scrolls. Decorative only: never patient monitoring.
   - Transparent canvas so DOM layers behind and in front stay visible (true layering).
   - The body is ONE closed surface (see build_heart.py). It is drawn with a depth
     pre-pass, so only its outermost skin is shaded: no stacked translucent layers, no
     transparency-sorting artefacts. The skin's alpha follows a fresnel term (frosted).
   - Butterflies share the scene and the depth buffer, so the heart genuinely hides them
     while they are behind it. Their wings are drawn procedurally on a 2-D canvas.
   - Renders on demand: only while visible, while the tab is visible, and while the
     heartbeat runs or the scroll state changes. DPR capped at 1.5 and lowered if slow.
   - No network access beyond the same-origin GLB; no eval, no inline styles. */
import {
  BufferAttribute, BufferGeometry, Color, Group, IcosahedronGeometry, LineBasicMaterial,
  LineSegments, MathUtils, Mesh, MeshBasicMaterial, MeshPhysicalMaterial, MeshStandardMaterial,
  PerspectiveCamera, PMREMGenerator, Scene, SRGBColorSpace, ACESFilmicToneMapping, WebGLRenderer,
  EdgesGeometry, FrontSide, DoubleSide, AdditiveBlending, LessEqualDepth, DirectionalLight,
  CanvasTexture, PlaneGeometry, SphereGeometry, CatmullRomCurve3, Vector3, Matrix4, Quaternion,
} from "three";
import { RoomEnvironment } from "three/examples/jsm/environments/RoomEnvironment.js";

const THEMES = {
  dark: {
    body: 0x8fbfa8, rim: 0xd6f6e6, rimStrength: 0.75, glow: 0x3f9a74, glowStrength: 0.42,
    minAlpha: 0.5, maxAlpha: 0.96, vessel: 0x9fdcc0, vesselGlow: 0.44, shield: 0xb5e4cc,
    exposure: 1.0, key: 0xf4fff8, keyStrength: 1.1,
    wings: [0xbfead5, 0xf1ead6, 0x93d1b5, 0xd3f0e2], wingGlow: 0.5, wingBody: 0x2c4a3e,
  },
  light: {
    body: 0xa9c9b8, rim: 0x1d4a3b, rimStrength: 0.42, glow: 0x6fbf9a, glowStrength: 0.22,
    minAlpha: 0.5, maxAlpha: 0.96, vessel: 0x1f7352, vesselGlow: 0.3, shield: 0x2c5a48,
    exposure: 1.0, key: 0xffffff, keyStrength: 1.2,
    wings: [0x3f8a6c, 0x7a9c88, 0x2c6b53, 0x5d9a80], wingGlow: 0.0, wingBody: 0x1c3a2f,
  },
};

/* Minimal reader for the GLB produced by frontend/heart/build_heart.py:
   POSITION int16-normalised (KHR_mesh_quantization) with a uniform node scale,
   NORMAL int8-normalised (stride 4), uint16 or uint32 indices. Parsed, never executed. */
function parseGlb(buffer) {
  const view = new DataView(buffer);
  if (view.getUint32(0, true) !== 0x46546c67 || view.getUint32(4, true) !== 2) {
    throw new Error("not a glTF 2.0 binary");
  }
  const jsonLength = view.getUint32(12, true);
  const json = JSON.parse(new TextDecoder().decode(new Uint8Array(buffer, 20, jsonLength)));
  const binStart = 20 + jsonLength + 8;
  const out = {};
  json.nodes.forEach(function (node) {
    const mesh = json.meshes[node.mesh];
    const prim = mesh.primitives[0];
    const scale = node.scale ? node.scale[0] : 1;
    const raw = function (i) {
      const a = json.accessors[i];
      const bv = json.bufferViews[a.bufferView];
      const offset = binStart + (bv.byteOffset || 0);
      switch (a.componentType) {
        case 5122: return { a: a, data: new Int16Array(buffer, offset, a.count * 4) };
        case 5120: return { a: a, data: new Int8Array(buffer, offset, a.count * 4) };
        case 5123: return { a: a, data: new Uint16Array(buffer, offset, a.count) };
        case 5125: return { a: a, data: new Uint32Array(buffer, offset, a.count) };
        default: throw new Error("unsupported accessor");
      }
    };
    const unpack = function (src, divisor, mult) {
      const n = src.length / 4, outArr = new Float32Array(n * 3);
      for (let i = 0, j = 0; i < src.length; i += 4, j += 3) {
        outArr[j] = src[i] / divisor * mult; outArr[j + 1] = src[i + 1] / divisor * mult; outArr[j + 2] = src[i + 2] / divisor * mult;
      }
      return outArr;
    };
    const geometry = new BufferGeometry();
    geometry.setAttribute("position", new BufferAttribute(unpack(raw(prim.attributes.POSITION).data, 32767, scale), 3));
    geometry.setAttribute("normal", new BufferAttribute(unpack(raw(prim.attributes.NORMAL).data, 127, 1), 3));
    geometry.setIndex(new BufferAttribute(raw(prim.indices).data, 1));
    geometry.computeBoundingSphere();
    out[mesh.name] = geometry;
  });
  return out;
}

/* Frosted jade skin: one physical surface whose alpha follows a fresnel term (clearer at
   the centre, denser at the silhouette), with a soft emerald inner glow that brightens a
   little with each beat — light scattered inside porcelain rather than refraction. */
function skinMaterial(uniforms) {
  const m = new MeshPhysicalMaterial({
    color: 0xffffff, roughness: 0.42, metalness: 0.02, clearcoat: 1, clearcoatRoughness: 0.18,
    sheen: 0.6, sheenRoughness: 0.5, sheenColor: 0xe6fff2,
    transparent: true, depthWrite: false, depthFunc: LessEqualDepth, side: FrontSide, envMapIntensity: 1.1,
  });
  m.onBeforeCompile = function (shader) {
    shader.uniforms.uRim = uniforms.rim;
    shader.uniforms.uRimStrength = uniforms.rimStrength;
    shader.uniforms.uGlow = uniforms.glow;
    shader.uniforms.uGlowStrength = uniforms.glowStrength;
    shader.uniforms.uMinAlpha = uniforms.minAlpha;
    shader.uniforms.uMaxAlpha = uniforms.maxAlpha;
    shader.uniforms.uPulse = uniforms.pulse;
    shader.fragmentShader = "uniform vec3 uRim;\nuniform float uRimStrength;\nuniform vec3 uGlow;\nuniform float uGlowStrength;\nuniform float uMinAlpha;\nuniform float uMaxAlpha;\nuniform float uPulse;\n" +
      shader.fragmentShader.replace(
        "#include <dithering_fragment>",
        "float auraFacing = clamp(abs(dot(normalize(vViewPosition), normal)), 0.0, 1.0);\n" +
        "float auraFres = pow(1.0 - auraFacing, 2.2);\n" +
        "gl_FragColor.rgb += uGlow * uGlowStrength * pow(auraFacing, 1.6) * (0.8 + 0.35 * uPulse);\n" +
        "gl_FragColor.rgb = mix(gl_FragColor.rgb, uRim, auraFres * uRimStrength);\n" +
        "gl_FragColor.a = mix(uMinAlpha, uMaxAlpha, smoothstep(0.0, 0.85, auraFres));\n" +
        "#include <dithering_fragment>"
      );
  };
  return m;
}

/* ------------------------------------------------------------------ butterflies -------
   Original artwork: a forewing and hindwing drawn as Bezier shapes with fine radiating
   veins, a soft margin and two faint spots. Drawn once in neutral tones and tinted per
   butterfly by the material colour. Hinge at the left edge (x = 0) of the texture. */
function wingTexture() {
  const c = document.createElement("canvas");
  c.width = 512; c.height = 512;
  const g = c.getContext("2d");
  /* broad, overlapping wings: a rounded-triangular forewing over a scalloped hindwing */
  const fore = new Path2D();
  fore.moveTo(4, 250);
  fore.bezierCurveTo(40, 168, 150, 60, 330, 30);
  fore.bezierCurveTo(432, 14, 502, 42, 496, 98);
  fore.bezierCurveTo(490, 172, 430, 232, 330, 262);
  fore.bezierCurveTo(220, 292, 90, 282, 4, 268);
  fore.closePath();
  const hind = new Path2D();
  hind.moveTo(4, 262);
  hind.bezierCurveTo(130, 248, 300, 262, 382, 322);
  hind.bezierCurveTo(444, 368, 432, 452, 362, 484);
  hind.bezierCurveTo(292, 514, 188, 482, 120, 420);
  hind.bezierCurveTo(70, 376, 30, 320, 4, 282);
  hind.closePath();

  function membrane(path, cx, cy, r) {
    g.save();
    g.clip(path);
    const grad = g.createRadialGradient(0, 260, 10, cx, cy, r);
    grad.addColorStop(0, "rgba(255,255,255,0.9)");
    grad.addColorStop(0.55, "rgba(255,255,255,0.58)");
    grad.addColorStop(1, "rgba(255,255,255,0.36)");
    g.fillStyle = grad;
    g.fillRect(0, 0, 512, 512);
    /* soft darker margin along the outer edge, with a fine pale rim */
    g.lineWidth = 30;
    g.strokeStyle = "rgba(150,165,158,0.34)";
    g.stroke(path);
    g.lineWidth = 3;
    g.strokeStyle = "rgba(255,255,255,0.75)";
    g.stroke(path);
    g.restore();
  }

  /* veins: fine strokes radiating from the hinge, clipped to each wing */
  function veins(path, ends, from) {
    g.save();
    g.clip(path);
    g.strokeStyle = "rgba(118,138,130,0.7)";
    g.lineCap = "round";
    ends.forEach(function (e, i) {
      g.lineWidth = i === 0 ? 2.2 : 1.3;
      g.beginPath();
      g.moveTo(6, from);
      g.bezierCurveTo(e[0] * 0.3, from + (e[1] - from) * 0.2, e[0] * 0.7, e[1] + e[2], e[0], e[1]);
      g.stroke();
    });
    g.restore();
  }
  membrane(hind, 300, 420, 340);
  veins(hind, [[392, 340, 8], [408, 420, 4], [340, 486, 0], [232, 476, -6], [140, 424, -8]], 270);
  membrane(fore, 380, 110, 440);
  veins(fore, [[330, 32, 18], [452, 34, 12], [496, 104, 6], [452, 196, 0], [340, 258, -4], [200, 282, -2]], 256);

  /* faint eyespots near the margins */
  g.fillStyle = "rgba(255,255,255,0.5)";
  [[430, 92, 10], [338, 436, 12]].forEach(function (d) { g.beginPath(); g.arc(d[0], d[1], d[2], 0, Math.PI * 2); g.fill(); });
  g.strokeStyle = "rgba(130,150,140,0.45)";
  g.lineWidth = 1.2;
  [[430, 92, 15], [338, 436, 18]].forEach(function (d) { g.beginPath(); g.arc(d[0], d[1], d[2], 0, Math.PI * 2); g.stroke(); });

  const tex = new CanvasTexture(c);
  tex.colorSpace = SRGBColorSpace;
  tex.anisotropy = 4;
  return tex;
}

/* Flight paths in world units relative to the heart's hero position (camera at z 3.4).
   Each butterfly flies during its own window of the scroll-driven flight value (0–1):
   it starts behind the heart, emerges, opens its wings and curves away towards the
   next chapter. Sizes differ; one passes close to the viewer for depth. */
const FLIGHTS = [
  { span: 0.15, tint: 0, window: [0.02, 0.62], phase: 0.0, rate: 7.4, points: [
    [0.06, 0.06, -0.62], [0.30, 0.10, -0.34], [0.52, 0.24, 0.02], [0.66, 0.46, 0.30], [0.98, 0.70, 0.36], [1.70, 1.05, 0.30]] },
  { span: 0.115, tint: 1, window: [0.18, 0.80], phase: 1.7, rate: 8.4, points: [
    [-0.04, 0.16, -0.64], [-0.32, 0.30, -0.36], [-0.46, 0.52, -0.02], [-0.20, 0.76, 0.18], [0.40, 0.92, 0.10], [1.30, 1.20, -0.10]] },
  { span: 0.085, tint: 2, window: [0.34, 0.92], phase: 3.1, rate: 9.6, points: [
    [0.02, 0.26, -0.70], [0.18, 0.50, -0.66], [0.46, 0.64, -0.74], [0.86, 0.66, -0.86], [1.40, 0.72, -1.0], [2.0, 0.84, -1.1]] },
  { span: 0.17, tint: 3, window: [0.48, 1.0], phase: 4.4, rate: 6.6, points: [
    [0.10, -0.10, -0.60], [0.40, -0.18, -0.24], [0.66, -0.12, 0.34], [0.92, 0.06, 0.92], [1.18, 0.34, 1.40], [1.50, 0.70, 1.80]] },
];

function smooth(x) { return x * x * (3 - 2 * x); }

function buildButterflies(texture) {
  const wingGeo = new PlaneGeometry(1, 1);
  wingGeo.translate(0.5, 0, 0);                 // hinge at x = 0
  const bodyGeo = new SphereGeometry(1, 10, 8);
  const antennaGeo = new BufferGeometry();
  antennaGeo.setAttribute("position", new BufferAttribute(new Float32Array([
    0, 0.08, 0, 0.035, 0.2, 0.012, 0, 0.08, 0, -0.035, 0.2, 0.012,
  ]), 3));
  return FLIGHTS.map(function (f) {
    const wingMat = new MeshStandardMaterial({
      map: texture, color: 0xffffff, transparent: true, side: DoubleSide, depthWrite: false,
      roughness: 0.55, metalness: 0.0, emissive: 0xffffff, emissiveMap: texture, emissiveIntensity: 0.1,
      opacity: 0,
    });
    const bodyMat = new MeshStandardMaterial({ color: 0x2c4a3e, roughness: 0.6, transparent: true, opacity: 0 });
    const antennaMat = new LineBasicMaterial({ color: 0x2c4a3e, transparent: true, opacity: 0 });
    const group = new Group();
    const wingL = new Mesh(wingGeo, wingMat);
    const wingR = new Mesh(wingGeo, wingMat);
    wingR.scale.x = -1;
    const body = new Mesh(bodyGeo, bodyMat);
    body.scale.set(0.028, 0.15, 0.028);
    body.position.y = -0.01;
    const antennae = new LineSegments(antennaGeo, antennaMat);
    group.add(wingL, wingR, body, antennae);
    group.scale.setScalar(f.span);
    group.visible = false;
    [wingL, wingR, body, antennae].forEach(function (o) { o.renderOrder = 6; });
    const curve = new CatmullRomCurve3(f.points.map(function (p) { return new Vector3(p[0], p[1], p[2]); }), false, "centripetal", 0.5);
    return { f: f, group: group, wingL: wingL, wingR: wingR, wingMat: wingMat, bodyMat: bodyMat, antennaMat: antennaMat, curve: curve };
  });
}

export function mountHeart(canvas, options) {
  const opts = options || {};
  let renderer;
  try {
    renderer = new WebGLRenderer({ canvas: canvas, antialias: true, alpha: true, powerPreference: "default" });
  } catch (e) {
    return null;
  }
  const maxDpr = Math.min(window.devicePixelRatio || 1, 1.5);
  let dpr = maxDpr;
  renderer.setPixelRatio(dpr);
  renderer.outputColorSpace = SRGBColorSpace;
  renderer.toneMapping = ACESFilmicToneMapping;
  renderer.setClearColor(0x000000, 0);

  const scene = new Scene();
  const pmrem = new PMREMGenerator(renderer);
  scene.environment = pmrem.fromScene(new RoomEnvironment(), 0.04).texture;
  pmrem.dispose();
  const key = new DirectionalLight(0xffffff, 1);
  key.position.set(-1.2, 2.2, 2.6);
  scene.add(key);

  const camera = new PerspectiveCamera(28, 1, 0.05, 20);
  camera.position.set(0, 0, 3.4);

  const uniforms = {
    rim: { value: new Color() }, rimStrength: { value: 0.7 }, glow: { value: new Color() },
    glowStrength: { value: 0.3 }, minAlpha: { value: 0.5 }, maxAlpha: { value: 0.96 }, pulse: { value: 0 },
  };
  const root = new Group();      // scroll-driven transform
  const beat = new Group();      // heartbeat scale
  const tilt = new Group();      // pointer response
  root.add(tilt); tilt.add(beat); scene.add(root);

  const depthMat = new MeshBasicMaterial({ colorWrite: false, depthWrite: true, side: FrontSide });
  const skinMat = skinMaterial(uniforms);
  const baseSkin = new Color();
  const silverSkin = new Color(0xd5dcd8);
  /* Coronaries fade where they are seen edge-on, so the silhouette stays calm */
  const vesselMat = new MeshStandardMaterial({ color: 0xffffff, roughness: 0.35, metalness: 0.3, emissive: 0xffffff, emissiveIntensity: 0.5, transparent: true });
  vesselMat.onBeforeCompile = function (shader) {
    shader.fragmentShader = shader.fragmentShader.replace(
      "#include <dithering_fragment>",
      "gl_FragColor.a *= smoothstep(0.08, 0.5, abs(dot(normalize(vViewPosition), normal)));\n#include <dithering_fragment>"
    );
  };
  const shieldMat = new LineBasicMaterial({ color: 0xffffff, transparent: true, opacity: 0, depthWrite: false, blending: AdditiveBlending });
  const shield = new LineSegments(new EdgesGeometry(new IcosahedronGeometry(0.62, 3), 1), shieldMat);
  shield.renderOrder = 5;
  root.add(shield);

  /* Butterflies live in world space (not under the heart's transform), so the heart can
     recede while they fly on. */
  const flock = buildButterflies(wingTexture());
  const flightRoot = new Group();
  flock.forEach(function (b) { flightRoot.add(b.group); });
  scene.add(flightRoot);

  let themeName = "dark";
  function applyTheme(name) {
    themeName = THEMES[name] ? name : "dark";
    const t = THEMES[themeName];
    baseSkin.set(t.body);
    uniforms.rim.value.set(t.rim); uniforms.rimStrength.value = t.rimStrength;
    uniforms.glow.value.set(t.glow); uniforms.glowStrength.value = t.glowStrength;
    uniforms.minAlpha.value = t.minAlpha; uniforms.maxAlpha.value = t.maxAlpha;
    vesselMat.color.set(t.vessel); vesselMat.emissive.set(t.vessel);
    shieldMat.color.set(t.shield);
    key.color.set(t.key); key.intensity = t.keyStrength;
    flock.forEach(function (b) {
      b.wingMat.color.set(t.wings[b.f.tint]);
      b.wingMat.emissive.set(t.wings[b.f.tint]);
      b.wingMat.emissiveIntensity = t.wingGlow;
      b.bodyMat.color.set(t.wingBody); b.antennaMat.color.set(t.wingBody);
    });
    renderer.toneMappingExposure = t.exposure;
    requestRender();
  }

  /* compose: optional per-butterfly progress (−1 = hidden), used only to render the static
     fallback still; the live page drives everything from the scroll-scrubbed flight value. */
  const state = { x: 0, y: 0, scale: 1, rotY: 0, rotX: 0, rotZ: 0, silver: 0, shield: 0, glow: 1, flight: 0, recede: 0, compose: null };
  const pointer = { x: 0, y: 0, tx: 0, ty: 0 };
  let ready = false, visible = true, paused = !!opts.paused, frame = 0, needsRender = true;
  let last = performance.now(), slowFrames = 0, sampled = 0;
  let flyClock = 0;              // advances only while motion runs (wing beats)
  let anchor = null;             // heart's hero position in world units (flight origin)

  function resize() {
    const w = canvas.clientWidth || 1, h = canvas.clientHeight || 1;
    renderer.setSize(w, h, false);
    camera.aspect = w / h;
    camera.updateProjectionMatrix();
    anchor = null;
    requestRender();
  }

  function halfHeight() { return Math.tan(MathUtils.degToRad(camera.fov / 2)) * camera.position.z; }

  /* Viewport-fraction position → world units on the z = 0 plane. */
  function place() {
    const halfH = halfHeight();
    root.position.set(state.x * 2 * halfH * camera.aspect, state.y * 2 * halfH, -0.9 * state.recede);
    root.scale.setScalar(state.scale);
    root.rotation.set(state.rotX, state.rotY, state.rotZ);
    shieldMat.opacity = 0.28 * state.shield;
    shield.scale.setScalar(1.25 - 0.18 * state.shield);
    shield.visible = state.shield > 0.01;
  }

  /* "lub-dub" envelope, period 1.15 s */
  function heartbeat(t) {
    const p = (t % 1.15) / 1.15;
    const bump = function (c, w) { const d = (p - c) / w; return Math.exp(-d * d); };
    return bump(0.08, 0.05) + 0.6 * bump(0.27, 0.05);
  }

  const tmpP = new Vector3(), tmpT = new Vector3(), tmpN = new Vector3(), tmpX = new Vector3();
  const toCam = new Vector3(0, 0.22, 1).normalize();
  const basis = new Matrix4(), roll = new Quaternion(), axisY = new Vector3(0, 1, 0);

  /* Place every butterfly for the current flight value; returns true if any is visible. */
  function fly() {
    if (!anchor) {
      /* the flight starts from where the heart rests in the opening viewport */
      anchor = new Vector3(0, -0.06 * 2 * halfHeight(), 0);
    }
    let any = false;
    flock.forEach(function (b, index) {
      const w = b.f.window;
      const u = state.compose ? state.compose[index] : MathUtils.clamp((state.flight - w[0]) / (w[1] - w[0]), 0, 1);
      const show = u > 0 && u < 1;
      b.group.visible = show;
      if (!show) { return; }
      any = true;
      const s = smooth(u);
      b.curve.getPointAt(s, tmpP);
      b.curve.getTangentAt(s, tmpT);
      /* gentle hover around the path */
      const t = flyClock + b.f.phase;
      tmpP.x += 0.012 * Math.sin(t * 0.9); tmpP.y += 0.016 * Math.sin(t * 1.3);
      b.group.position.copy(anchor).add(tmpP);
      /* body axis (local +y) along the flight direction, back (local +z) towards the viewer */
      tmpN.copy(toCam).addScaledVector(tmpT, -toCam.dot(tmpT)).normalize();
      tmpX.crossVectors(tmpT, tmpN).normalize();
      basis.makeBasis(tmpX, tmpT, tmpN);
      b.group.quaternion.setFromRotationMatrix(basis);
      roll.setFromAxisAngle(axisY, 0.22 * Math.sin(t * 0.7));
      b.group.quaternion.multiply(roll);
      /* wings: folded while emerging, then opening into a calm, natural beat */
      const open = smooth(MathUtils.clamp((u - 0.04) / 0.26, 0, 1));
      /* wing beats with slow glide phases; resting slightly raised when motion is paused */
      const glide = 0.55 + 0.45 * Math.sin(t * 0.45 + b.f.phase);
      const beatAngle = paused ? 0.3 : 0.5 * glide * Math.sin(t * b.f.rate) + 0.12;
      const angle = (1 - open) * 1.32 + open * beatAngle;
      b.wingL.rotation.y = -angle;
      b.wingR.rotation.y = angle;
      /* fade: emerge (also hidden by the heart itself), then dissolve at the end */
      const alpha = smooth(MathUtils.clamp(u / 0.1, 0, 1)) * (1 - smooth(MathUtils.clamp((u - 0.82) / 0.18, 0, 1)));
      b.wingMat.opacity = 0.95 * alpha;
      b.bodyMat.opacity = 0.9 * alpha;
      b.antennaMat.opacity = 0.7 * alpha;
    });
    return any;
  }

  function render(now) {
    frame = 0;
    if (!ready || !visible) { return; }
    const dt = now - last; last = now;
    if (!paused && dt > 0 && dt < 100) { flyClock += dt / 1000; }
    pointer.x += (pointer.tx - pointer.x) * 0.06;
    pointer.y += (pointer.ty - pointer.y) * 0.06;
    tilt.rotation.set(pointer.y * 0.12, pointer.x * 0.2, 0);
    const b = paused ? 0 : heartbeat(now / 1000);
    beat.scale.setScalar(1 + 0.016 * b);
    uniforms.pulse.value = b;
    const t = THEMES[themeName];
    vesselMat.emissiveIntensity = (t.vesselGlow * (0.55 + 0.6 * b)) * state.glow;
    const silver = state.silver;
    skinMat.color.copy(baseSkin).lerp(silverSkin, 0.6 * silver);
    skinMat.metalness = 0.02 + 0.5 * silver;
    skinMat.roughness = 0.42 - 0.16 * silver;
    uniforms.glowStrength.value = t.glowStrength * (1 - 0.7 * silver) * (1 - 0.5 * state.recede);
    place();
    fly();
    renderer.render(scene, camera);
    needsRender = false;
    /* adaptive resolution: if frames are consistently slow, drop to DPR 1 */
    if (dpr > 1 && dt > 0 && dt < 200) {
      sampled += 1; if (dt > 24) { slowFrames += 1; }
      if (sampled >= 90) {
        if (slowFrames > 45) { dpr = 1; renderer.setPixelRatio(1); resize(); }
        sampled = 0; slowFrames = 0;
      }
    }
    const pointerSettling = Math.abs(pointer.tx - pointer.x) + Math.abs(pointer.ty - pointer.y) > 0.002;
    if (!paused || pointerSettling || needsRender) { frame = requestAnimationFrame(render); }
  }

  function requestRender() {
    needsRender = true;
    if (!frame && ready && visible) { last = performance.now(); frame = requestAnimationFrame(render); }
  }

  const ro = new ResizeObserver(resize);
  ro.observe(canvas);
  const io = new IntersectionObserver(function (entries) {
    visible = entries[0].isIntersecting && document.visibilityState === "visible";
    if (visible) { requestRender(); } else if (frame) { cancelAnimationFrame(frame); frame = 0; }
  });
  io.observe(canvas);
  function onVisibility() {
    visible = document.visibilityState === "visible";
    if (visible) { requestRender(); } else if (frame) { cancelAnimationFrame(frame); frame = 0; }
  }
  document.addEventListener("visibilitychange", onVisibility);

  applyTheme(opts.theme || "dark");
  resize();

  const ready$ = fetch(opts.model, { credentials: "same-origin" })
    .then(function (r) { if (!r.ok) { throw new Error("model " + r.status); } return r.arrayBuffer(); })
    .then(function (buf) {
      const g = parseGlb(buf);
      const heart = new Group();
      if (g.body) {
        /* 1: depth only — the outer skin occludes everything behind it (vessels on the
           far side, butterflies still behind the heart) */
        const depth = new Mesh(g.body, depthMat); depth.renderOrder = 1; heart.add(depth);
        /* 2: the single translucent skin, shaded once per pixel */
        const skin = new Mesh(g.body, skinMat); skin.renderOrder = 2; heart.add(skin);
      }
      /* 3: coronaries in relief on the skin (depth-tested against the pre-pass) */
      if (g.vessels) { const m = new Mesh(g.vessels, vesselMat); m.renderOrder = 3; heart.add(m); }
      /* anatomical orientation: apex down-left, slight forward tilt */
      heart.rotation.set(0.12, 0.85, -0.28);
      heart.scale.setScalar(1.08);
      beat.add(heart);
      ready = true;
      canvas.classList.add("is-ready");
      requestRender();
    });

  return {
    ready: ready$,
    setState: function (s) { Object.assign(state, s); requestRender(); },
    setTheme: applyTheme,
    setPointer: function (x, y) { pointer.tx = x; pointer.ty = y; requestRender(); },
    setPaused: function (p) { paused = !!p; requestRender(); },
    dispose: function () {
      ro.disconnect(); io.disconnect(); document.removeEventListener("visibilitychange", onVisibility);
      if (frame) { cancelAnimationFrame(frame); }
      renderer.dispose();
    },
  };
}
