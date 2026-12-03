/* Shared stylised anatomical 3D model for AURA (three.js r169, vendored).
   Used by the intake twin (twin.js) and the body-systems explorer (explorer.js).

   Every visual mesh carries userData:
     kind    skin | outline | muscle | bone | organ | vessel | nerve
     partId  id from app/clinical/anatomy.py (null for skin/outline)
     system  skeletal | muscular | cardiovascular | respiratory | nervous | digestive | urinary
     region  SNOMED CT region id used by the intake form (terminology.BODY_REGIONS)
     side    "left" | "right" | null (patient's side; the patient faces +z, so RIGHT is -x)

   Geometry is procedural (lathes, ellipsoids, tubes): no model files are downloaded.
   Orientation only: the model is not anatomically exact. */

export function buildAnatomy(THREE, options) {
  options = options || {};
  const body = new THREE.Group();
  const visual = { skin: [], outline: [], muscle: [], bone: [], organ: [], vessel: [], nerve: [] };
  const parts = new Map();        // partId -> [meshes]
  const proxies = [];             // invisible surface-region volumes (intake twin)
  const organParts = [];          // organs that map to a SNOMED region (intake twin picking)

  /* ---------------- materials ---------------- */
  function fibreTexture() {
    const c = document.createElement("canvas");
    c.width = 64;
    c.height = 256;
    const g = c.getContext("2d");
    g.fillStyle = "#b4232f";
    g.fillRect(0, 0, 64, 256);
    for (let x = 0; x < 64; x += 4) {
      g.fillStyle = x % 8 === 0 ? "rgba(255,170,170,0.35)" : "rgba(80,0,10,0.35)";
      g.fillRect(x, 0, 2, 256);
    }
    const tex = new THREE.CanvasTexture(c);
    tex.wrapS = tex.wrapT = THREE.RepeatWrapping;
    tex.colorSpace = THREE.SRGBColorSpace;
    return tex;
  }
  const FIBRES = fibreTexture();

  function material(kind, color) {
    switch (kind) {
      case "skin":
        return new THREE.MeshStandardMaterial({ color: 0x9ee9f5, emissive: 0x0e7490, emissiveIntensity: 0.35, roughness: 0.35, metalness: 0.05, transparent: true, depthWrite: false });
      case "outline":
        return new THREE.MeshBasicMaterial({ color: 0x22d3ee, side: THREE.BackSide, transparent: true, depthWrite: false });
      case "muscle":
        return new THREE.MeshStandardMaterial({ color: 0xffffff, map: FIBRES, emissive: 0x7f1d1d, emissiveIntensity: 0.25, roughness: 0.55, metalness: 0, transparent: true });
      case "bone":
        return new THREE.MeshStandardMaterial({ color: 0xf1f5f9, emissive: 0x64748b, emissiveIntensity: 0.2, roughness: 0.6, transparent: true });
      case "vessel":
        return new THREE.MeshStandardMaterial({ color, emissive: color, emissiveIntensity: 0.35, roughness: 0.4, transparent: true });
      case "nerve":
        return new THREE.MeshStandardMaterial({ color: 0xfacc15, emissive: 0xca8a04, emissiveIntensity: 0.5, roughness: 0.4, transparent: true });
      default:
        return new THREE.MeshStandardMaterial({ color, emissive: color, emissiveIntensity: 0.2, roughness: 0.45, metalness: 0.05, transparent: true });
    }
  }
  const ORDER = { organ: 1, nerve: 2, vessel: 2, bone: 3, muscle: 4, skin: 5, outline: 0 };

  /* ---------------- helpers ---------------- */
  const unitSphere = new THREE.SphereGeometry(1, 28, 20);
  function lathe(profile, segments) {
    const pts = profile.map(([r, y]) => new THREE.Vector2(Math.max(r, 0.0005), y));
    return new THREE.LatheGeometry(pts, segments || 40);
  }
  function tube(points, radius) {
    const curve = new THREE.CatmullRomCurve3(points.map((p) => new THREE.Vector3(p[0], p[1], p[2])));
    return new THREE.TubeGeometry(curve, Math.max(12, points.length * 10), radius, 10, false);
  }

  function add(kind, parent, geometry, opts) {
    opts = opts || {};
    const mesh = new THREE.Mesh(geometry, material(kind, opts.color));
    if (opts.pos) { mesh.position.set(opts.pos[0], opts.pos[1], opts.pos[2]); }
    if (opts.scale) { mesh.scale.set(opts.scale[0], opts.scale[1], opts.scale[2]); }
    if (opts.rot) { mesh.rotation.set(opts.rot[0], opts.rot[1], opts.rot[2]); }
    mesh.userData = {
      kind, partId: opts.part || null, system: opts.system || null, region: opts.region || null, side: opts.side || null,
      baseColor: mesh.material.color.getHex(),
      baseEmissive: mesh.material.emissive ? mesh.material.emissive.getHex() : 0,
      baseIntensity: mesh.material.emissiveIntensity || 0,
    };
    mesh.renderOrder = ORDER[kind];
    if (kind === "skin" || kind === "outline") { mesh.raycast = () => {}; }
    parent.add(mesh);
    visual[kind].push(mesh);
    if (opts.part) {
      if (!parts.has(opts.part)) { parts.set(opts.part, []); }
      parts.get(opts.part).push(mesh);
    }
    if (kind === "organ" && opts.region) { organParts.push(mesh); }
    if (kind === "skin") {   // neon silhouette: slightly larger back-face shell
      const outline = new THREE.Mesh(geometry, material("outline"));
      outline.position.copy(mesh.position);
      outline.rotation.copy(mesh.rotation);
      outline.scale.copy(mesh.scale).multiplyScalar(1.035);
      outline.userData = { kind: "outline" };
      outline.renderOrder = 0;
      outline.raycast = () => {};
      parent.add(outline);
      visual.outline.push(outline);
    }
    return mesh;
  }

  function muscle(parent, part, region, side, pos, scale, rot) {
    const m = add("muscle", parent, unitSphere, { part, system: "muscular", region, side, pos, scale, rot });
    // Facing direction (front/back/side), used to dim muscles on the far side of the body.
    const len = Math.hypot(pos[0], pos[2]);
    m.userData.facing = len > 0.015 ? [pos[0] / len, pos[2] / len] : null;
    return m;
  }

  /* ---------------- skin: head, neck, torso ---------------- */
  add("skin", body, lathe([[0, 1.535], [0.04, 1.54], [0.064, 1.565], [0.08, 1.6], [0.092, 1.64], [0.098, 1.68], [0.094, 1.72], [0.075, 1.755], [0.04, 1.775], [0, 1.78]]), { scale: [0.92, 1, 1.08] });
  add("skin", body, lathe([[0.05, 1.44], [0.047, 1.49], [0.05, 1.555]], 28), { scale: [1, 1, 0.95] });
  add("skin", body, lathe([
    [0, 0.78], [0.12, 0.79], [0.163, 0.84], [0.168, 0.9], [0.152, 0.97], [0.138, 1.03], [0.146, 1.1],
    [0.163, 1.18], [0.176, 1.26], [0.18, 1.33], [0.172, 1.39], [0.145, 1.44], [0.085, 1.47], [0.055, 1.49], [0, 1.495],
  ], 48), { scale: [1, 1, 0.62] });

  /* ---------------- torso muscles ---------------- */
  [-1, 1].forEach((s) => {
    const side = s < 0 ? "right" : "left";
    muscle(body, "pectoralis", "chest", side, [0.072 * s, 1.31, 0.088], [0.078, 0.056, 0.032], [0, 0, -0.18 * s]);
    muscle(body, "obliques", "abdomen", side, [0.112 * s, 1.06, 0.052], [0.034, 0.085, 0.03], [0, 0.4 * s, 0.12 * s]);
    muscle(body, "trapezius", "neck", side, [0.078 * s, 1.455, -0.012], [0.072, 0.03, 0.045], [0, 0, 0.35 * s]);
    muscle(body, "latissimus", "back", side, [0.1 * s, 1.22, -0.075], [0.065, 0.13, 0.028], [0, -0.3 * s, 0.15 * s]);
    muscle(body, "sternocleidomastoid", "neck", side, [0.025 * s, 1.5, 0.03], [0.012, 0.05, 0.012], [0.3, 0, -0.35 * s]);
    muscle(body, "gluteus", "pelvis", side, [0.075 * s, 0.84, -0.075], [0.075, 0.07, 0.05]);
    [1.165, 1.095, 1.025].forEach((y) => muscle(body, "rectus_abdominis", "abdomen", null, [0.031 * s, y, 0.082], [0.026, 0.03, 0.016]));
  });
  muscle(body, "erector_spinae", "back", null, [0, 1.12, -0.085], [0.03, 0.2, 0.02]);

  /* ---------------- limbs (groups hang from joints) ---------------- */
  function arm(s) {
    const side = s < 0 ? "right" : "left";
    const upper = new THREE.Group();
    upper.position.set(0.2 * s, 1.41, 0);
    upper.rotation.z = 0.1 * s;
    body.add(upper);
    add("skin", upper, lathe([[0.04, -0.3], [0.046, -0.25], [0.054, -0.17], [0.058, -0.1], [0.061, -0.04], [0.05, 0.02], [0, 0.04]], 32));
    add("bone", upper, new THREE.CylinderGeometry(0.013, 0.016, 0.28, 12), { part: "humerus", system: "skeletal", region: "upper_arm", side, pos: [0, -0.15, 0] });
    muscle(upper, "deltoid", "shoulder", side, [0.01 * s, -0.02, 0], [0.066, 0.075, 0.064]);
    muscle(upper, "biceps", "upper_arm", side, [0, -0.15, 0.028], [0.033, 0.08, 0.03]);
    muscle(upper, "triceps", "upper_arm", side, [0, -0.14, -0.03], [0.034, 0.085, 0.03]);

    const fore = new THREE.Group();
    fore.position.set(0, -0.3, 0);
    fore.rotation.x = -0.12;
    upper.add(fore);
    add("skin", fore, lathe([[0.026, -0.26], [0.03, -0.22], [0.04, -0.14], [0.046, -0.07], [0.043, 0]], 32));
    add("bone", fore, new THREE.CylinderGeometry(0.008, 0.01, 0.25, 10), { part: "radius_ulna", system: "skeletal", region: "forearm", side, pos: [0.012 * s, -0.13, 0.004] });
    add("bone", fore, new THREE.CylinderGeometry(0.009, 0.008, 0.25, 10), { part: "radius_ulna", system: "skeletal", region: "forearm", side, pos: [-0.012 * s, -0.13, -0.004] });
    muscle(fore, "forearm_muscles", "forearm", side, [0.012 * s, -0.08, 0.016], [0.03, 0.085, 0.028]);
    muscle(fore, "forearm_muscles", "forearm", side, [-0.01 * s, -0.1, -0.01], [0.028, 0.09, 0.027]);
    add("skin", fore, unitSphere, { pos: [0, -0.325, 0.005], scale: [0.038, 0.062, 0.02] });
    add("skin", fore, unitSphere, { pos: [-0.03 * s, -0.3, 0.012], scale: [0.012, 0.03, 0.012], rot: [0, 0, -0.5 * s] });
  }

  function leg(s) {
    const side = s < 0 ? "right" : "left";
    const thigh = new THREE.Group();
    thigh.position.set(0.095 * s, 0.84, 0);
    thigh.rotation.z = 0.02 * s;
    body.add(thigh);
    add("skin", thigh, lathe([[0.052, -0.42], [0.06, -0.36], [0.075, -0.25], [0.085, -0.14], [0.088, -0.06], [0.08, 0], [0, 0.03]], 36));
    add("bone", thigh, new THREE.CylinderGeometry(0.017, 0.02, 0.4, 12), { part: "femur", system: "skeletal", region: "thigh", side, pos: [0, -0.21, 0] });
    muscle(thigh, "quadriceps", "thigh", side, [0, -0.2, 0.05], [0.038, 0.13, 0.035]);
    muscle(thigh, "quadriceps", "thigh", side, [0.048 * s, -0.22, 0.018], [0.034, 0.12, 0.042]);
    muscle(thigh, "quadriceps", "knee", side, [-0.038 * s, -0.34, 0.032], [0.034, 0.055, 0.032]);
    muscle(thigh, "hamstrings", "thigh", side, [0, -0.2, -0.048], [0.05, 0.13, 0.034]);

    const shin = new THREE.Group();
    shin.position.set(0, -0.42, 0);
    thigh.add(shin);
    add("skin", shin, lathe([[0.028, -0.38], [0.032, -0.34], [0.045, -0.24], [0.056, -0.13], [0.05, -0.04], [0.047, 0.02]], 32));
    add("bone", shin, new THREE.CylinderGeometry(0.012, 0.016, 0.36, 10), { part: "tibia_fibula", system: "skeletal", region: "lower_leg", side, pos: [-0.006 * s, -0.19, 0.01] });
    add("bone", shin, new THREE.CylinderGeometry(0.006, 0.007, 0.35, 8), { part: "tibia_fibula", system: "skeletal", region: "lower_leg", side, pos: [0.022 * s, -0.19, -0.006] });
    muscle(shin, "gastrocnemius", "lower_leg", side, [0.014 * s, -0.12, -0.034], [0.026, 0.09, 0.034]);
    muscle(shin, "gastrocnemius", "lower_leg", side, [-0.014 * s, -0.11, -0.034], [0.028, 0.095, 0.035]);
    muscle(shin, "tibialis_anterior", "lower_leg", side, [0.016 * s, -0.17, 0.03], [0.018, 0.11, 0.018]);
    add("skin", shin, unitSphere, { pos: [0, -0.405, 0.045], scale: [0.042, 0.028, 0.105] });
  }
  [-1, 1].forEach((s) => { arm(s); leg(s); });

  /* ---------------- skeleton (axial) ---------------- */
  add("bone", body, lathe([[0, 1.55], [0.05, 1.56], [0.07, 1.6], [0.084, 1.65], [0.088, 1.69], [0.082, 1.73], [0.06, 1.76], [0, 1.77]], 32), { part: "skull", system: "skeletal", region: "head", scale: [0.9, 1, 1.05] });
  for (let i = 0; i < 7; i++) {
    add("bone", body, new THREE.TorusGeometry(0.14 - i * 0.003, 0.004, 8, 48), { part: "ribcage", system: "skeletal", region: "chest", pos: [0, 1.38 - i * 0.04, -0.005], scale: [1, 0.62, 1], rot: [Math.PI / 2, 0, 0] });
  }
  add("bone", body, new THREE.CylinderGeometry(0.012, 0.014, 0.62, 12), { part: "spine", system: "skeletal", region: "back", pos: [0, 1.17, -0.075] });
  for (let i = 0; i < 14; i++) {
    add("bone", body, new THREE.CylinderGeometry(0.018, 0.018, 0.016, 10), { part: "spine", system: "skeletal", region: "back", pos: [0, 0.9 + i * 0.042, -0.075] });
  }
  add("bone", body, new THREE.BoxGeometry(0.02, 0.17, 0.01), { part: "sternum", system: "skeletal", region: "chest", pos: [0, 1.3, 0.075] });
  add("bone", body, new THREE.TorusGeometry(0.11, 0.016, 10, 40), { part: "pelvis_bone", system: "skeletal", region: "pelvis", pos: [0, 0.87, 0], scale: [1, 0.65, 1], rot: [Math.PI / 2.3, 0, 0] });
  [-1, 1].forEach((s) => add("bone", body, new THREE.CylinderGeometry(0.006, 0.006, 0.15, 8), { part: "clavicle", system: "skeletal", region: "shoulder", side: s < 0 ? "right" : "left", pos: [0.08 * s, 1.43, 0.04], rot: [0, 0, Math.PI / 2 - 0.15 * s] }));

  /* ---------------- organs ---------------- */
  add("organ", body, unitSphere, { part: "brain", system: "nervous", region: "brain", pos: [0, 1.675, 0], scale: [0.075, 0.06, 0.084], color: 0xd8b4fe });
  add("organ", body, unitSphere, { part: "heart", system: "cardiovascular", region: "heart", pos: [0.03, 1.25, 0.035], scale: [0.05, 0.06, 0.045], rot: [0, 0, -0.4], color: 0xf43f5e });
  add("organ", body, unitSphere, { part: "lungs", system: "respiratory", region: "lung", side: "right", pos: [-0.075, 1.29, 0], scale: [0.065, 0.11, 0.06], color: 0xfda4af });
  add("organ", body, unitSphere, { part: "lungs", system: "respiratory", region: "lung", side: "left", pos: [0.08, 1.29, 0], scale: [0.058, 0.105, 0.06], color: 0xfda4af });
  add("organ", body, unitSphere, { part: "liver", system: "digestive", region: "liver", pos: [-0.055, 1.12, 0.03], scale: [0.1, 0.045, 0.06], rot: [0, 0, 0.15], color: 0x9a3412 });
  add("organ", body, unitSphere, { part: "stomach", system: "digestive", region: "stomach", pos: [0.065, 1.1, 0.035], scale: [0.055, 0.042, 0.04], rot: [0, 0, -0.4], color: 0xfbbf24 });
  add("organ", body, unitSphere, { part: "kidneys", system: "urinary", region: "kidney", side: "right", pos: [-0.07, 1.05, -0.05], scale: [0.027, 0.045, 0.024], color: 0xbe185d });
  add("organ", body, unitSphere, { part: "kidneys", system: "urinary", region: "kidney", side: "left", pos: [0.07, 1.05, -0.05], scale: [0.027, 0.045, 0.024], color: 0xbe185d });
  add("organ", body, new THREE.CapsuleGeometry(0.01, 0.035, 6, 10), { part: "appendix", system: "digestive", region: "appendix", pos: [-0.075, 0.905, 0.045], rot: [0, 0, 0.5], color: 0x34d399 });
  add("organ", body, new THREE.TorusKnotGeometry(0.05, 0.014, 96, 10, 2, 5), { part: "intestines", system: "digestive", pos: [0, 0.98, 0.035], scale: [1.1, 0.7, 0.45], color: 0xf9a8d4 });
  add("organ", body, unitSphere, { part: "bladder", system: "urinary", pos: [0, 0.86, 0.05], scale: [0.035, 0.03, 0.03], color: 0xfde68a });

  /* ---------------- airways, gut and urinary tubes ---------------- */
  add("organ", body, tube([[0, 1.5, 0.025], [0, 1.42, 0.03], [0, 1.36, 0.025]], 0.011), { part: "trachea", system: "respiratory", color: 0xfbcfe8 });
  [-1, 1].forEach((s) => add("organ", body, tube([[0, 1.36, 0.025], [0.03 * s, 1.33, 0.015], [0.06 * s, 1.31, 0.005]], 0.007), { part: "trachea", system: "respiratory", color: 0xfbcfe8 }));
  add("organ", body, tube([[0, 1.52, -0.005], [0, 1.4, -0.03], [0.01, 1.25, -0.035], [0.045, 1.13, 0.02]], 0.008), { part: "esophagus", system: "digestive", color: 0xfdba74 });
  [-1, 1].forEach((s) => add("organ", body, tube([[0.07 * s, 1.02, -0.05], [0.055 * s, 0.95, -0.03], [0.03 * s, 0.88, 0.03], [0.012 * s, 0.865, 0.045]], 0.004), { part: "ureters", system: "urinary", side: s < 0 ? "right" : "left", color: 0xd8b4fe }));

  /* ---------------- vessels ---------------- */
  const ARTERY = 0xef4444;
  const VEIN = 0x3b82f6;
  add("vessel", body, tube([[0.02, 1.27, 0.03], [0.01, 1.36, 0.035], [-0.015, 1.385, 0.005], [-0.012, 1.33, -0.045], [-0.008, 1.12, -0.05], [-0.005, 0.95, -0.045]], 0.011), { part: "aorta", system: "cardiovascular", color: ARTERY });
  add("vessel", body, tube([[-0.03, 1.24, 0.0], [-0.033, 1.33, 0.0], [-0.035, 1.43, 0.0]], 0.01), { part: "vena_cava", system: "cardiovascular", color: VEIN });
  add("vessel", body, tube([[-0.03, 1.2, -0.02], [-0.032, 1.05, -0.035], [-0.03, 0.93, -0.035]], 0.011), { part: "vena_cava", system: "cardiovascular", color: VEIN });
  [-1, 1].forEach((s) => {
    const side = s < 0 ? "right" : "left";
    add("vessel", body, tube([[0.012 * s, 1.38, 0.01], [0.028 * s, 1.46, 0.02], [0.034 * s, 1.55, 0.015], [0.036 * s, 1.62, 0.0]], 0.006), { part: "carotid", system: "cardiovascular", side, color: ARTERY });
    add("vessel", body, tube([[0.02 * s, 1.385, 0.0], [0.12 * s, 1.425, 0.0], [0.2 * s, 1.39, 0.012], [0.22 * s, 1.22, 0.02], [0.235 * s, 1.1, 0.03], [0.25 * s, 0.97, 0.04], [0.258 * s, 0.86, 0.045]], 0.0055), { part: "arm_arteries", system: "cardiovascular", side, color: ARTERY });
    add("vessel", body, tube([[-0.005, 0.95, -0.045], [0.05 * s, 0.88, 0.0], [0.09 * s, 0.8, 0.035], [0.1 * s, 0.62, 0.04], [0.1 * s, 0.45, 0.0], [0.1 * s, 0.25, -0.01], [0.1 * s, 0.08, 0.0]], 0.007), { part: "femoral", system: "cardiovascular", side, color: ARTERY });
  });

  /* ---------------- nerves ---------------- */
  add("nerve", body, tube([[0, 1.6, -0.02], [0, 1.47, -0.074], [0, 1.2, -0.076], [0, 0.95, -0.075]], 0.006), { part: "spinal_cord", system: "nervous" });
  [-1, 1].forEach((s) => {
    const side = s < 0 ? "right" : "left";
    add("nerve", body, tube([[0.02 * s, 1.45, -0.06], [0.12 * s, 1.43, -0.02], [0.2 * s, 1.38, -0.012], [0.22 * s, 1.2, -0.012], [0.24 * s, 1.03, 0.0], [0.26 * s, 0.85, 0.03]], 0.004), { part: "arm_nerves", system: "nervous", side });
    add("nerve", body, tube([[0.02 * s, 0.93, -0.07], [0.07 * s, 0.84, -0.07], [0.1 * s, 0.68, -0.055], [0.1 * s, 0.45, -0.04], [0.1 * s, 0.22, -0.025], [0.1 * s, 0.06, -0.01]], 0.005), { part: "sciatic", system: "nervous", side });
  });

  /* ---------------- invisible region volumes (intake twin logic) ---------------- */
  if (options.withProxies) {
    const S = (r) => new THREE.SphereGeometry(r, 24, 18);
    const C = (r, len) => new THREE.CapsuleGeometry(r, len, 8, 16);
    const proxy = (region, side, geometry, pos, opts) => {
      opts = opts || {};
      const mesh = new THREE.Mesh(geometry, new THREE.MeshBasicMaterial({ color: 0xffffff, transparent: true, opacity: 0, depthWrite: false, blending: THREE.AdditiveBlending }));
      mesh.position.set(pos[0], pos[1], pos[2]);
      if (opts.scale) { mesh.scale.set(opts.scale[0], opts.scale[1], opts.scale[2]); }
      if (opts.rotZ) { mesh.rotation.z = opts.rotZ; }
      mesh.userData = { kind: "proxy", region, side };
      mesh.renderOrder = 6;
      body.add(mesh);
      proxies.push(mesh);
    };
    proxy("head", null, S(0.112), [0, 1.66, 0], { scale: [0.95, 1.12, 1.1] });
    proxy("neck", null, new THREE.CylinderGeometry(0.058, 0.066, 0.11, 20), [0, 1.49, 0]);
    proxy("chest", null, C(0.17, 0.12), [0, 1.3, 0.01], { scale: [1.12, 1, 0.66] });
    proxy("back", null, new THREE.BoxGeometry(0.3, 0.44, 0.03), [0, 1.17, -0.1]);
    proxy("abdomen", null, C(0.15, 0.06), [0, 1.04, 0.01], { scale: [1.05, 1, 0.66] });
    proxy("pelvis", null, S(0.17), [0, 0.86, 0], { scale: [1.08, 0.55, 0.72] });
    [-1, 1].forEach((s) => {
      const side = s < 0 ? "right" : "left";
      proxy("shoulder", side, S(0.072), [0.205 * s, 1.4, 0]);
      proxy("upper_arm", side, C(0.06, 0.16), [0.215 * s, 1.25, 0], { rotZ: 0.1 * s });
      proxy("forearm", side, C(0.05, 0.17), [0.245 * s, 0.98, 0.02], { rotZ: 0.1 * s });
      proxy("wrist", side, S(0.038), [0.258 * s, 0.85, 0.035]);
      proxy("hand", side, S(0.05), [0.265 * s, 0.77, 0.04], { scale: [0.85, 1.35, 0.55] });
      proxy("hip", side, S(0.08), [0.1 * s, 0.83, 0]);
      proxy("thigh", side, C(0.09, 0.22), [0.1 * s, 0.62, 0]);
      proxy("knee", side, S(0.066), [0.1 * s, 0.42, 0.01]);
      proxy("lower_leg", side, C(0.062, 0.22), [0.1 * s, 0.23, 0]);
      proxy("ankle", side, S(0.044), [0.1 * s, 0.05, 0]);
      proxy("foot", side, S(0.05), [0.1 * s, 0.025, 0.05], { scale: [0.95, 0.6, 2.2] });
    });
  }

  return { body, visual, parts, proxies, organParts };
}

