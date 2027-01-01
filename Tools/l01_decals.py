"""Export the decals of RB_MAP (L01_A by default): info_overlay (lump 45) and infodecal.

L00 counterpart: Tools/l00_extras.py (same Bsp reader, mesh decals). Writes
Private/L01Decals/{Decals.glb,decals.json,textures/}. Game data stays local.

  RB_HOST=<marked copy> python3 Tools/l01_decals.py

Every one of the infodecal/overlay entries gets a row in decals.json with
either a triangle count or the reason it is not drawn.

A named infodecal shows only after its Activate input. Those have parts of
their own ("late") and rows in ``slots``: hidden EN01 slots, numbered after
the items in Bridge/entities.py and AshenEntities.h.
"""
from __future__ import annotations

import argparse
import collections
import json
import os
from pathlib import Path
import re
import struct

import numpy as np
import disp_grid

import chapter
import mesh
from maps import LEVELS, NAME, TAG

OUT = Path(__file__).resolve().parents[1] / "Private" / f"{TAG}Decals"
LIFT = 0.3      # Source units above the surface
NEAR = 4.0      # DECAL_DISTANCE of the engine
# Brush entities which scripts move, break or remove.
MOVING = ("func_brush", "func_breakable", "func_door", "func_door_rotating", "func_movelinear",
          "func_tracktrain", "func_physbox", "func_wall_toggle", "func_rotating")


def load():
    """Point mesh.py (which reads l00.bsp on import) at RB_MAP."""
    chosen, _ = chapter.select_maps(chapter.ROOT / "mm/gameinfo.txt")
    mesh.b = chosen.read_bytes()
    mesh._pakcache = (None, {})
    mesh._loosefiles = None
    mesh._readmatcache, mesh._problems = {}, {}
    mesh._vmtcache, mesh._paircache, mesh._vtfcache = {}, {}, {}
    import l00_extras
    return l00_extras


def unit(v):
    return v / (np.linalg.norm(v) or 1.0)


def pieces(bsp, face):
    """(flat, real) triangles of a face. A displacement is mapped on its flat
    base and then displaced, as the engine does with overlays."""
    real = bsp.triangles(face)
    _, _, start, num, _, di, _, _ = bsp.faces[face]
    if di < 0 or num != 4:
        return list(zip(real, real))
    pts = bsp.surf[start:start + num]
    x, y, z, _, _, power = struct.unpack_from("<3f3i", mesh.lump(26), di * 176)
    pts = np.roll(pts, -np.argmin(np.linalg.norm(pts - [x, y, z], axis=1)), axis=0)
    size = 2 ** power + 1
    vx, vy = np.meshgrid(np.linspace(0, 1, size), np.linspace(0, 1, size))
    a, c = vx.ravel()[:, None], vy.ravel()[:, None]
    flat = (1 - a) * ((1 - c) * pts[0] + c * pts[1]) + a * ((1 - c) * pts[3] + c * pts[2])
    tri = disp_grid.triangles(size)
    return list(zip(flat[tri], real))


def project(x, bsp, surface, faces, origin, u_axis, v_axis, normal, corners, corner_uvs, offset=0, wrap=False):
    """Clip the quad (u/v coordinates) onto faces, projecting along normal."""
    quads = []
    for ids in ((0, 1, 2), (0, 2, 3)):
        q = [corners[i] for i in ids]
        t = [corner_uvs[i] for i in ids]
        area = (q[1][0] - q[0][0]) * (q[2][1] - q[0][1]) - (q[1][1] - q[0][1]) * (q[2][0] - q[0][0])
        if abs(area) < 1e-6:
            continue
        if area < 0:
            q, t = [q[0], q[2], q[1]], [t[0], t[2], t[1]]
        quads.append((q, t))
    inverse = np.linalg.inv(np.array([u_axis, v_axis, normal]).T)
    for face in faces:
        front = bsp.normal(face)
        displaced = bsp.faces[face][5] >= 0
        for flat, real in pieces(bsp, face):
            n = np.cross(real[1] - real[0], real[2] - real[0])
            if np.linalg.norm(n) < 1e-6:
                continue
            n = unit(n)
            if n @ front < 0:
                n = -n
            local = (flat + offset - origin) @ inverse.T
            p2 = local[:, :2]
            area = (p2[1][0] - p2[0][0]) * (p2[2][1] - p2[0][1]) - (p2[1][1] - p2[0][1]) * (p2[2][0] - p2[0][0])
            if abs(area) < 1.0:
                continue
            # A wrapped decal reaches rough terrain only near its own depth.
            if wrap and displaced and np.abs(local[:, 2]).min() > 48:
                continue
            base = [p for p in p2] if area > 0 else [p for p in p2[::-1]]
            for q, t in quads:
                poly = base
                for k in range(3):
                    poly = x.clip(poly, q[k], q[(k + 1) % 3])
                    if len(poly) < 3:
                        break
                if len(poly) < 3:
                    continue
                points, uvs = [], []
                for p in poly:
                    uvs.append(x.barycentric(p, *q) @ np.array(t))
                    points.append(x.barycentric(p, *p2) @ (real + offset) + n * LIFT)
                surface.add(points, uvs, n)


