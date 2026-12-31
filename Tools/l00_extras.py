"""Export the L00 surfaces and objects which no other exporter draws.

info_overlay (lump 45), infodecal, the world faces textured with visible
"tools/" materials (Source draws them black or white), the item_crate and the
unlit skin of the spider lamps. Writes Private/L00Extras/{Extras.glb,
extras.json,textures/}. Geometry uses the same Source -> UE conversion as the
world (Tools/mesh.py). Game data stays local.

  RB_HOST=<marked copy> RB_PBR=<dir> python3 Tools/l00_extras.py
"""
from __future__ import annotations

import collections
import json
import math
import os
from pathlib import Path
import re
import struct

import numpy as np

import actors
import mesh
import model

PROJECT = Path(__file__).resolve().parents[1]
OUT = PROJECT / "Private" / "L00Extras"
# Overlays lie this far above their surface (Source units).
LIFT = 0.25
DARK_SKIN = 2  # CR_SpiderLight: the unlit lamp
SPIDER = "models/props/archi/cr/lightsrc/cr_spiderlight.mdl"


def entities():
    text = mesh.lump(0).decode("latin1")
    return [dict(re.findall(r'"([^"]*)"\s*"([^"]*)"', block))
            for block in re.findall(r"\{([^{}]*)\}", text)]


def game(p):
    """Source position to UE centimetres (Ashen02.cpp Game())."""
    return [(p[0] - 1408.0) * 2.54, (320.0 - p[1]) * 2.54, (p[2] + 416.0) * 2.54]


class Bsp:
    def __init__(self):
        strings = mesh.lump(43)
        names = [strings[i:].split(b"\0")[0].decode("latin1").lower()
                 for i, in mesh.items(44, "i")]
        self.tex = [(names[i], w, h) for i, w, h in mesh.items(2, "12xiii8x")]
        self.infos = mesh.items(6, "8f56xii")
        vertices = np.frombuffer(mesh.lump(3), "<f4").reshape(-1, 3)
        edges = np.frombuffer(mesh.lump(12), "<u2").reshape(-1, 2)
        se = np.frombuffer(mesh.lump(13), "<i4")
        self.surf = vertices[edges[abs(se), (se < 0).astype(int)]].astype(float)
        self.planes = np.array(mesh.items(1, "4f4x"))[:, :3]
        self.faces = mesh.items(7, "HBxihhh2x4xif28x")
        self.disp = np.frombuffer(mesh.lump(33), "<f4").reshape(-1, 5)
        self.world = mesh.items(14, "9f4i")[0][-1]

    def normal(self, face):
        """Facing normal. planenum already names the facing plane of the pair;
        the side byte must not flip it again."""
        return np.array(self.planes[self.faces[face][0]], dtype=float)

    def triangles(self, face):
        """(n,3,3) drawn triangles of a face; displacements are tessellated."""
        _, _, start, num, _, di, _, _ = self.faces[face]
        pts = self.surf[start:start + num]
        if di >= 0 and num == 4:
            x, y, z, at, _, power = struct.unpack_from("<3f3i", mesh.lump(26), di * 176)
            pts = np.roll(pts, -np.argmin(np.linalg.norm(pts - [x, y, z], axis=1)), axis=0)
            size = 2 ** power + 1
            vx, vy = np.meshgrid(np.linspace(0, 1, size), np.linspace(0, 1, size))
            a, c = vx.ravel()[:, None], vy.ravel()[:, None]
            pts = (1 - a) * ((1 - c) * pts[0] + c * pts[1]) + a * ((1 - c) * pts[3] + c * pts[2])
            dv = self.disp[at:at + size * size]
            pts = pts + dv[:, :3] * dv[:, 3:4]
            ind = np.arange(size * size).reshape(size, size)[:-1, :-1].ravel()
            tri = (ind[:, None] + [0, 1, size + 1, 0, size + 1, size]).reshape(-1, 3)
            return pts[tri]
        return np.array([pts[[0, k, k + 1]] for k in range(1, len(pts) - 1)])


def clip(polygon, a, b):
    """Keep the part of a 2D polygon left of the edge a -> b."""
    def side(p):
        return (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])
    out = []
    for i, p in enumerate(polygon):
        q = polygon[(i + 1) % len(polygon)]
        s, t = side(p), side(q)
        if s >= 0:
            out.append(p)
        if (s > 0 > t) or (s < 0 < t):
            out.append(p + (q - p) * (s / (s - t)))
    return out


