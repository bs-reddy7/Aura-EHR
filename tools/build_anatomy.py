"""Build the reduced 3D anatomy assets used by the public pages (Home heart, About EHR body).

Offline developer tool. It is NOT imported by the application and adds no runtime dependency.
Run it in a separate virtual environment (it needs trimesh, numpy, scipy, networkx and fast-simplification,
which are deliberately not in requirements*.txt):

    python -m venv .anatomy-venv
    .anatomy-venv/Scripts/python -m pip install trimesh numpy scipy networkx fast-simplification
    .anatomy-venv/Scripts/python tools/build_anatomy.py --cache <folder outside the repo>

Source data: BodyParts3D, (c) The Database Center for Life Science, licensed CC BY-SA 2.1 Japan,
via the STL conversion at github.com/Kevin-Mattheus-Moerman/BodyParts3D, pinned to SOURCE_COMMIT.
The raw meshes (about 1.3 GB) are downloaded into --cache and never committed. The script merges
parts into layers, crops, decimates and writes compact bundles to app/static/img/anatomy/.
Clothing (underwear shown with the skin layer, scrubs as the final layer) is not anatomy data: it is
generated here from regions of the reduced skin surface, offset slightly outwards.

Bundle format (little endian). <name>.json lists groups with byte offsets into <name>.bin:
  positions: int16[3 * vertices], quantised: world = q / 32767 * scale + center (BodyParts3D, Z-up, mm)
  indices:   uint16 or uint32 [3 * faces] (indexType)
Normals are computed in the browser.
"""
from __future__ import annotations

import argparse
import collections
import concurrent.futures as cf
import json
import urllib.request
from pathlib import Path

import fast_simplification
import numpy as np
import trimesh

SOURCE_REPO = "Kevin-Mattheus-Moerman/BodyParts3D"
SOURCE_COMMIT = "2c83c698788cff57f6317bddcf712e7acfbea7d8"
RAW = f"https://raw.githubusercontent.com/{SOURCE_REPO}/{SOURCE_COMMIT}/assets/BodyParts3D_data/"
OUT = Path(__file__).resolve().parents[1] / "app" / "static" / "img" / "anatomy"

# Body layers for About EHR, in reveal order. Each entry: (group name, layer, role, FMA ids, target faces).
BODY = [
    ("skeleton", "skeleton", "bone", ["FMA23881"], 60000),
    ("nervous", "nerves", "nerve", ["FMA7157"], 30000),
    ("heart", "organs", "heart", ["FMA7088"], 6000),
    ("lungs", "organs", "lung", ["FMA7195"], 8000),
    ("liver", "organs", "liver", ["FMA7197"], 4000),
    ("stomach", "organs", "gut", ["FMA7148"], 2500),
    ("intestines", "organs", "gut", ["FMA7200", "FMA7201"], 9000),
    ("kidneys", "organs", "kidney", ["FMA7203"], 2000),
    ("spleen", "organs", "spleen", ["FMA7196"], 1000),
    ("pancreas", "organs", "pancreas", ["FMA7198"], 1000),
    ("muscles", "muscles", "muscle", ["FMA72954"], 70000),
    ("skin", "skin", "skin", ["FMA7163"], 45000),
]
BRAIN = "FMA50801"  # the brain is shown with the nervous system, not duplicated in organs

# Home heart: wall + coronary vessels + cropped great vessels.
HEART_WALL = "FMA7274"
GREAT_ARTERIES = ["FMA3736", "FMA3768", "FMA3784"]  # ascending aorta, arch, descending aorta
GREAT_VEINS = ["FMA4720", "FMA10951"]  # superior and inferior vena cava
PULMONARY_VEINS = ["FMA66643"]


def fetch_text(name: str, cache: Path) -> str:
    path = cache / name
    if not path.exists():
        urllib.request.urlretrieve(RAW + name, path)
    return path.read_text(encoding="utf-8")


def load_catalogue(cache: Path):
    names = dict(line.split("\t")[:2] for line in fetch_text("parts_list_e.txt", cache).splitlines()[1:])
    children: dict[str, set[str]] = collections.defaultdict(set)
    for line in fetch_text("composite_parts.txt", cache).splitlines()[1:]:
        cols = line.split("\t")
        if len(cols) >= 3:
            children[cols[0]].add(cols[2])
    tree = json.load(urllib.request.urlopen(f"https://api.github.com/repos/{SOURCE_REPO}/git/trees/{SOURCE_COMMIT}?recursive=1"))
    available = {e["path"].rsplit("/", 1)[-1][:-4] for e in tree["tree"] if e["path"].endswith(".stl")}
    return names, children, available


