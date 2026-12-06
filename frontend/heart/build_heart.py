"""Build AURA's heart GLB from BodyParts3D (CC BY 4.0) OBJ elements.

Groups:  body    = one closed, smooth outer surface re-meshed from the union of the chamber
                   walls and the clipped great vessels (voxel envelope, marching cubes)
         vessels = coronary arteries (fragments and deeply buried segments removed)
         (valves and papillary muscles are read only to locate the heart; not shipped)
Output:  GLB with two meshes (POSITION int16-normalised (KHR_mesh_quantization, node scale), NORMAL int8-normalised, uint16/uint32 indices).
Usage:   python build_heart.py <bp3d_dir> <out.glb> [target_tris_body]
Needs:   numpy, scipy, scikit-image, fast-simplification (build-time only)
"""
import json, math, os, struct, sys
from collections import defaultdict

import numpy as np

BP = sys.argv[1]
OUT = sys.argv[2]
TARGET_BODY = int(sys.argv[3]) if len(sys.argv) > 3 else 40000

CONCEPTS = {
    "FMA7088": "heart",
    # chambers: never clipped
    "FMA7096": "chambers", "FMA7097": "chambers", "FMA7098": "chambers", "FMA7101": "chambers",
    # great vessels: clipped to the heart region
    "FMA3736": "great", "FMA3768": "great", "FMA8612": "great", "FMA4720": "great", "FMA10951": "great",
    "FMA50872": "great", "FMA50873": "great", "FMA49911": "great", "FMA49913": "great", "FMA49914": "great",
    "FMA49916": "great",
}
names = json.load(open(os.path.join(BP, "heart_names.json")))


def group_for(fj, concept_group):
    if concept_group != "heart":
        return concept_group
    n = names.get(fj, "")
    if "coronary" in n or "vascular tree" in n or "arterial tree" in n:
        return "vessels"
    if "material anatomical entity" in n and "immaterial" not in n:
        return "body"
    if "immaterial" in n:
        return None  # cavities
    return "inner"


elements = defaultdict(set)
for line in open(os.path.join(BP, "partof_element_parts.txt"), encoding="utf-8"):
    c = line.rstrip("\n").split("\t")
    if len(c) >= 3 and c[0] in CONCEPTS:
        g = group_for(c[2], CONCEPTS[c[0]])
        if g == "great":
            g = "great:" + c[0]          # clipped per vessel below
        if g:
            elements[g].add(c[2])

import zipfile
z = zipfile.ZipFile(os.path.join(BP, "partof.zip"))
index = {os.path.splitext(os.path.basename(n))[0]: n for n in z.namelist() if n.endswith(".obj")}


def read_obj(fj):
    v, f = [], []
    for line in z.read(index[fj]).decode("utf-8", "replace").splitlines():
        if line.startswith("v "):
            v.append([float(x) for x in line.split()[1:4]])
        elif line.startswith("f "):
            idx = [int(p.split("/")[0]) for p in line.split()[1:]]
            for k in range(1, len(idx) - 1):
                f.append([idx[0] - 1, idx[k] - 1, idx[k + 1] - 1])
    return np.array(v, dtype=np.float64), np.array(f, dtype=np.int64)


groups = {}
for g, ids in elements.items():
    vs, fs, off = [], [], 0
    for fj in sorted(ids):
        if fj not in index:
            print("missing", fj); continue
        v, f = read_obj(fj)
        vs.append(v); fs.append(f + off); off += len(v)
    groups[g] = (np.concatenate(vs), np.concatenate(fs))
    print(g, len(ids), "elements", len(groups[g][0]), "verts", len(groups[g][1]), "tris")

# BodyParts3D: x = right→left, y = front→back, z = up (mm).
# Spatial clip around the heart core (coronary tree + valves): a box with a margin for the
# chamber walls, plus a narrow column above it for the aortic arch and great vessels. This
# removes the pulmonary and systemic vascular trees that the vessel concepts extend into.
core = np.concatenate([groups["vessels"][0], groups["inner"][0]])
cmin, cmax = core.min(0), core.max(0)
centre_core = (cmin + cmax) / 2
MARGIN = float(os.environ.get("AURA_HEART_MARGIN", "22"))
ARCH = float(os.environ.get("AURA_HEART_ARCH", "70"))
COLUMN = float(os.environ.get("AURA_HEART_COLUMN", "42"))


