#!/usr/bin/env python3
"""Kolizja świata dla UE: Private/Collision/<MAPA>.bin (czyta AshenWorldCollision.h).

To, po czym chodzi gracz w Source (maska MASK_PLAYERSOLID 0x201400b), a nie siatka grafiki:
bryły świata z BSP (także playerclip i kraty), displacementy, statyczne propy (solid 6 = .phy,
solid 2 = pudełko modelu), woda, drabiny i osobno ruchome encje z bryłą (geometria lokalna).
Układ pliku: jednostki Source (czytnik przelicza na cm UE). Dane gry, nie publikować.

  python3 -I Tools/world_collision.py [--maps L00,L01_A] [--out katalog] [--jobs 4]

Format (little endian), "AWC1", u32 wersja:
  napisy materiałów: u16 n, (u16 len, utf8)*
  świat: u32 n, BRYŁA*       (rodzaj 0 brush, 1 część .phy propa, 2 pudełko propa)
  woda:  u32 n, BRYŁA*
  siatki (displacementy): u32 n, (u16 materiał, u32 nv, 3f*nv, u32 nt, 3H*nt)*
  drabiny: u32 n, (3f dół, 3f góra, u32 nr encji)*      zejścia: u32 n, 3f*
  encje: u32 n, (u32 nr w lumpie, u32 id Hammera, str klasa, str nazwa, str model,
                 3f origin, 3f angles, u16 flagi, u16 nb, BRYŁA*)*   bryły w układzie encji
  BRYŁA = u8 rodzaj, u32 zawartość, u16 nv, 3f*nv, u16 nf, (4f płaszczyzna, u16 materiał, u8 k, H*k)*
  flagi encji: 1 = na starcie bez kolizji (Solidity 1, StartDisabled, debris)
"""
import argparse
import collections
import math
import multiprocessing
import os
import re
import struct
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Tools/oryginal"))
sys.path.insert(0, str(ROOT / "Tools"))
import dane_lib  # noqa: E402
import disp_grid  # noqa: E402
import entlump  # noqa: E402
from dane_lib import Bsp, ed, kd, keyvalues, static_props, vpk  # noqa: E402

PLAYER_MASK = 0x201400B          # fizyka-2 §6.1
WATER_MASK = 0x30                # CONTENTS_WATER | CONTENTS_SLIME
NOT_SOLID_CLASSES = ("trigger_", "func_illusionary", "func_smokevolume", "func_mm_avoidsimplify",
                     "func_clip_vphysics", "func_areaportal", "func_dustmotes", "func_dustcloud",
                     "func_precipitation", "func_occluder", "func_fish_pool", "func_water_analog")
# Propy-encje z kolizją dla gracza. Przedmioty do podniesienia i postacie nie są światem.
PROP_CLASSES = ("prop_dynamic", "prop_dynamic_override", "prop_physics", "prop_physics_override",
                "prop_physics_multiplayer", "prop_door_rotating", "prop_door_free_rotating", "prop_trap")


# ---------- pliki gry w kolejności silnika ----------
def game_file(key):
    """Bajty 'materials/x.vmt' albo None: katalogi modów z gameinfo, potem VPK."""
    for folder in dane_lib.search_paths():
        p = dane_lib.GAME / folder / key
        if p.is_file():
            return p.read_bytes()
    full = "mm/" + key
    return vpk().get(full) if full in vpk().files else None


class Surfaces:
    """Nazwa tekstury BSP -> $surfaceprop z VMT (łatki 'patch' z paku mapy też)."""

    def __init__(self, bsp):
        self.pak = bsp.pak()
        self.names = {n.lower().replace("\\", "/"): n for n in self.pak.namelist()} if self.pak else {}
        self.cache, self.table, self.index = {}, [], {}

    def add(self, name):
        name = name or "default"
        if name not in self.index:
            self.index[name] = len(self.table)
            self.table.append(name)
        return self.index[name]

    def _vmt(self, key):
        if key in self.names:
            return self.pak.read(self.names[key])
        return game_file(key)

    def prop(self, key, depth=0):
        raw = self._vmt(key)
        if raw is None or depth > 4:
            return None
        tree = keyvalues(raw.decode("latin1"))
        if not tree or not isinstance(tree[0][1], list):
            return None
        shader, body = tree[0][0].lower(), tree[0][1]
        flat = kd(body)
        if shader == "patch":
            for sect in ("replace", "insert"):
                if isinstance(flat.get(sect), list) and "$surfaceprop" in kd(flat[sect]):
                    return kd(flat[sect])["$surfaceprop"].lower()
            inc = str(flat.get("include", "")).lower().replace("\\", "/")
            return self.prop(inc, depth + 1) if inc else None
        value = flat.get("$surfaceprop")
        return value.lower() if isinstance(value, str) else None

    def material(self, texture):
        if texture not in self.cache:
            self.cache[texture] = self.add(self.prop("materials/%s.vmt" % texture))
        return self.cache[texture]