def leaves(fma: str, children, available, seen=None) -> set[str]:
    seen = set() if seen is None else seen
    if fma in available:
        return {fma}
    out: set[str] = set()
    for child in children.get(fma, ()):
        if child not in seen:
            seen.add(child)
            out |= leaves(child, children, available, seen)
    return out


def download(ids, cache: Path) -> list[Path]:
    stl_dir = cache / "stl"
    stl_dir.mkdir(parents=True, exist_ok=True)

    def get(fma):
        dest = stl_dir / f"{fma}.stl"
        if not dest.exists() or dest.stat().st_size == 0:
            urllib.request.urlretrieve(f"{RAW}stl/{fma}.stl", dest)
        return dest

    with cf.ThreadPoolExecutor(12) as ex:
        return list(ex.map(get, sorted(ids)))


def merge(files) -> trimesh.Trimesh:
    meshes = [trimesh.load_mesh(f, file_type="stl") for f in files]
    mesh = trimesh.util.concatenate(meshes)
    mesh.merge_vertices()
    return mesh


def crop(mesh: trimesh.Trimesh, lo, hi) -> trimesh.Trimesh:
    centres = mesh.triangles_center
    keep = np.nonzero(np.all((centres >= lo) & (centres <= hi), axis=1))[0]
    out = mesh.submesh([keep], append=True)
    out.remove_unreferenced_vertices()
    return out


def decimate(mesh: trimesh.Trimesh, target_faces: int) -> trimesh.Trimesh:
    if len(mesh.faces) <= target_faces:
        return mesh
    v, f = fast_simplification.simplify(
        mesh.vertices.astype(np.float32), mesh.faces.astype(np.int32), target_reduction=1 - target_faces / len(mesh.faces)
    )
    return trimesh.Trimesh(v, f, process=True)


# Garment construction. The BodyParts3D skin is a multi-part shell with mixed inner/outer surfaces,
# so offsetting along normals is unreliable and would also "shrink-wrap" the anatomy. Instead each
# garment is lofted from horizontal slices: in every slice the skin points are clustered along x
# (legs, torso, arms are separate clusters), the convex outline of the chosen cluster(s) is enlarged
# slightly and resampled at fixed angles, and consecutive rings are joined into a smooth tube.
# Heights are fractions of body height (adult standing proportions, BodyParts3D is Z-up).
ANKLE, CROTCH, WAIST, ARMPIT, NECK = 0.06, 0.47, 0.595, 0.735, 0.815
RING_POINTS = 40


def _clusters_x(points, gap):
    """Split slice points into clusters separated by gaps along x."""
    order = np.argsort(points[:, 0])
    xs = points[order, 0]
    cuts = np.nonzero(np.diff(xs) > gap)[0] + 1
    return [points[idx] for idx in np.split(order, cuts) if len(idx) >= 6]


def _ring(points2d, expand):
    """Convex outline of 2D points, enlarged by `expand`, sampled at RING_POINTS fixed angles."""
    from scipy.spatial import ConvexHull

    hull = points2d[ConvexHull(points2d).vertices]
    centre = hull.mean(0)
    rel = hull - centre
    edges = np.roll(rel, -1, axis=0) - rel
    radii = np.empty(RING_POINTS)
    for k, theta in enumerate(np.linspace(0, 2 * np.pi, RING_POINTS, endpoint=False)):
        d = np.array([np.cos(theta), np.sin(theta)])
        # ray from the centre along d against every edge: centre + t*d = p + s*e
        den = d[0] * edges[:, 1] - d[1] * edges[:, 0]
        with np.errstate(divide="ignore", invalid="ignore"):
            t = (rel[:, 0] * edges[:, 1] - rel[:, 1] * edges[:, 0]) / den
            s = (rel[:, 0] * d[1] - rel[:, 1] * d[0]) / den
        ok = (np.abs(den) > 1e-9) & (s >= -1e-6) & (s <= 1 + 1e-6) & (t > 0)
        radii[k] = t[ok].min() if ok.any() else np.linalg.norm(rel, axis=1).max()
    return centre, radii + expand


