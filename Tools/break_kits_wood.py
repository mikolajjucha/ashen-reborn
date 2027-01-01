"""Break kits for every breakable wood model (all maps): pre-cut pieces.

Export: Private/BreakKitsWood/{Break.glb,break.json} from the marked RB_HOST
copy; run inside the editor the same file imports to /Game/BreakKitsWood.
Barrels: 16 staves along the grain (a few split across, jagged), 3 hoops,
lid/bottom boards. Crates: side panels split into boards. Planks and beams:
segments across the grain with jagged ends. Other wood: panels x bands,
4-24 pieces by size. Every piece is a closed solid with fresh light wood on
the cut faces; masses sum to the model mass. Format: Runs/rozpad-reszta/FORMAT.md.
Nothing is cut at runtime. Off in game: RB_UE_BREAK=0.
"""
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Tools"))

PRIVATE = ROOT / "Private"
OUT = PRIVATE / "BreakKitsWood"
STAVES = 16
BROKEN = {2, 5, 9, 13}
_SERIAL = [0]


def _tris(path):
    import model
    import numpy as np
    _, _, vertices, meshes, dirs = model.data(path)
    xyz = np.asarray(vertices[:, 4:7], dtype=float)
    uv = np.asarray(vertices[:, 10:12], dtype=float)
    tris = []
    for label, faces in meshes:
        for tri in np.asarray(faces, dtype=int).reshape(-1, 3):
            p = xyz[tri]
            n = np.cross(p[1] - p[0], p[2] - p[0])
            ln = np.linalg.norm(n)
            if ln > 1e-9:
                tris.append((label, tri, p.mean(0), n / ln))
    return xyz, uv, tris, dirs


def _solid(f, cache, tris, xyz, uv, dirs, path, axis, lo, hi, tri_idx, kind, fresh):
    """Closed piece: outer skin as modelled, inner skin pulled in, fresh cut sides."""
    import actors
    import mesh
    import numpy as np
    groups = {}
    for i in tri_idx:
        groups.setdefault(tris[i][0], []).append(tris[i][1])
    all_idx = [tris[i][1] for i in tri_idx]
    pts = xyz[np.concatenate(all_idx)]
    middle = (pts.min(0) + pts.max(0)) / 2
    wall = kind in ("stave", "half", "board")
    thick = 0.7

    def inner(p):
        q = p.copy()
        if wall and kind != "board":
            r = np.linalg.norm(q[:, :2] - axis, axis=1)
            s = np.maximum(r - thick, 0.1) / np.maximum(r, 0.1)
            q[:, 0] = axis[0] + (q[:, 0] - axis[0]) * s
            q[:, 1] = axis[1] + (q[:, 1] - axis[1]) * s
        else:
            q = q.copy()
            # pull each vertex toward the piece centroid plane: shrink to centroid by thick along normal-ish (z for caps, radial fallback)
            c = pts.mean(0)
            d = q - c
            ln = np.linalg.norm(d, axis=1, keepdims=True)
            q = q - d / np.maximum(ln, 1e-9) * min(thick, 0.3)
            q[:, 2] = q[:, 2]  # keep height; sides are covered by boundary walls anyway
        return q

    name = "K%03d" % _SERIAL[0]; _SERIAL[0] += 1
    actors.new(f, name)
    outer = []
    mats = {}
    for label, group in groups.items():
        group = np.asarray(group, dtype=int)
        material, _why = actors.dress(f, label, dirs, path, cache, "BreakKitsWood_")
        mats[label] = material
        f.part(mesh.gl(xyz, middle), uv, group, material)
        outer.append(group)
    outer = np.concatenate(outer) if outer else np.zeros((0, 3), int)
    if len(outer):
        verts_in = inner(xyz)
        for label, group in groups.items():
            f.part(mesh.gl(verts_in, middle), uv, np.asarray(group, dtype=int)[:, ::-1], mats[label])
        edge_count = {}
        for tri in outer:
            for a, b in ((tri[0], tri[1]), (tri[1], tri[2]), (tri[2], tri[0])):
                edge_count[(a, b)] = edge_count.get((a, b), 0) + 1
                edge_count[(b, a)] = edge_count.get((b, a), 0) + 1
        boundary = [e for e, c in edge_count.items() if c == 1]
        if boundary:
            vg_out, vg_in = mesh.gl(xyz, middle), mesh.gl(verts_in, middle)
            pos, uvs, faces = [], [], []
            for a, b in boundary:
                base = len(pos)
                pos += [vg_out[a], vg_out[b], vg_in[b], vg_in[a]]
                uvs += [(0, 0)] * 4
                faces += [(base, base + 1, base + 2), (base, base + 2, base + 3)]
            f.part(np.asarray(pos), np.asarray(uvs, dtype=float), np.asarray(faces), fresh)
    return name, middle