# ---------- geometria ----------
def clip_polygon(points, normal, dist, eps=0.01):
    """Część wielokąta po stronie n·p <= d."""
    d = [sum(a * b for a, b in zip(normal, p)) - dist for p in points]
    out = []
    for i, p in enumerate(points):
        j = (i + 1) % len(points)
        if d[i] <= eps:
            out.append(p)
        if (d[i] > eps and d[j] < -eps) or (d[i] < -eps and d[j] > eps):
            t = d[i] / (d[i] - d[j])
            out.append(tuple(a + (b - a) * t for a, b in zip(p, points[j])))
    return out


def big_quad(normal, dist, size=131072.0):
    n = np.array(normal, float)
    helper = np.array((0.0, 0.0, 1.0)) if abs(n[2]) < 0.9 else np.array((1.0, 0.0, 0.0))
    u = np.cross(helper, n)
    u /= np.linalg.norm(u)
    v = np.cross(n, u)
    o = n * dist
    return [tuple(o + size * (a * u + b * v)) for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1))]


class Hull:
    """Wypukła bryła: wierzchołki i ściany (płaszczyzna, materiał, indeksy)."""

    def __init__(self):
        self.verts, self.faces, self._ids = [], [], {}

    def vertex(self, p):
        key = tuple(int(round(c * 16)) for c in p)          # 1/16 j. = 1,6 mm
        if key not in self._ids:
            self._ids[key] = len(self.verts)
            self.verts.append(tuple(float(c) for c in p))
        return self._ids[key]

    def face(self, normal, dist, surface, points):
        ids = []
        for p in points:
            i = self.vertex(p)
            if i not in ids:
                ids.append(i)
        if len(ids) >= 3:
            self.faces.append((tuple(normal), float(dist), surface, ids))

    def good(self):
        if len(self.verts) < 4 or len(self.faces) < 4:
            return False
        v = np.array(self.verts)
        s = np.linalg.svd(v - v.mean(0), compute_uv=False)
        return s[-1] > 0.05                                  # płaska bryła nie ma objętości

    def record(self, kind, contents):
        out = [struct.pack("<BIH", kind, contents & 0xFFFFFFFF, len(self.verts))]
        out += [struct.pack("<3f", *p) for p in self.verts]
        out.append(struct.pack("<H", len(self.faces)))
        for n, d, surface, ids in self.faces:
            out.append(struct.pack("<4fHB%dH" % len(ids), *n, d, surface, len(ids), *ids))
        return b"".join(out)


def box_hull(mins, maxs, surface, transform=None):
    h = Hull()
    corners = [np.array([(maxs if i >> a & 1 else mins)[a] for a in range(3)], float) for i in range(8)]
    for axis in range(3):
        for side in (0, 1):
            ids = [i for i in range(8) if (i >> axis & 1) == side]
            ids = [ids[0], ids[1], ids[3], ids[2]]
            pts = [corners[i] for i in ids]
            n = np.zeros(3)
            n[axis] = 1.0 if side else -1.0
            if transform:
                rot, origin = transform
                pts = [rot @ p + origin for p in pts]
                n = rot @ n
            h.face(n, float(n @ pts[0]), surface, pts)
    return h