def brush_owners(bsp, entities):
    models = mesh.items(14, "9f4i")
    owner = {}
    for e in entities:
        if e.get("model", "").startswith("*"):
            owner[int(e["model"][1:])] = e
    faces = {}
    for index, m in enumerate(models):
        offset = np.array([float(v) for v in owner.get(index, {}).get("origin", "0 0 0").split()]) \
            if index else np.zeros(3)
        for face in range(m[-2], m[-2] + m[-1]):
            faces[face] = (index, offset)
    return faces, owner


def drawable(bsp, face):
    _, _, _, num, tid, _, _, _ = bsp.faces[face]
    info = bsp.infos[tid]
    return num >= 3 and not info[-2] & 0x86 and not bsp.tex[info[-1]][0].startswith("tools/")


def nearest(bsp, faces, origin):
    """(distance to the surface plane, face, normal) under an infodecal. A
    displacement counts by its flat base plane, as in the engine."""
    best = None
    for face, (model, offset) in faces.items():
        if not drawable(bsp, face):
            continue
        n = unit(bsp.normal(face))
        start = bsp.faces[face][2]
        d = abs((origin - offset - bsp.surf[start]) @ n)
        if d > 24 or (best and d >= best[0]):
            continue
        for flat, _ in pieces(bsp, face):
            tri = flat + offset
            q = origin - n * ((origin - tri[0]) @ n)
            area = np.linalg.norm(np.cross(tri[1] - tri[0], tri[2] - tri[0]))
            parts = sum(np.linalg.norm(np.cross(tri[i] - q, tri[(i + 1) % 3] - q)) for i in range(3))
            if parts <= area * 1.002:
                best = (d, face, n)
                break
    return best