def inside(p):
    x, y, z = p[..., 0], p[..., 1], p[..., 2]
    in_box = ((x >= cmin[0] - MARGIN) & (x <= cmax[0] + MARGIN) & (y >= cmin[1] - MARGIN)
              & (y <= cmax[1] + MARGIN) & (z >= cmin[2] - MARGIN) & (z <= cmax[2] + MARGIN * 0.6))
    in_col = ((np.abs(x - centre_core[0]) <= COLUMN) & (np.abs(y - centre_core[1]) <= COLUMN)
              & (z > cmax[2]) & (z <= cmax[2] + ARCH))
    return in_box | in_col


def clip(v, f):
    tri = v[f]
    keep = inside(tri).all(axis=1)
    f = f[keep]
    used = np.unique(f)
    remap = -np.ones(len(v), dtype=np.int64); remap[used] = np.arange(len(used))
    return v[used], remap[f]


# Each great vessel is also limited to a reach (mm) from the chamber walls: the aorta,
# pulmonary trunk and superior vena cava keep sculptural stumps; the pulmonary arteries and
# veins and the inferior vena cava are omitted by default (their short, irregular stumps read
# as broken fragments at this scale).
from scipy.spatial import cKDTree
REACH = {"FMA3736": 70, "FMA3768": 70, "FMA8612": 34, "FMA4720": 30}
DEFAULT_REACH = float(os.environ.get("AURA_HEART_REACH", "0"))   # 0 = omit
chamber_tree = cKDTree(groups["chambers"][0])
vs, fs, off = [], [], 0
for key in sorted(k for k in groups if k.startswith("great:")):
    v_, f_ = clip(*groups.pop(key))
    reach = REACH.get(key.split(":", 1)[1], DEFAULT_REACH)
    if reach <= 0:
        continue
    near = chamber_tree.query(v_)[0] <= reach
    f_ = f_[near[f_].all(axis=1)]
    vs.append(v_); fs.append(f_ + off); off += len(v_)
groups["great"] = (np.concatenate(vs), np.concatenate(fs))
print("clipped great", len(groups["great"][0]), len(groups["great"][1]))
# merge chambers + clipped great vessels (+ wall elements of the heart concept) into the body
parts = [groups.pop("chambers"), groups.pop("great")] + ([groups.pop("body")] if "body" in groups else [])
vs, fs, off = [], [], 0
for v_, f_ in parts:
    vs.append(v_); fs.append(f_ + off); off += len(v_)
groups["body"] = (np.concatenate(vs), np.concatenate(fs))

def components(v, f):
    """Label faces by connected component (vertices welded at 0.01 mm)."""
    key = np.round(v * 100).astype(np.int64)
    _, weld = np.unique(key, axis=0, return_inverse=True)
    weld = weld.ravel()
    parent = np.arange(weld.max() + 1)

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]; i = parent[i]
        return i
    for a_, b_, c_ in weld[f]:
        ra, rb, rc = find(a_), find(b_), find(c_)
        parent[rb] = ra; parent[find(rc)] = ra
    return np.array([find(i) for i in weld[f[:, 0]]])


def drop_small(v, f, min_tris):
    lab = components(v, f)
    ids, counts = np.unique(lab, return_counts=True)
    big = set(ids[counts >= min_tris])
    keep = np.array([l in big for l in lab])
    f = f[keep]
    used = np.unique(f)
    remap = -np.ones(len(v), dtype=np.int64); remap[used] = np.arange(len(used))
    return v[used], remap[f]


import fast_simplification
from scipy import ndimage, sparse
from skimage import measure