# ---------- BSP ----------
class World:
    def __init__(self, bsp):
        self.b = bsp
        self.planes = [struct.unpack_from("<4f", bsp.lump(1), i) for i in range(0, len(bsp.lump(1)), 20)]
        self.brushes = [struct.unpack_from("<3i", bsp.lump(18), i) for i in range(0, len(bsp.lump(18)), 12)]
        self.sides = [struct.unpack_from("<Hhhh", bsp.lump(19), i) for i in range(0, len(bsp.lump(19)), 8)]
        self.nodes = [struct.unpack_from("<3i", bsp.lump(5), i) for i in range(0, len(bsp.lump(5)), 32)]
        leaf_size = 32 if bsp.lumps[10][2] >= 1 else 56
        self.leafs = [struct.unpack_from("<HH", bsp.lump(10), i + 24) for i in range(0, len(bsp.lump(10)), leaf_size)]
        self.leafbrushes = np.frombuffer(bsp.lump(17), "<u2")
        m = bsp.lump(14)
        self.models = [struct.unpack_from("<9f4i", m, i) for i in range(0, len(m), 52)]
        texinfo, texdata = bsp.lump(6), bsp.lump(2)
        strings, table = bsp.lump(43), bsp.lump(44)
        names = [strings[i:].split(b"\0", 1)[0].decode("latin1").lower().replace("\\", "/")
                 for i, in struct.iter_unpack("<i", table)]
        self.textures = []
        for i in range(0, len(texinfo), 96):
            t, = struct.unpack_from("<i", texinfo, i + 92)
            k, = struct.unpack_from("<i", texdata, t * 32 + 12)
            self.textures.append(names[k])
        self.surfaces = Surfaces(bsp)
        self.degenerate = collections.Counter()

    def model_brushes(self, index):
        """Numery brył modelu *index (0 = świat): liście pod jego węzłem głowy."""
        stack, found = [self.models[index][10]], set()
        while stack:
            node = stack.pop()
            if node >= 0:
                _, a, b = self.nodes[node]
                stack += [a, b]
            else:
                first, count = self.leafs[-1 - node]
                found.update(int(x) for x in self.leafbrushes[first:first + count])
        return sorted(found)

    def hull(self, index):
        first, count, _ = self.brushes[index]
        sides = self.sides[first:first + count]
        real = [s for s in sides if not s[3]]
        h = Hull()
        for planenum, texinfo, _, _ in real:
            x, y, z, d = self.planes[planenum]
            poly = big_quad((x, y, z), d)
            for other, _, _, bevel in sides:
                # płaszczyzny bevel niczego nie obcinają, a przy dużych współrzędnych float potrafiły zjeść ścianę
                if other == planenum or bevel:
                    continue
                ox, oy, oz, od = self.planes[other]
                poly = clip_polygon(poly, (ox, oy, oz), od)
                if len(poly) < 3:
                    break
            if len(poly) >= 3:
                surface = self.surfaces.material(self.textures[texinfo]) if texinfo >= 0 else self.surfaces.add("default")
                h.face((x, y, z), d, surface, poly)
        if not h.good():
            self.degenerate["brush"] += 1
            return None
        return h

    def displacements(self):
        """(materiał, wierzchołki, trójkąty) tak jak Tools/mesh.py, bez odsiewania tekstur."""
        b = self.b
        verts = np.frombuffer(b.lump(3), "<f4").reshape(-1, 3)
        edges = np.frombuffer(b.lump(12), "<u2").reshape(-1, 2)
        se = np.frombuffer(b.lump(13), "<i4")
        surf = verts[edges[abs(se), (se < 0).astype(int)]]
        disp = np.frombuffer(b.lump(33), "<f4").reshape(-1, 5)
        faces = b.lump(7)
        out, skipped = [], 0
        for i in range(self.models[0][12]):
            _, _, start, num, tid, di, _, _ = struct.unpack_from("<HBxihhh2x4xif28x", faces, i * 56)
            if di < 0 or num != 4:
                continue
            x, y, z, at, _, power, tess = struct.unpack_from("<3f4i", b.lump(26), di * 176)
            contents, = struct.unpack_from("<i", b.lump(26), di * 176 + 32)
            flags = tess & 0x7FFFFFFF if tess & 0x80000000 else 0
            if flags & 4 or not contents & PLAYER_MASK:       # SURF_NOHULL_COLL
                skipped += 1
                continue
            pts = surf[start:start + 4].astype(float)
            pts = np.roll(pts, -np.argmin(np.linalg.norm(pts - [x, y, z], axis=1)), axis=0)
            size = 2 ** power + 1
            vx, vy = np.meshgrid(np.linspace(0, 1, size), np.linspace(0, 1, size))
            a, c = vx.ravel()[:, None], vy.ravel()[:, None]
            pts = (1 - a) * ((1 - c) * pts[0] + c * pts[1]) + a * ((1 - c) * pts[3] + c * pts[2])
            dv = disp[at:at + size * size]
            pts = pts + dv[:, :3] * dv[:, 3:4]
            tri = disp_grid.triangles(size)
            cross = np.cross(pts[tri[:, 1]] - pts[tri[:, 0]], pts[tri[:, 2]] - pts[tri[:, 0]])
            good = np.linalg.norm(cross, axis=1) > 0.01
            self.degenerate["triangle"] += int((~good).sum())
            texinfo = tid
            surface = self.surfaces.material(self.textures[texinfo])
            out.append((surface, pts, tri[good]))
        return out, skipped