def overlays(x, bsp, groups, rows, faces_of, owner):
    raw = mesh.lump(45)
    for k in range(len(raw) // 352):
        record = raw[k * 352:(k + 1) * 352]
        _, tid, count = struct.unpack_from("<ihH", record, 0)
        order, count = count >> 14, count & 0x3FFF
        faces = struct.unpack_from("<64i", record, 8)[:count]
        u0, u1, v0, v1 = struct.unpack_from("<4f", record, 264)
        points = np.array(struct.unpack_from("<12f", record, 280)).reshape(4, 3)
        origin = np.array(struct.unpack_from("<3f", record, 328))
        normal = unit(np.array(struct.unpack_from("<3f", record, 340)))
        u_axis = unit(np.array([points[0][2], points[1][2], points[2][2]]))
        v_axis = unit(np.cross(normal, u_axis))
        if points[3][2] == 1:
            v_axis = -v_axis
        name = mesh.original_name(bsp.tex[bsp.infos[tid][-1]][0])
        row = dict(kind="overlay", id=k, material=name, faces=count, order=order,
                   pos=origin.round(1).tolist(), triangles=0)
        rows.append(row)
        models = {faces_of[f][0] for f in faces}
        if models != {0}:
            row["skip"] = "na bryle ruchomej: " + ", ".join(
                "%s %s" % (owner.get(m, {}).get("classname"), owner.get(m, {}).get("targetname"))
                for m in sorted(models - {0}))
            continue
        surface = groups.setdefault((name, order, "", None), x.Surface())
        before = len(surface.tri)
        project(x, bsp, surface, faces, origin, u_axis, v_axis, normal, [p[:2] for p in points],
                [np.array(c) for c in ((u0, v0), (u0, v1), (u1, v1), (u1, v0))])
        row["triangles"] = len(surface.tri) - before
        if not row["triangles"]:
            row["skip"] = "brak powierzchni pod czworokątem"


def decals(x, bsp, entities, groups, rows, faces_of, owner):
    """infodecal: texture size x $decalscale on the surface under its origin."""
    world = [f for f, (m, _) in faces_of.items() if m == 0 and drawable(bsp, f)]
    times = outputs()
    for index, entity in enumerate(entities):
        if entity.get("classname") != "infodecal":
            continue
        name = entity.get("texture", "").replace("\\", "/").lower()
        origin = np.array([float(v) for v in entity["origin"].split()])
        row = dict(kind="decal", id=index, material=name, pos=origin.round(1).tolist(), triangles=0)
        rows.append(row)
        group = entity.get("targetname", "")
        if group:
            row["late"] = group
            # It lands on what stands there at that moment.
            gone = {m for m, e in owner.items() if not standing(e, group, times)}
            best = nearest(bsp, {f: v for f, v in faces_of.items() if v[0] not in gone}, origin)
        else:
            best = nearest(bsp, faces_of, origin)
        if best:
            row["distance"] = round(float(best[0]), 1)
        if not best or best[0] > NEAR * 2:
            row["skip"] = "brak powierzchni do %g j. od punktu (Source też nie rysuje)" % (NEAR * 2)
            continue
        decal_on(x, bsp, entities, groups, row, faces_of, owner, world, name, origin, group, best)


def outputs():
    """{source name: {(target, input): earliest delay}} of the map's outputs."""
    times = {}
    for block in re.findall(r"\{([^{}]*)\}", mesh.lump(0).decode("latin1")):
        pairs = re.findall(r'"([^"]*)"\s*"([^"]*)"', block)
        source = times.setdefault(dict(pairs).get("targetname", ""), {})
        for key, value in pairs:
            part = value.split(",")
            if key.startswith("On") and len(part) >= 5:
                at = float(part[3] or 0)
                source[part[0], part[1]] = min(at, source.get((part[0], part[1]), at))
    return times


def standing(entity, group, times):
    """Whether a brush entity is switched on when ``group`` gets its Activate."""
    name, on = entity.get("targetname", ""), entity.get("StartDisabled") != "1"
    for source in times.values():
        at = source.get((group, "Activate"))
        if at is None or not name:
            continue
        # Outputs of one moment: the wall is removed after the decal is put on it.
        if not on and source.get((name, "Enable"), at) < at:
            on = True
        elif on and min(source.get((name, k), at) for k in ("Disable", "Kill", "Break")) < at:
            on = False
    return on


def decal_on(x, bsp, entities, groups, row, faces_of, owner, world, name, origin, group, best):
    """One infodecal on the surface ``best`` found by nearest()."""
    _, face, n = best
    model, offset = faces_of[face]
    on = None
    if model and group:
        # Drawn only while the brush stands where the map put it.
        on = next(i for i, e in enumerate(entities) if e.get("model") == "*%d" % model)
        row["on"] = "%s %s" % (owner[model].get("classname"), owner[model].get("targetname"))
    elif model and owner.get(model, {}).get("classname") in MOVING:
        row["skip"] = "na bryle ruchomej: %s %s" % (
            owner[model].get("classname"), owner[model].get("targetname"))
        return
    params = mesh._vmt_params(name) or {}
    image, _ = mesh._tex(params.get("$basetexture") or name)
    if image is None:
        row["skip"] = "brak tekstury"
        return
    half = np.array(image.size) * float(params.get("$decalscale") or 1) / 2
    down = np.array([0.0, 0.0, -1.0]) if abs(n[2]) < 0.7 else np.array([0.0, -1.0, 0.0])
    v_axis = unit(down - n * (down @ n))
    u_axis = np.cross(n, v_axis)    # right of a viewer facing the surface
    reach = float(np.linalg.norm(half)) + 16
    faces = []
    for f in (world if not model else [f for f, v in faces_of.items() if v[0] == model]):
        _, _, start, num, _, di, _, _ = bsp.faces[f]
        pts = bsp.surf[start:start + num] + offset
        if np.any(pts.min(0) > origin + reach + 64 * (di >= 0)) or \
                np.any(pts.max(0) < origin - reach - 64 * (di >= 0)):
            continue
        facing = unit(bsp.normal(f)) @ n
        depth = abs((origin - pts[0]) @ unit(bsp.normal(f)))
        if f == face or (facing > 0.99 and depth < NEAR) or (di >= 0 and facing > 0.7):
            faces.append(f)
    surface = groups.setdefault((name, 0, group, on), x.Surface())
    before = len(surface.tri)
    corners = [np.array(c) * half for c in ((-1, -1), (-1, 1), (1, 1), (1, -1))]
    project(x, bsp, surface, faces, origin, u_axis, v_axis, n, corners,
            [np.array(c) for c in ((0, 0), (0, 1), (1, 1), (1, 0))], offset=offset, wrap=True)
    row["triangles"] = len(surface.tri) - before
    if not row["triangles"]:
        row["skip"] = "nic nie zostało po przycięciu"


def material_mode(name, params):
    """Match the effective VMT, including patched shader names."""
    key = name
    shader = None
    for _ in range(8):
        raw = mesh._material_file(key + ".vmt") if key else None
        if not raw:
            break
        shader, values = mesh._parse_vmt(raw.decode("latin1"))
        if shader != "patch":
            break
        key = mesh._cleanpath(values.get("include"))
    if mesh._switch(params, "$additive"):
        return shader, "add_alpha" if mesh._switch(params, "$translucent") else "add"
    if shader == "decalmodulate" or mesh._switch(params, "$mod2x"):
        return shader, "mod2x"
    return shader, None


def texture(name, params, mode):
    image, why = mesh._tex(params.get("$basetexture") or name)
    if image is None:
        raise SystemExit("brak tekstury %s: %s" % (name, why))
    image = image.convert("RGBA")
    if mode != "mod2x":
        return image
    # Raw VTF bytes, not sRGB colour. Bake the mask into a linear factor
    # so filtering and mip generation stay neutral outside the decal.
    # DXT encodes uniform middle grey as e.g. (132,130,132) or (123,125,123).
    from PIL import Image
    data = np.asarray(image, dtype=np.float32)
    rgb = data[..., :3]
    neutral = np.max(np.abs(rgb - 127.5), axis=2) <= 5
    factor = 1 + (2 * rgb / 255 - 1) * (data[..., 3:] / 255)
    factor[neutral] = 1
    return Image.fromarray(np.minimum(255, np.rint(128 * factor)).astype(np.uint8))


def refresh_materials(level):
    """Only update VMT blend metadata and previously lossy modulation images.
    The existing part order fixes the numbers of UE material instances.
    """
    base = OUT.parent / (level.tag + "Decals")
    path = base / "decals.json"
    if base.is_symlink() or path.is_symlink():
        raise RuntimeError(f"Private copy required: {base}")
    doc = json.loads(path.read_text())
    mesh.b = (mesh.root / level.bsp).read_bytes()
    mesh._vtfcache.clear()
    touched = collections.Counter()
    for key, info in doc["textures"].items():
        name = info["source"]
        params = mesh._vmt_params(name) or {}
        shader, mode = material_mode(name, params)
        if not mode:
            continue
        if info["shader"] != shader:
            raise RuntimeError(f"Shader mismatch in {path}: {name}")
        info["blend"] = mode
        touched[mode] += 1
        if mode == "mod2x":
            png = base / "textures" / (key + ".png")
            image = texture(name, params, mode)
            if list(image.size) != info["size"]:
                raise RuntimeError(f"Texture size mismatch: {png}")
            tmp = png.with_suffix(".tmp")
            image.save(tmp, format="PNG")
            if tmp.read_bytes() != png.read_bytes():
                tmp.replace(png)
            else:
                tmp.unlink()
    if touched:
        text = json.dumps(doc, ensure_ascii=False, indent=1)
        if text != path.read_text():
            tmp = path.with_suffix(".tmp")
            tmp.write_text(text)
            tmp.replace(path)
        print(level.name, dict(touched))
    return bool(touched)


def export():
    if not (Path(os.environ["RB_HOST"]).expanduser() / ".ashen-l00-sandbox").is_file():
        raise SystemExit("RB_HOST nie wskazuje oznaczonej lokalnej kopii")
    x = load()
    (OUT / "textures").mkdir(parents=True, exist_ok=True)
    bsp = x.Bsp()
    entities = x.entities()
    faces_of, owner = brush_owners(bsp, entities)
    rows, groups = [], {}
    overlays(x, bsp, groups, rows, faces_of, owner)
    decals(x, bsp, entities, groups, rows, faces_of, owner)

    import actors
    f = actors.init()
    f.j["asset"]["generator"] = f"Ashen Reborn {NAME} decals (local RB_HOST)"
    plain = f.material("plain", None)
    parts, textures, slots = [], {}, []
    # The late ones follow, so the others keep their numbers.
    for (name, order, group, on), surface in sorted(groups.items(), key=lambda g: (g[0][2], g[0][:2], g[0][3] or 0)):
        if not surface.tri:
            continue
        params = mesh._vmt_params(name) or {}
        tag = "T_" + re.sub("[^A-Za-z0-9]+", "_", name)
        uv = np.array(surface.uv)
        if tag not in textures:
            shader, mode = material_mode(name, params)
            image = texture(name, params, mode)
            image.save(OUT / "textures" / (tag + ".png"))
            textures[tag] = dict(source=name, shader=shader, size=list(image.size), wrap=False)
            if mode:
                textures[tag]["blend"] = mode
        textures[tag]["wrap"] |= bool(uv.min() < -.01 or uv.max() > 1.01)
        tint = [1.0, 1.0, 1.0]
        color = re.findall(r"[0-9.]+", str(params.get("$color") or ""))
        if len(color) == 3:
            tint = [float(v) for v in color]
        key = "Decal_%03d" % len(parts)
        actors.new(f, key)
        f.part(mesh.gl(np.array(surface.pos)), uv, surface.tri, plain)
        parts.append(dict(mesh=key, texture=tag, source=name, order=order, tint=tint,
                          unlit=textures[tag]["shader"] == "unlitgeneric", triangles=len(surface.tri)))
        if group:
            parts[-1]["late"] = group
            # The mesh is in world space: this Source position is the UE origin.
            slots.append(dict(entity=None, cls="infodecal", name=group, model="", pos=[1408.0, 320.0, -416.0],
                              angles=[0, 0, 0], hidden=True, toggle=True, mesh=key, splinter=False, debris="",
                              mins=[0, 0, 0], maxs=[0, 0, 0], replaces=[], order=order, on=on,
                              asset="/Game/%sDecals/Decals/StaticMeshes/%s.%s" % (TAG, key, key)))

    glb = OUT / "Decals.glb"
    f.save(str(glb) + ".part")
    os.replace(str(glb) + ".part", glb)
    (OUT / "decals.json").write_text(json.dumps(
        dict(version=1, parts=parts, textures=textures, rows=rows, slots=slots), ensure_ascii=False, indent=1))

    summary = collections.Counter((r["kind"], r.get("skip", "wczytana").split(" (")[0].split(":")[0])
                                  for r in rows)
    for key, count in sorted(summary.items()):
        print("%-8s %-60s %d" % (key[0], key[1], count))
    print("%sDecals rows=%d meshes=%d (po Activate %d) textures=%d triangles=%d" %
          (TAG, len(rows), len(parts), len(slots), len(textures), sum(p["triangles"] for p in parts)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--materials", nargs="*", help="refresh existing decals by map, default all after L00")
    parser.add_argument("--tags", type=Path, help="save tags for incremental UE import")
    args = parser.parse_args()
    if args.materials is None:
        export()
    else:
        if not (mesh.root.parent / ".ashen-l00-sandbox").is_file():
            raise SystemExit("RB_HOST nie wskazuje oznaczonej lokalnej kopii")
        levels = {x.name: x for x in LEVELS[1:]}  # L00 has its own Extras pipeline
        chosen = [levels[key.upper()] for key in args.materials or levels]
        tags = [level.tag for level in chosen if refresh_materials(level)]
        if args.tags:
            args.tags.write_text(" ".join(tags))