def barycentric(p, a, b, c):
    m = np.array([b - a, c - a]).T
    u, v = np.linalg.solve(m, p - a)
    return np.array([1 - u - v, u, v])


class Surface:
    def __init__(self):
        self.pos, self.uv, self.tri = [], [], []

    def add(self, points, uvs, normal):
        base = len(self.pos)
        self.pos.extend(points)
        self.uv.extend(uvs)
        for k in range(1, len(points) - 1):
            tri = [base, base + k, base + k + 1]
            cross = np.cross(points[k] - points[0], points[k + 1] - points[0])
            if np.linalg.norm(cross) < 1e-4:
                continue
            # Same winding rule as the world meshes (Tools/mesh.py).
            if cross @ normal < 0:
                tri = [tri[0], tri[2], tri[1]]
            self.tri.append(tri)


def project(bsp, surface, faces, origin, u_axis, v_axis, corners, corner_uvs):
    """Clip the quad (given in the u/v basis) onto the triangles of faces."""
    normal = np.cross(u_axis, v_axis)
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
    for face in faces:
        front = bsp.normal(face)
        for tri in bsp.triangles(face):
            n = np.cross(tri[1] - tri[0], tri[2] - tri[0])
            if np.linalg.norm(n) < 1e-6:
                continue
            n /= np.linalg.norm(n)
            if n @ front < 0:
                n = -n
            # Plane coordinates of the triangle in the overlay basis.
            basis = np.array([u_axis, v_axis, n]).T
            if abs(np.linalg.det(basis)) < 0.05:
                continue
            local = np.linalg.solve(basis, (tri - origin).T).T
            flat = [p[:2] for p in local]
            if (flat[1][0] - flat[0][0]) * (flat[2][1] - flat[0][1]) - \
                    (flat[1][1] - flat[0][1]) * (flat[2][0] - flat[0][0]) < 0:
                flat = flat[::-1]
            for q, t in quads:
                poly = flat
                for k in range(3):
                    poly = clip(poly, q[k], q[(k + 1) % 3])
                    if len(poly) < 3:
                        break
                if len(poly) < 3:
                    continue
                points, uvs = [], []
                for p in poly:
                    w = barycentric(p, *q)
                    uvs.append(w @ np.array(t))
                    # Height of the triangle plane at this point.
                    base = origin + u_axis * p[0] + v_axis * p[1]
                    lift = ((tri[0] - base) @ n) / (normal @ n) if abs(normal @ n) > 0.05 else 0.0
                    points.append(base + normal * lift + n * LIFT)
                surface.add(points, uvs, n)