# ---------- propy ----------
def angle_matrix(angles):
    """AngleMatrix z Source: pitch, yaw, roll w stopniach."""
    p, y, r = (math.radians(a) for a in angles)
    sp, cp, sy, cy, sr, cr = math.sin(p), math.cos(p), math.sin(y), math.cos(y), math.sin(r), math.cos(r)
    return np.array(((cp * cy, sp * sr * cy - cr * sy, sp * cr * cy + sr * sy),
                     (cp * sy, sp * sr * sy + cr * cy, sp * cr * sy - sr * cy),
                     (-sp, sr * cp, cr * cp)))


def phy_parts(data):
    """[[(punkty, trójkąty)], surfaceprop] z .phy: liście IVPS w układzie modelu, j. Source."""
    size, _, count, _ = struct.unpack_from("<4i", data, 0)
    pos, parts, surfaces = size, [], []
    for _i in range(count):
        length, = struct.unpack_from("<i", data, pos)
        start, end = pos + 4, pos + 4 + length
        pos = end
        tag, ver, typ, ssize = struct.unpack_from("<4sHHI", data, start)
        base = start + 28
        if (tag, ver, typ) != (b"VPHY", 256, 0) or data[base + 44:base + 48] != b"IVPS":
            continue
        stack = [base + struct.unpack_from("<i", data, base + 32)[0]]
        seen = set()
        while stack:
            node = stack.pop()
            if node in seen or node < base or node + 28 > base + ssize:
                raise ValueError("zepsute drzewo IVPS")
            seen.add(node)
            right, offset = struct.unpack_from("<ii", data, node)
            if right:
                stack.extend((node + right, node + 28))
                continue
            ledge = node + offset
            verts = ledge + struct.unpack_from("<i", data, ledge)[0]
            n = struct.unpack_from("<H", data, ledge + 12)[0]
            tris = [struct.unpack_from("<H2xH2xH", data, t + 4) for t in range(ledge + 16, ledge + 16 * (n + 1), 16)]
            pts = {}
            for i in {i for t in tris for i in t}:
                a, b, c = struct.unpack_from("<3f", data, verts + i * 16)
                pts[i] = np.array((a, c, -b)) / 0.0254          # IVP m -> Source j.
            parts.append((pts, tris))
    text = data[pos:].decode("latin1", "replace")
    for m in re.finditer(r'"surfaceprop"\s+"([^"]*)"', text):
        surfaces.append(m[1].lower())
    return parts, (surfaces[0] if surfaces else "default")