# ---------------------------------------------------------------------------------------
# Body = one closed outer surface (revision 3, 6 Dec 2026).
# The merged chamber and vessel elements overlap, share coincident walls (e.g. the septum
# belongs to both ventricles) and contain the valves; rendered as transparent glass this
# showed every internal layer and z-fighting seams ("shattered glass"). Instead, the union
# is voxelised, filled and re-surfaced as a single watertight, smooth envelope.
# ---------------------------------------------------------------------------------------
VOX = float(os.environ.get("AURA_HEART_VOXEL", "0.7"))      # mm
SMOOTH = float(os.environ.get("AURA_HEART_SIGMA", "1.1"))    # voxels
rng = np.random.default_rng(7)                               # deterministic sampling


def sample_surface(v, f, spacing):
    """Points covering every triangle at < spacing (vertices + area-weighted samples)."""
    a, b, c = v[f[:, 0]], v[f[:, 1]], v[f[:, 2]]
    area = 0.5 * np.linalg.norm(np.cross(b - a, c - a), axis=1)
    n = np.maximum(1, np.ceil(area / (spacing * spacing) * 2)).astype(np.int64)
    rep = np.repeat(np.arange(len(f)), n)
    r1, r2 = rng.random(len(rep)), rng.random(len(rep))
    s = np.sqrt(r1)
    pts = (1 - s)[:, None] * a[rep] + (s * (1 - r2))[:, None] * b[rep] + (s * r2)[:, None] * c[rep]
    return np.concatenate([v, pts])


def solid_from_surface(v, f, origin, shape):
    """Voxelise a leaky, self-overlapping surface soup into a filled solid."""
    shell = np.zeros(shape, dtype=bool)
    ijk = np.floor((sample_surface(v, f, VOX * 0.45) - origin) / VOX).astype(np.int64)
    ijk = ijk[np.all((ijk >= 0) & (ijk < np.array(shape)), axis=1)]
    shell[ijk[:, 0], ijk[:, 1], ijk[:, 2]] = True
    shell = ndimage.binary_closing(shell, structure=ndimage.generate_binary_structure(3, 1), iterations=2)
    # Fill: 3-D cavities, plus per-slice fills along each axis (seals clipped vessel ends
    # and valve openings); a voxel is solid if 3-D filled or filled in >= 2 of 3 axes.
    fill3 = ndimage.binary_fill_holes(shell)
    votes = np.zeros(shape, dtype=np.uint8)
    for axis in range(3):
        filled = np.zeros(shape, dtype=bool)
        for k in range(shape[axis]):
            sl = [slice(None)] * 3; sl[axis] = k
            filled[tuple(sl)] = ndimage.binary_fill_holes(shell[tuple(sl)])
        votes += filled
    solid = fill3 | (votes >= 2)
    # keep the largest connected piece only (no floating fragments)
    lab, n = ndimage.label(solid)
    if n > 1:
        sizes = ndimage.sum(solid, lab, range(1, n + 1))
        solid = lab == (1 + int(np.argmax(sizes)))
    return solid


def taubin(v, f, iterations=12, lam=0.5, mu=-0.53):
    i = np.concatenate([f[:, 0], f[:, 1], f[:, 2], f[:, 1], f[:, 2], f[:, 0]])
    j = np.concatenate([f[:, 1], f[:, 2], f[:, 0], f[:, 0], f[:, 1], f[:, 2]])
    adj = sparse.coo_matrix((np.ones(len(i)), (i, j)), shape=(len(v), len(v))).tocsr()
    adj.data[:] = 1.0
    deg = np.asarray(adj.sum(axis=1)).ravel(); deg[deg == 0] = 1
    for _ in range(iterations):
        for k in (lam, mu):
            v = v + k * (adj @ v / deg[:, None] - v)
    return v