def overlays(bsp, groups, rows):
    raw = mesh.lump(45)
    for k in range(len(raw) // 352):
        record = raw[k * 352:(k + 1) * 352]
        _, tid, count = struct.unpack_from("<ihH", record, 0)
        count &= 0x3FFF
        faces = struct.unpack_from("<64i", record, 8)[:count]
        u0, u1, v0, v1 = struct.unpack_from("<4f", record, 264)
        points = np.array(struct.unpack_from("<12f", record, 280)).reshape(4, 3)
        origin = np.array(struct.unpack_from("<3f", record, 328))
        normal = np.array(struct.unpack_from("<3f", record, 340))
        normal /= np.linalg.norm(normal)
        # vbsp stores the U axis in the z components of the first three points
        # and the V flip flag in the fourth.
        u_axis = np.array([points[0][2], points[1][2], points[2][2]])
        u_axis /= np.linalg.norm(u_axis)
        v_axis = np.cross(normal, u_axis)
        v_axis /= np.linalg.norm(v_axis)
        if points[3][2] == 1:
            v_axis = -v_axis
        name = mesh.original_name(bsp.tex[bsp.infos[tid][-1]][0])
        surface = groups.setdefault(name, Surface())
        before = len(surface.tri)
        project(bsp, surface, faces, origin, u_axis, v_axis,
                [p[:2] for p in points],
                [np.array(c) for c in ((u0, v0), (u0, v1), (u1, v1), (u1, v0))])
        rows.append(dict(kind="overlay", id=k, material=name, faces=count,
                         pos=origin.round(1).tolist(), triangles=len(surface.tri) - before))


def decals(bsp, groups, rows):
    """infodecal: a square of texture size x $decalscale on the nearest face."""
    for index, entity in enumerate(entities()):
        if entity.get("classname") != "infodecal":
            continue
        name = entity.get("texture", "").replace("\\", "/").lower()
        origin = np.array([float(x) for x in entity["origin"].split()])
        params = mesh._vmt_params(name) or {}
        image, _ = mesh._tex(params.get("$basetexture") or name)
        scale = float(params.get("$decalscale") or 1)
        half = np.array(image.size if image else (64, 64)) * scale / 2
        best = None
        for face in range(bsp.world):
            _, _, _, num, tid, di, _, _ = bsp.faces[face]
            if num < 3 or bsp.infos[tid][-2] & 0x86 or bsp.tex[bsp.infos[tid][-1]][0].startswith("tools/"):
                continue
            for tri in bsp.triangles(face):
                n = bsp.normal(face)
                distance = (origin - tri[0]) @ n
                if abs(distance) > 8:
                    continue
                q = origin - n * distance
                area = np.linalg.norm(np.cross(tri[1] - tri[0], tri[2] - tri[0]))
                parts = sum(np.linalg.norm(np.cross(tri[i] - q, tri[(i + 1) % 3] - q)) for i in range(3))
                if parts <= area * 1.001 and (best is None or abs(distance) < best[0]):
                    best = (abs(distance), face, n)
        row = dict(kind="decal", id=index, material=name, pos=origin.round(1).tolist(), triangles=0)
        rows.append(row)
        if not best:
            continue
        _, face, n = best
        down = np.array([0.0, 0.0, -1.0]) if abs(n[2]) < 0.9 else np.array([0.0, -1.0, 0.0])
        v_axis = down - n * (down @ n)
        v_axis /= np.linalg.norm(v_axis)
        u_axis = np.cross(v_axis, n)
        # Neighbouring coplanar world faces take their share of the square.
        flat = [f for f in range(bsp.world)
                if bsp.faces[f][3] >= 3 and bsp.normal(f) @ n > 0.99
                and abs((origin - bsp.surf[bsp.faces[f][2]]) @ n) < 4
                and np.linalg.norm(bsp.surf[bsp.faces[f][2]:bsp.faces[f][2] + bsp.faces[f][3]].mean(0) - origin) < 600]
        surface = groups.setdefault(name, Surface())
        before = len(surface.tri)
        corners = [np.array(c) * half for c in ((-1, -1), (-1, 1), (1, 1), (1, -1))]
        project(bsp, surface, flat, origin, u_axis, v_axis, corners,
                [np.array(c) for c in ((0, 0), (0, 1), (1, 1), (1, 0))])
        row["triangles"] = len(surface.tri) - before


def tool_faces(bsp, rows):
    """World and brush faces with a tools texture which Source does draw."""
    colours = {"tools/toolsblack": "black", "tools/toolsblack_arkane": "black",
               "tools/toolswhite_arkane": "white"}
    groups = {}
    # Model 88 is the black block on the tutorial rope; Bridge never moves it
    # (no drawable face in Tools/entities_export.py), it is listed, not drawn.
    for face in range(bsp.world):
        _, _, _, num, tid, _, _, _ = bsp.faces[face]
        *_, flags, j = bsp.infos[tid]
        colour = colours.get(bsp.tex[j][0])
        if not colour or flags & 0x86 or num < 3:
            continue
        surface = groups.setdefault(colour, Surface())
        n = bsp.normal(face)
        for tri in bsp.triangles(face):
            surface.add(list(tri), [np.array((0.0, 0.0))] * 3, n)
        rows.append(dict(kind="tool", id=face, material=bsp.tex[j][0],
                         pos=bsp.triangles(face).reshape(-1, 3).mean(0).round().tolist()))
    return groups


def png(image, path):
    image.convert("RGBA").save(path)


def export():
    if not (Path(os.environ["RB_HOST"]).expanduser() / ".ashen-l00-sandbox").is_file():
        raise SystemExit("RB_HOST nie wskazuje oznaczonej lokalnej kopii")
    (OUT / "textures").mkdir(parents=True, exist_ok=True)
    bsp = Bsp()
    rows, decal_groups = [], {}
    overlays(bsp, decal_groups, rows)
    decals(bsp, decal_groups, rows)
    f = actors.init()
    f.j["asset"]["generator"] = "Ashen Reborn L00 extras (local RB_HOST)"
    parts = []

    def emit(key, surface, material):
        actors.new(f, key)
        f.part(mesh.gl(np.array(surface.pos)), np.array(surface.uv), surface.tri, material)

    plain = f.material("plain", None)
    for name, surface in sorted(decal_groups.items()):
        if not surface.tri:
            continue
        params = mesh._vmt_params(name) or {}
        image, why = mesh._tex(params.get("$basetexture") or name)
        if image is None:
            raise SystemExit("brak tekstury %s: %s" % (name, why))
        key = "Decal_%02d" % sum(p["kind"] == "decal" for p in parts)
        tag = re.sub("[^A-Za-z0-9]+", "_", name)
        png(image, OUT / "textures" / (tag + ".png"))
        emit(key, surface, plain)
        parts.append(dict(mesh=key, kind="decal", texture=tag, source=name,
                          alphatest=bool(params.get("$alphatest"))))
    for colour, surface in sorted(tool_faces(bsp, rows).items()):
        key = "Tool_" + colour
        emit(key, surface, plain)
        parts.append(dict(mesh=key, kind="tool", colour=colour))

    # item_crate: a pickup container the plugin does not report.
    instances, cache = [], {}

    def prop(key, path, skin_names=None):
        _, _, vertices, meshes, dirs = model.data(path)
        actors.new(f, key)
        for label, faces in meshes:
            material, _ = actors.dress(f, (skin_names or {}).get(label, label), dirs, path, cache, "Extra_")
            f.part(mesh.gl(vertices[:, 4:7], (0, 0, 0)), vertices[:, 10:12], faces, material)
        parts.append(dict(mesh=key, kind="prop", source=path))

    crates = {}
    for index, entity in enumerate(entities()):
        if entity.get("classname") != "item_crate":
            continue
        path = entity["model"].replace("\\", "/").lower()
        if path not in crates:
            crates[path] = "Crate_%02d" % len(crates)
            prop(crates[path], path)
        origin = [float(x) for x in entity["origin"].split()]
        p, y, r = [float(x) for x in entity.get("angles", "0 0 0").split()]
        instances.append(dict(mesh=crates[path], pos=game(origin), rot=[-p, -y, r]))
        rows.append(dict(kind="item_crate", id=index, material=path, pos=origin))

    # Static spider lamps with the unlit skin: the Detail actor at that place
    # gets the material of this mesh.
    replaced = []
    g = mesh.lump(35)
    offset, length = struct.unpack_from("<ii", g, 16)  # as actors.props()
    sprp = mesh.b[offset:offset + length]
    count = struct.unpack_from("<i", sprp, 0)[0]
    p = 4 + 128 * count
    names = [sprp[4 + 128 * i:132 + 128 * i].split(b"\0")[0].decode("latin1").lower().replace("\\", "/")
             for i in range(count)]
    p += 4 + 2 * struct.unpack_from("<i", sprp, p)[0]
    total = struct.unpack_from("<i", sprp, p)[0]
    p += 4
    stride = (len(sprp) - p) // total
    detail = json.loads((PROJECT / "Private/props.json").read_text())["paths"].get(SPIDER)
    for i in range(total):
        q = p + i * stride
        x, y, z, pitch, yaw, roll, kind = struct.unpack_from("<6fH", sprp, q)
        skin = struct.unpack_from("<i", sprp, q + 32)[0]
        if names[kind] != SPIDER or skin != DARK_SKIN or not detail:
            continue
        if "Lamp_dark" not in {part["mesh"] for part in parts}:
            prop("Lamp_dark", SPIDER, {"cr_spiderlight": "cr_spiderlight_skin2"})
        replaced.append([detail, game((x, y, z))])
        rows.append(dict(kind="skin", id=i, material="CR_SpiderLight skin 2", pos=[x, y, z]))

    glb = OUT / "Extras.glb"
    f.save(str(glb) + ".part")
    os.replace(str(glb) + ".part", glb)
    manifest = dict(version=1, parts=parts, instances=instances, replaced=replaced, rows=rows)
    (OUT / "extras.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1))
    kinds = collections.Counter(r["kind"] for r in rows)
    empty = [r for r in rows if r.get("triangles") == 0]
    print("L00Extras", dict(kinds), "meshes=%d instances=%d bez_geometrii=%d" %
          (len(parts), len(instances), len(empty)))


if __name__ == "__main__":
    export()