class Models:
    def __init__(self):
        self.phy, self.box = {}, {}

    def parts(self, model):
        key = model[:-4] + ".phy"
        if key not in self.phy:
            raw = game_file(key)
            self.phy[key] = phy_parts(raw) if raw else None
        return self.phy[key]

    def bounds(self, model):
        if model not in self.box:
            raw = game_file(model)
            self.box[model] = (struct.unpack_from("<3f", raw, 104), struct.unpack_from("<3f", raw, 116)) if raw else None
        return self.box[model]

    def hulls(self, model, solid, surfaces, rot, origin):
        """[(rodzaj, Hull)] propa w układzie świata (albo lokalnym przy rot=I)."""
        if solid == 2:
            box = self.bounds(model)
            if not box:
                return []
            p = self.parts(model)
            surface = surfaces.add(p[1] if p else "default")
            # SOLID_BBOX w Source nie obraca pudełka razem z modelem
            return [(2, box_hull(np.array(box[0]) + origin, np.array(box[1]) + origin, surface))]
        p = self.parts(model)
        if not p:
            return []
        parts, name = p
        surface = surfaces.add(name)
        out = []
        for pts, tris in parts:
            world = {i: rot @ v + origin for i, v in pts.items()}
            h = Hull()
            centre = np.mean(list(world.values()), axis=0)
            done = []
            for t in tris:
                a, b, c = (world[i] for i in t)
                n = np.cross(b - a, c - a)
                length = np.linalg.norm(n)
                if length < 1e-4:
                    continue
                n = n / length
                if n @ (a - centre) < 0:
                    n, b, c = -n, c, b
                d = float(n @ a)
                if any(float(m @ n) > 0.99999 and abs(e - d) < 0.02 for m, e, *_ in done):
                    continue
                done.append((n, d))
                on = [v for v in world.values() if abs(float(n @ v) - d) < 0.02]
                mid = np.mean(on, axis=0)
                u = on[0] - mid
                u = u / (np.linalg.norm(u) or 1.0)
                w = np.cross(n, u)
                on.sort(key=lambda v: math.atan2(float((v - mid) @ w), float((v - mid) @ u)))
                h.face(n, d, surface, on)
            if h.good():
                out.append((1, h))
        return out


# ---------- mapa ----------
def vec(text, default=(0.0, 0.0, 0.0)):
    try:
        v = tuple(float(x) for x in str(text).split())
    except ValueError:
        return default
    return v if len(v) == 3 else default


def s(text):
    b = str(text).encode("utf-8")[:60000]
    return struct.pack("<H", len(b)) + b