def _loft(rings):
    """Join rings [(z, centre, radii)] into one open tube mesh. Radii are dilated (max over
    neighbouring slices) and then smoothed along the tube, so no slice dents into the body."""
    if len(rings) >= 3:
        r = np.array([x[2] for x in rings])
        c = np.array([x[1] for x in rings])
        dil = np.maximum(r, np.maximum(np.roll(r, 1, 0), np.roll(r, -1, 0)))
        dil[0], dil[-1] = np.maximum(r[0], r[1]), np.maximum(r[-1], r[-2])
        sm, cs = dil.copy(), c.copy()
        for _ in range(6):  # smooth along the tube, never below the measured outline
            nxt = sm.copy()
            nxt[1:-1] = 0.25 * sm[:-2] + 0.5 * sm[1:-1] + 0.25 * sm[2:]
            sm = np.maximum(nxt, r)
            cn = cs.copy()
            cn[1:-1] = 0.25 * cs[:-2] + 0.5 * cs[1:-1] + 0.25 * cs[2:]
            cs = cn
        # also smooth around each ring
        sm = np.maximum(r, 0.25 * np.roll(sm, 1, 1) + 0.5 * sm + 0.25 * np.roll(sm, -1, 1))
        rings = [(z, cs[i], sm[i]) for i, (z, _, _) in enumerate(rings)]
    angles = np.linspace(0, 2 * np.pi, RING_POINTS, endpoint=False)
    verts, faces = [], []
    for i, (z, c, r) in enumerate(rings):
        verts.append(np.column_stack([c[0] + r * np.cos(angles), c[1] + r * np.sin(angles), np.full(RING_POINTS, z)]))
        if i:
            a, b = (i - 1) * RING_POINTS, i * RING_POINTS
            for k in range(RING_POINTS):
                k2 = (k + 1) % RING_POINTS
                faces += [[a + k, a + k2, b + k], [a + k2, b + k2, b + k]]
    return trimesh.Trimesh(np.vstack(verts), np.array(faces), process=True)


def derive_clothing(skin: trimesh.Trimesh):
    """Briefs (shown with the skin layer) and scrubs (trousers + short-sleeved top).
    Pass the full-resolution skin: dense slices give reliable outlines."""
    pts = skin.vertices
    lo, hi = skin.bounds
    height = hi[2] - lo[2]
    rel = (pts[:, 2] - lo[2]) / height
    gap, step = 0.008 * height, 0.01
    centre_x = float(np.median(pts[(rel > 0.5) & (rel < 0.56), 0]))  # pelvis centre

    def clusters_at(z0):
        band = pts[np.abs(rel - z0) < step / 2]
        return _clusters_x(band, gap) if len(band) else []

    # hip half-width: width of the pelvis cluster just above the crotch
    pelvis = min(clusters_at(0.53), key=lambda c: abs(np.median(c[:, 0]) - centre_x))
    hip_lo, hip_hi = pelvis[:, 0].min(), pelvis[:, 0].max()

    def body_clusters(z0):  # clusters overlapping the hip range (legs/pelvis, not hands)
        return [c for c in clusters_at(z0) if c[:, 0].max() > hip_lo and c[:, 0].min() < hip_hi]

    def tube(z_from, z_to, pick, expand):
        rings = []
        for z0 in np.arange(z_from, z_to + 1e-9, step):
            chosen = pick(z0)
            if chosen is not None and len(chosen) >= 6:
                c, r = _ring(chosen[:, :2], expand)
                rings.append((lo[2] + z0 * height, c, r))
        return _loft(rings)

    def merged_body(z0):
        cs = body_clusters(z0)
        return np.vstack(cs) if cs else None

    def leg(side):
        def pick(z0):
            cs = [c for c in body_clusters(z0) if (np.median(c[:, 0]) - centre_x) * side > 0]
            return max(cs, key=len) if cs else None
        return pick

    def torso(z0):
        cs = clusters_at(z0)
        return min(cs, key=lambda c: abs(np.median(c[:, 0]) - centre_x)) if cs else None

    def sleeve(side):
        def pick(z0):
            all_cs = clusters_at(z0)
            if len(all_cs) < 2:
                return None
            body = min(range(len(all_cs)), key=lambda i: abs(np.median(all_cs[i][:, 0]) - centre_x))
            cs = [c for i, c in enumerate(all_cs) if i != body and (np.median(c[:, 0]) - centre_x) * side > 0]
            # the arm is the cluster on that side nearest to the torso
            return min(cs, key=lambda c: abs(np.median(c[:, 0]) - centre_x)) if cs else None
        return pick

    e1, e2 = 0.004 * height, 0.008 * height
    briefs = tube(CROTCH - 0.02, WAIST - 0.03, merged_body, e1)
    trousers = trimesh.util.concatenate([
        tube(ANKLE, CROTCH + 0.02, leg(-1), e2),
        tube(ANKLE, CROTCH + 0.02, leg(+1), e2),
        tube(CROTCH - 0.012, WAIST + 0.01, merged_body, e2 + 0.002 * height),
    ])
    top = trimesh.util.concatenate([
        tube(WAIST - 0.02, NECK, torso, e2 + 0.004 * height),
        tube(ARMPIT - 0.09, ARMPIT + 0.01, sleeve(-1), e2),
        tube(ARMPIT - 0.09, ARMPIT + 0.01, sleeve(+1), e2),
    ])
    return briefs, trousers, top