bv, bf = groups["body"]
pad = 6 * VOX
origin = bv.min(0) - pad
shape = tuple(np.ceil((bv.max(0) + pad - origin) / VOX).astype(int) + 1)
print("voxel grid", shape)
solid = solid_from_surface(bv, bf, origin, shape)
field = ndimage.gaussian_filter(solid.astype(np.float32), SMOOTH)
mv, mf, _, _ = measure.marching_cubes(field, level=0.5, spacing=(VOX, VOX, VOX), allow_degenerate=False)
mv = mv + origin
mf = mf[:, [0, 2, 1]].astype(np.int64)      # outward winding for this axis order
mv = taubin(mv, mf)
print("envelope", len(mv), len(mf))
v2, f2 = fast_simplification.simplify(mv.astype(np.float32), mf.astype(np.int32), 1 - TARGET_BODY / len(mf))
groups["body"] = drop_small(v2.astype(np.float64), f2.astype(np.int64), 400)
print("body", len(groups["body"][0]), len(groups["body"][1]))

# Coronary arteries: gentler decimation (aggressive decimation broke the thin tubes into
# shards), then drop fragments and segments buried deep inside the envelope.
vv, vf = groups["vessels"]
target = int(os.environ.get("AURA_HEART_VESSELS", "26000"))
if len(vf) > target:
    vv, vf = fast_simplification.simplify(vv.astype(np.float32), vf.astype(np.int32), 1 - target / len(vf))
    vv, vf = vv.astype(np.float64), vf.astype(np.int64)
# Signed distance (mm, positive outside) of every vessel vertex to the envelope, and the
# outward direction. The smoothed envelope does not follow the original epicardium exactly,
# so coronaries would dip in and out of it (broken dashes) or float just outside it.
inside = field > 0.5
sdist = (ndimage.distance_transform_edt(~inside) - ndimage.distance_transform_edt(inside)) * VOX
grad = np.stack(np.gradient(field), axis=-1)
coords = ((vv - origin) / VOX).T
s = ndimage.map_coordinates(sdist, coords, order=1, mode="nearest")
gvec = np.stack([ndimage.map_coordinates(grad[..., k], coords, order=1, mode="nearest") for k in range(3)], axis=1)
outward = -gvec / np.maximum(np.linalg.norm(gvec, axis=1, keepdims=True), 1e-9)
# Smooth the correction over each tube (Laplacian on the vessel mesh) so a tube moves as a
# whole and keeps its round profile: its centre line ends up on the skin, half embedded,
# as coronaries lie in the epicardium. Segments far inside or outside are removed.
i = np.concatenate([vf[:, 0], vf[:, 1], vf[:, 2], vf[:, 1], vf[:, 2], vf[:, 0]])
j = np.concatenate([vf[:, 1], vf[:, 2], vf[:, 0], vf[:, 0], vf[:, 1], vf[:, 2]])
vadj = sparse.coo_matrix((np.ones(len(i)), (i, j)), shape=(len(vv), len(vv))).tocsr()
vadj.data[:] = 1.0
vdeg = np.maximum(np.asarray(vadj.sum(axis=1)).ravel(), 1)
def mesh_smooth(x, iterations):
    for _ in range(iterations):
        x = 0.5 * x + 0.5 * (vadj @ x) / (vdeg[:, None] if x.ndim == 2 else vdeg)
    return x


centre_s = mesh_smooth(s, 60)
REACH_IN = float(os.environ.get("AURA_HEART_VESSEL_DEPTH", "3.5"))
REACH_OUT = float(os.environ.get("AURA_HEART_VESSEL_FLOAT", "7.0"))
# the displacement VECTOR is smoothed too, so a tube section translates instead of shearing
vv = vv + mesh_smooth(outward * (0.5 - centre_s)[:, None], 60)
keep_v = (centre_s >= -REACH_IN) & (centre_s <= REACH_OUT)
vf = vf[keep_v[vf].all(axis=1)]
groups["vessels"] = drop_small(vv, vf, int(os.environ.get("AURA_HEART_MIN_VESSEL", "160")))
print("vessels", len(groups["vessels"][0]), len(groups["vessels"][1]))

# Valves and papillary muscles are internal: hidden by an intact surface, so not shipped.
groups.pop("inner", None)