/* Shared scene helpers: lights, floor grid and halo. */
export function addStage(THREE, scene) {
  scene.add(new THREE.HemisphereLight(0xffffff, 0x1e293b, 0.75));
  const key = new THREE.DirectionalLight(0xfff5f0, 1.9);
  key.position.set(1.2, 2.4, 2.4);
  scene.add(key);
  const fill = new THREE.DirectionalLight(0x93c5fd, 0.6);
  fill.position.set(-2, 1, 2);
  scene.add(fill);
  const rimCyan = new THREE.DirectionalLight(0x22d3ee, 2.4);
  rimCyan.position.set(-2, 1.6, -1.5);
  scene.add(rimCyan);
  const rimPink = new THREE.DirectionalLight(0xe879f9, 1.8);
  rimPink.position.set(2, 0.8, -1.8);
  scene.add(rimPink);
  const grid = new THREE.GridHelper(3.2, 24, 0x22d3ee, 0x0e3a46);
  grid.material.transparent = true;
  grid.material.opacity = 0.3;
  scene.add(grid);
  const halo = new THREE.Mesh(
    new THREE.RingGeometry(0.3, 0.315, 64),
    new THREE.MeshBasicMaterial({ color: 0x22d3ee, transparent: true, opacity: 0.6, side: THREE.DoubleSide })
  );
  halo.rotation.x = -Math.PI / 2;
  halo.position.y = 0.002;
  scene.add(halo);
  return { halo };
}