def write_bundle(name: str, groups: list[tuple[str, dict, trimesh.Trimesh]], attribution: str) -> int:
    allv = np.vstack([m.vertices for _, _, m in groups])
    lo, hi = allv.min(0), allv.max(0)
    centre = (lo + hi) / 2
    scale = float((hi - lo).max() / 2)
    blob = bytearray()
    manifest = {
        "format": "aura-mesh-1",
        "source": attribution,
        "center": [float(x) for x in centre],
        "scale": scale,
        "groups": [],
    }
    for gname, meta, mesh in groups:
        q = np.clip(np.round((mesh.vertices - centre) / scale * 32767), -32767, 32767).astype("<i2")
        pos = len(blob)
        blob += q.tobytes()
        blob += b"\0" * (-len(blob) % 4)
        index_type = "u16" if len(mesh.vertices) < 65536 else "u32"
        idx = len(blob)
        blob += mesh.faces.astype("<u2" if index_type == "u16" else "<u4").tobytes()
        blob += b"\0" * (-len(blob) % 4)
        manifest["groups"].append(
            {"name": gname, **meta, "vertices": int(len(mesh.vertices)), "faces": int(len(mesh.faces)),
             "positions": pos, "indices": idx, "indexType": index_type}
        )
        print(f"  {name}/{gname}: {len(mesh.vertices)} vertices, {len(mesh.faces)} faces")
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / f"{name}.bin").write_bytes(bytes(blob))
    (OUT / f"{name}.json").write_text(json.dumps(manifest, indent=1) + "\n", encoding="utf-8")
    return len(blob)


ATTRIBUTION = (
    "BodyParts3D, (c) The Database Center for Life Science, licensed under CC BY-SA 2.1 Japan. "
    f"Reduced and merged from github.com/{SOURCE_REPO} @ {SOURCE_COMMIT[:12]}."
)


def build_heart(names, children, available, cache):
    heart_ids = leaves("FMA7088", children, available)
    files = {fma: path for fma, path in zip(sorted(heart_ids), download(heart_ids, cache))}
    wall = merge([files[HEART_WALL]])
    arteries = merge([p for f, p in files.items() if "arter" in names.get(f, "")])
    veins = merge([p for f, p in files.items() if "vein" in names.get(f, "") or "sinus" in names.get(f, "")])
    lo, hi = wall.bounds
    margin = (hi - lo) * np.array([0.12, 0.12, 0.45])
    box = (lo - margin, hi + margin)
    big_a = crop(merge(download(GREAT_ARTERIES, cache)), *box)
    big_v = crop(merge(download(GREAT_VEINS, cache)), *box)
    pulm = crop(merge(download(PULMONARY_VEINS, cache)), lo - (hi - lo) * 0.06, hi + (hi - lo) * 0.06)
    groups = [
        ("wall", {"role": "myocardium"}, decimate(wall, 16000)),
        ("coronary_arteries", {"role": "artery"}, decimate(arteries, 4000)),
        ("cardiac_veins", {"role": "vein"}, decimate(veins, 3000)),
        ("aorta", {"role": "artery"}, decimate(big_a, 3000)),
        ("venae_cavae", {"role": "vein"}, decimate(big_v, 2000)),
        ("pulmonary_veins", {"role": "vein"}, decimate(pulm, 1200)),
    ]
    return write_bundle("heart", groups, ATTRIBUTION)


def build_body(names, children, available, cache):
    brain = leaves(BRAIN, children, available)
    groups = []
    for gname, layer, role, fmas, target in BODY:
        ids = set().union(*(leaves(f, children, available) for f in fmas))
        if layer == "organs":
            ids -= brain
        full = merge(download(ids, cache))
        mesh = decimate(full, target)
        groups.append((gname, {"layer": layer, "role": role}, mesh))
        if gname == "skin":
            underwear, pants, top = derive_clothing(full)
            groups.append(("underwear", {"layer": "skin", "role": "underwear"}, underwear))
            groups.append(("scrub_pants", {"layer": "clothes", "role": "scrubs"}, pants))
            groups.append(("scrub_top", {"layer": "clothes", "role": "scrubs"}, top))
    return write_bundle("body", groups, ATTRIBUTION)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--cache", required=True, type=Path, help="download cache outside the repository")
    parser.add_argument("--only", choices=["heart", "body"], help="build a single bundle")
    args = parser.parse_args()
    args.cache.mkdir(parents=True, exist_ok=True)
    catalogue = load_catalogue(args.cache)
    if args.only in (None, "heart"):
        print("heart bundle:", build_heart(*catalogue, args.cache), "bytes")
    if args.only in (None, "body"):
        print("body bundle:", build_body(*catalogue, args.cache), "bytes")


if __name__ == "__main__":
    main()