def build(name, models, bsp=None, ents=None):
    """(bajty pliku, statystyki)."""
    t0 = time.time()
    if bsp is None:
        raw, source = dane_lib.map_bytes(name, original=False)
        bsp = Bsp(raw)
        lmp = entlump.loaded(name)
        ents = dane_lib.parse_entities(lmp[0].decode("latin1")) if lmp else bsp.entities()
    else:
        source = "podane"
    w = World(bsp)
    stats = collections.Counter()
    solid, water = [], []

    for i in w.model_brushes(0):
        contents = w.brushes[i][2]
        if not contents & (PLAYER_MASK | WATER_MASK):
            stats["brush_poza_maska"] += 1
            continue
        h = w.hull(i)
        if h is None:
            continue
        if contents & PLAYER_MASK:
            solid.append(h.record(0, contents))
            stats["brush"] += 1
            if contents & 0x10000 and not contents & 1:
                stats["playerclip"] += 1
        if contents & WATER_MASK:
            water.append(h.record(0, contents))
            stats["woda"] += 1

    meshes, skipped = w.displacements()
    stats["disp"], stats["disp_bez_kolizji"] = len(meshes), skipped
    stats["trojkaty"] = sum(len(t) for _, _, t in meshes)

    for model, origin, angles, _skin, mode, _flags in static_props(bsp)[0]:
        if mode == 0:
            stats["prop_bez_kolizji"] += 1
            continue
        hulls = models.hulls(model, mode, w.surfaces, angle_matrix(angles), np.array(origin))
        stats["prop_solid%d" % mode] += 1
        if not hulls:
            stats["prop_brak_bryly"] += 1
        for kind, h in hulls:
            solid.append(h.record(kind, 1))
            stats["czesci_propow"] += 1

    ladders, dismounts, moving = [], [], []
    for number, raw_entity in enumerate(ents):
        e = ed(raw_entity)
        cls, model = e.get("classname", ""), e.get("model", "").lower().replace("\\", "/")
        origin, angles = vec(e.get("origin", "0 0 0")), vec(e.get("angles", "0 0 0"))
        if cls == "func_useableladder":
            ladders.append(struct.pack("<6fI", *vec(e.get("point0", "")), *vec(e.get("point1", "")), number))
            continue
        if cls == "info_ladder_dismount":
            dismounts.append(struct.pack("<3f", *origin))
            continue
        records, flags = [], 0
        if model.startswith("*"):
            if cls == "func_water_analog":
                kinds = [(i, w.brushes[i][2]) for i in w.model_brushes(int(model[1:]))]
            elif cls.startswith(NOT_SOLID_CLASSES):
                continue
            else:
                kinds = [(i, w.brushes[i][2]) for i in w.model_brushes(int(model[1:]))
                         if w.brushes[i][2] & PLAYER_MASK]
            for i, contents in kinds:
                h = w.hull(i)
                if h:
                    records.append(h.record(0, contents))
            if cls == "func_brush" and (e.get("Solidity") == "1" or e.get("StartDisabled") == "1"):
                flags |= 1
        elif model.endswith(".mdl") and cls in PROP_CLASSES:
            mode = e.get("solid", "6")
            mode = int(mode) if mode.isdigit() else 6
            if mode == 0:
                continue
            if cls.startswith("prop_physics") and int(float(e.get("spawnflags", 0) or 0)) & 4:
                flags |= 1
            hulls = models.hulls(model, mode, w.surfaces, np.eye(3), np.zeros(3))
            records = [h.record(kind, 1) for kind, h in hulls]
        if not records:
            continue
        stats["encje"] += 1
        stats["bryly_encji"] += len(records)
        moving.append(struct.pack("<II", number, int(e.get("id", 0) or 0)) + s(cls) + s(e.get("targetname", ""))
                      + s(model) + struct.pack("<6f2H", *origin, *angles, flags, len(records)) + b"".join(records))

    stats["zdegenerowane_bryly"] = w.degenerate["brush"]
    stats["zdegenerowane_trojkaty"] = w.degenerate["triangle"]
    stats["drabiny"] = len(ladders)

    out = [struct.pack("<4sIH", b"AWC1", 1, len(w.surfaces.table))] + [s(n) for n in w.surfaces.table]
    for records in (solid, water):
        out.append(struct.pack("<I", len(records)))
        out += records
    out.append(struct.pack("<I", len(meshes)))
    for surface, pts, tri in meshes:
        out.append(struct.pack("<HI", surface, len(pts)) + np.asarray(pts, "<f4").tobytes()
                   + struct.pack("<I", len(tri)) + np.asarray(tri, "<u2").tobytes())
    for records in (ladders, dismounts, moving):
        out.append(struct.pack("<I", len(records)))
        out += records
    blob = b"".join(out)
    stats["bajty"] = len(blob)
    stats["ms"] = int((time.time() - t0) * 1000)
    stats["materialy"] = len(w.surfaces.table)
    return blob, dict(stats, zrodlo=source)


def one(job):
    name, out = job
    blob, stats = build(name.lower(), Models())
    (Path(out) / (name + ".bin")).write_bytes(blob)
    return name, stats


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--maps", help="lista map po przecinku; domyślnie wszystkie z Bridge/maps.h")
    ap.add_argument("--out", default=str(ROOT / "Private/Collision"))
    ap.add_argument("--jobs", type=int, default=4)
    args = ap.parse_args()
    known = re.findall(r'ASHEN_MAP\("([^"]+)"', (ROOT / "Bridge/maps.h").read_text("utf-8"))
    names = args.maps.split(",") if args.maps else known
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    with multiprocessing.Pool(min(args.jobs, 6, len(names))) as pool:
        for name, st in pool.imap(one, [(n, str(out)) for n in names]):
            print("%-7s brył %5d (playerclip %3d, woda %3d) propy %4d/%4d cz. disp %3d (%6d tr.) encje %3d/%4d drab. %2d "
                  "degen %d/%d bez bryły %d  %7.0f KiB  %5d ms" % (
                      name, st.get("brush", 0), st.get("playerclip", 0), st.get("woda", 0),
                      st.get("prop_solid6", 0) + st.get("prop_solid2", 0), st.get("czesci_propow", 0),
                      st.get("disp", 0), st.get("trojkaty", 0), st.get("encje", 0), st.get("bryly_encji", 0),
                      st.get("drabiny", 0), st.get("zdegenerowane_bryly", 0), st.get("zdegenerowane_trojkaty", 0),
                      st.get("prop_brak_bryly", 0), st["bajty"] / 1024, st["ms"]), flush=True)
    print("czas %.1f s" % (time.time() - t0))


if __name__ == "__main__":
    main()