def _finish(parts, body, friction, bounce):
    weights = {"stave": 3.4, "half": 1.7, "board": 1.6, "hoop": 3.5, "segment": 3.0, "panel": 2.2}
    total = sum(weights.get(p["kind"], 2.0) for p in parts) or 1
    want = float(body.get("mass", 80) or 80)
    for p in parts:
        p["mass"] = round(weights.get(p["kind"], 2.0) * want / total, 3)
        p.setdefault("friction", friction); p.setdefault("bounce", bounce)
        p.setdefault("debris", p["kind"] in ("half", "shard"))
    return dict(copies=3 if len(parts) > 16 else 2, directional=True, family="wood", parts=parts)


def _barrel(path, f, cache, table, xyz, uv, tris, dirs):
    import numpy as np
    lo, hi = xyz.min(0), xyz.max(0)
    axis = np.array([(lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2])
    height = hi[2] - lo[2]
    import l00_shards as shards
    body = shards.solid(path)
    surface = table.get((body.get("surfaceprop") or "default").lower(), table["default"])
    fr, bo = float(surface.get("friction", .8)), float(surface.get("elasticity", .1))
    fresh = f.material("FreshWood", None, color=(0.52, 0.40, 0.26, 1))
    groups = {}
    for i, (_l, _t, c, n) in enumerate(tris):
        if abs(n[2]) > 0.55:
            band = int((c[0] - lo[0]) / max(hi[0] - lo[0], 1) * 3)
            groups.setdefault(("board", (0 if n[2] > 0 else 3) + min(band, 2)), []).append(i)
        else:
            ang = np.arctan2(c[1] - axis[1], c[0] - axis[0])
            sector = int((ang + np.pi) / (2 * np.pi) * STAVES) % STAVES
            if sector in BROKEN:
                jag = lo[2] + height * (0.42 + 0.08 * (sector % 3))
                groups.setdefault(("half", sector, 0 if c[2] < jag else 1), []).append(i)
            else:
                groups.setdefault(("stave", sector), []).append(i)
    parts = []
    for key in sorted(groups, key=str):
        name, middle = _solid(f, cache, tris, xyz, uv, dirs, path, axis, lo, hi, groups[key], key[0], fresh)
        parts.append(dict(mesh=name, kind=key[0], at=[round(float(middle[0]) * 2.54, 2),
                                                      round(float(-middle[1]) * 2.54, 2),
                                                      round(float(middle[2]) * 2.54, 2)]))
    hoop_mat = f.material("BarrelHoop", None, color=(0.16, 0.15, 0.14, 1), metal=0.6)
    import mesh
    for frac in (0.18, 0.5, 0.82):
        z = lo[2] + height * frac
        near = xyz[np.abs(xyz[:, 2] - z) < 3]
        if not len(near):
            continue
        r = float(np.linalg.norm(near[:, :2] - axis, axis=1).max()) + 0.25
        name = "K%03d" % _SERIAL[0]; _SERIAL[0] += 1
        import actors
        actors.new(f, name)
        seg, ts, tube = 28, 6, 0.45
        pos, uvs, faces = [], [], []
        for i in range(seg + 1):
            a = 2 * np.pi * i / seg
            for j in range(ts + 1):
                b = 2 * np.pi * j / ts
                pos.append(np.array([axis[0] + (r + tube * np.cos(b)) * np.cos(a),
                                     axis[1] + (r + tube * np.cos(b)) * np.sin(a), z + tube * np.sin(b)]))
                uvs.append((0, 0))
        for i in range(seg):
            for j in range(ts):
                a = i * (ts + 1) + j; b = a + ts + 1
                faces += [(a, b, a + 1), (b, b + 1, a + 1)]
        middle = np.array([axis[0], axis[1], z])
        f.part(mesh.gl(np.asarray(pos), middle), np.asarray(uvs, dtype=float), np.asarray(faces), hoop_mat)
        parts.append(dict(mesh=name, kind="hoop", friction=.45, bounce=.3,
                          at=[round(float(middle[0]) * 2.54, 2), round(float(-middle[1]) * 2.54, 2),
                              round(float(middle[2]) * 2.54, 2)]))
    return _finish(parts, body, fr, bo)


def _generic(path, f, cache, table, xyz, uv, tris, dirs, mode):
    """Crates: panels into boards. Planks/beams: jagged segments. Other wood: panels x bands."""
    import numpy as np
    import l00_shards as shards
    lo, hi = xyz.min(0), xyz.max(0)
    axis = np.array([(lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2])
    size = hi - lo
    body = shards.solid(path)
    surface = table.get((body.get("surfaceprop") or "default").lower(), table["default"])
    fr, bo = float(surface.get("friction", .8)), float(surface.get("elasticity", .1))
    fresh = f.material("FreshWood", None, color=(0.52, 0.40, 0.26, 1))
    diag = float(np.linalg.norm(size))
    groups = {}
    if mode == "plank":
        along = int(np.argmax(size))
        nseg = 3 if diag < 120 else 4
        cuts = [0.5 + (0.12 if s % 2 else -0.1) for s in range(nseg - 1)]
        bounds = [lo[along]] + [lo[along] + size[along] * (i + 1) / nseg + (cuts[i] - 0.5) * size[along] / nseg
                                for i in range(nseg - 1)] + [hi[along] + 1]
        for i, (_l, _t, c, _n) in enumerate(tris):
            seg = min(nseg - 1, max(0, int(np.searchsorted(bounds, c[along]) - 1)))
            groups.setdefault(("segment", seg), []).append(i)
    else:
        bands = 2 if diag < 60 else 3
        for i, (_l, _t, c, n) in enumerate(tris):
            face = int(np.argmax(np.abs(n)))
            sign = 0 if n[face] > 0 else 1
            along = (face + 1) % 3 if mode == "crate" else int(np.argmax(size))
            band = min(bands - 1, int((c[along] - lo[along]) / max(size[along], 1) * bands))
            groups.setdefault(("board" if mode == "crate" else "panel", face, sign, band), []).append(i)
    # merge tiny groups into their neighbour so small things keep 4-8 pieces
    keys = sorted(groups, key=str)
    merged = {}
    for k in keys:
        if len(groups[k]) < 3 and merged:
            merged[next(reversed(merged))] += groups[k]
        else:
            merged[k] = list(groups[k])
    parts = []
    for key in list(merged)[:24]:
        name, middle = _solid(f, cache, tris, xyz, uv, dirs, path, axis, lo, hi, merged[key],
                              "segment" if mode == "plank" else "board", fresh)
        parts.append(dict(mesh=name, kind="segment" if mode == "plank" else "board",
                          at=[round(float(middle[0]) * 2.54, 2), round(float(-middle[1]) * 2.54, 2),
                              round(float(middle[2]) * 2.54, 2)]))
    return _finish(parts, body, fr, bo)


def export():
    import actors
    import l00_shards as shards

    if not (Path(os.environ["RB_HOST"]).expanduser() / ".ashen-l00-sandbox").is_file():
        raise SystemExit("RB_HOST nie wskazuje oznaczonej lokalnej kopii")
    models = set()
    for entities in sorted(PRIVATE.glob("*Entities/entities.json")):
        for slot in json.loads(entities.read_text())["slots"]:
            if not slot.get("splinter"):
                continue
            m = (slot.get("model") or "").lower().replace("\\", "/")
            if m.endswith(".mdl"):
                models.add(m)
    table, f, cache = shards.surfaces(), actors.init(), {}
    f.keep_names = True
    families, meshes, skipped = {}, [], []
    for path in sorted(models):
        try:
            surf = (shards.solid(path).get("surfaceprop") or "").lower()
        except Exception:
            surf = ""
        name = path.rsplit("/", 1)[-1]
        is_barrel = "barrel" in path
        if not ("wood" in surf or is_barrel or "crate" in path or "plank" in path):
            continue
        try:
            xyz, uv, tris, dirs = _tris(path)
            if not tris:
                skipped.append((path, "brak geometrii")); continue
            if is_barrel:
                fam = _barrel(path, f, cache, table, xyz, uv, tris, dirs)
            elif "crate" in path:
                fam = _generic(path, f, cache, table, xyz, uv, tris, dirs, "crate")
            elif "plank" in path or "beam" in path:
                fam = _generic(path, f, cache, table, xyz, uv, tris, dirs, "plank")
            else:
                fam = _generic(path, f, cache, table, xyz, uv, tris, dirs, "other")
        except Exception as e:
            skipped.append((path, repr(e))); continue
        families[path] = fam
        meshes += [p["mesh"] for p in fam["parts"]]
    OUT.mkdir(exist_ok=True)
    (OUT / "ready.json").unlink(missing_ok=True)
    if f.j["meshes"]:
        f.save(str(OUT / "Break.glb"))
    (OUT / "break.json").write_text(json.dumps(dict(version=1, meshes=sorted(set(meshes)), families=families), indent=1))
    print("rodziny drewna:", len(families), "czesci:", sum(len(v['parts']) for v in families.values()),
          "pominieto:", len(skipped))
    for s in skipped[:15]:
        print("  pom:", s)


def import_assets(u):
    lib = u.EditorAssetLibrary
    folder = "/Game/BreakKitsWood"
    doc = json.loads((OUT / "break.json").read_text(encoding="utf-8"))
    task = u.AssetImportTask()
    task.filename = str(OUT / "Break.glb")
    task.destination_path = folder
    task.automated = task.replace_existing = task.save = True
    u.AssetToolsHelpers.get_asset_tools().import_asset_tasks([task])
    found = {a.get_name() for a in task.get_objects() if isinstance(a, u.StaticMesh)}
    missing = sorted(set(doc["meshes"]) - found)
    if missing:
        raise RuntimeError("Missing imported meshes: " + repr(missing[:5]))
    fixed = 0
    for path in lib.list_assets(folder, recursive=True, include_folder=False):
        asset = lib.load_asset(path) if "/Materials/" in path else None
        if isinstance(asset, (u.Material, u.MaterialInstanceConstant)):
            if not u.AshenMaterialLibrary.ensure_nanite_usage(asset) or not lib.save_loaded_asset(asset, False):
                raise RuntimeError("material " + path)
            fixed += 1
    tmp = OUT / "ready.json.tmp"
    tmp.write_text(json.dumps(dict(meshes=len(found), materials=fixed)))
    tmp.replace(OUT / "ready.json")


if __name__ == "__main__":
    try:
        import unreal
    except ImportError:
        export()
    else:
        try:
            import_assets(unreal)
        except Exception:
            import traceback
            unreal.log_error(traceback.format_exc())
            raise