# Center on the heart (vessels + inner) and normalise to unit height
allv = np.concatenate([groups[g][0] for g in groups])
centre = (allv.min(0) + allv.max(0)) / 2
scale = 1.0 / (allv.max(0) - allv.min(0)).max()


def to_three(v):
    v = (v - centre) * scale
    # three.js: x right, y up, z towards viewer. BP3D: x patient right→left, y front→back, z up.
    return np.stack([-v[:, 0], v[:, 2], -v[:, 1]], axis=1)


def normals(v, f):
    n = np.zeros_like(v)
    fn = np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]])
    for k in range(3):
        np.add.at(n, f[:, k], fn)
    l = np.linalg.norm(n, axis=1, keepdims=True); l[l == 0] = 1
    return n / l


buf = bytearray(); views = []; accessors = []; meshes = []; nodes = []


def add_view(data, target):
    while len(buf) % 4: buf.append(0)
    views.append({"buffer": 0, "byteOffset": len(buf), "byteLength": len(data), "target": target})
    buf.extend(data)
    return len(views) - 1


allq = np.concatenate([to_three(groups[g][0]) for g in groups])
qscale = float(np.abs(allq).max())
for gi, g in enumerate(["body", "vessels", "inner"]):
    if g not in groups: continue
    v, f = groups[g]
    v3 = to_three(v)
    n = normals(v3, f)
    q = np.zeros((len(v3), 4), dtype=np.int16)
    q[:, :3] = np.clip(np.round(v3 / qscale * 32767), -32767, 32767)
    n8p = np.zeros((len(n), 4), dtype=np.int8); n8p[:, :3] = np.clip(np.round(n * 127), -127, 127)
    small = len(v3) < 65535
    idx = f.astype(np.uint16 if small else np.uint32)
    pv = add_view(q.tobytes(), 34962); nv = add_view(n8p.tobytes(), 34962); iv = add_view(idx.tobytes(), 34963)
    views[pv]["byteStride"] = 8; views[nv]["byteStride"] = 4
    qf = q[:, :3].astype(np.float64) / 32767
    accessors += [
        {"bufferView": pv, "componentType": 5122, "normalized": True, "count": len(q), "type": "VEC3",
         "min": qf.min(0).tolist(), "max": qf.max(0).tolist()},
        {"bufferView": nv, "componentType": 5120, "normalized": True, "count": len(n8p), "type": "VEC3"},
        {"bufferView": iv, "componentType": 5123 if small else 5125, "count": idx.size, "type": "SCALAR"},
    ]
    a = len(accessors) - 3
    meshes.append({"name": g, "primitives": [{"attributes": {"POSITION": a, "NORMAL": a + 1}, "indices": a + 2}]})
    nodes.append({"name": g, "mesh": len(meshes) - 1, "scale": [qscale, qscale, qscale]})
    print("out", g, len(v3), "verts", len(f), "tris")

gltf = {
    "asset": {"version": "2.0", "generator": "AURA build_heart.py",
              "copyright": "BodyParts3D, (c) The Database Center for Life Science, licensed under CC Attribution 4.0 International. Selected, clipped, re-surfaced, simplified and quantised for AURA."},
    "extensionsUsed": ["KHR_mesh_quantization"], "extensionsRequired": ["KHR_mesh_quantization"],
    "scene": 0, "scenes": [{"nodes": list(range(len(nodes)))}], "nodes": nodes, "meshes": meshes,
    "accessors": accessors, "bufferViews": views, "buffers": [{"byteLength": len(buf)}],
}
js = json.dumps(gltf, separators=(",", ":")).encode()
while len(js) % 4: js += b" "
while len(buf) % 4: buf.append(0)
total = 12 + 8 + len(js) + 8 + len(buf)
with open(OUT, "wb") as fh:
    fh.write(struct.pack("<4sII", b"glTF", 2, total))
    fh.write(struct.pack("<I4s", len(js), b"JSON")); fh.write(js)
    fh.write(struct.pack("<I4s", len(buf), b"BIN\x00")); fh.write(bytes(buf))
print("wrote", OUT, total, "bytes")
