#!/usr/bin/env python3
"""Roślinność map z ich własnych danych: Private/<Tag>Veg/{veg.bin,meta.json} (AshenVeg.h).

Gęstość daje klasa podłoża (nazwa materiału i $surfaceprop), udział warstwy trawy w mieszance
(alfa wierzchołków) i oryginalne kępki (lump dprp); wysokość: trasy; zakazy: przedmioty, drzwi,
dźwignie, drabiny, modele i bryły; kolor: tekstura podłoża pod rośliną. Reguły i wyjątki
wyłącznie w Unreal/Config/LightLib/veg.json. Wysokie kępy stoją tam, gdzie miał je oryginał;
opadłe liście leżą między źdźbłami wszędzie, gdzie mapa ma naklejkę liści (Private/<Tag>Decals).
Rośnie tylko pod gołym niebem; przy wejściach i w plamach snopów (Private/<Tag>Beams) sam niski
podszyt. Kamyki, gałązki, byliny, krzewy i młode brzozy (Tools/veg_wood.py) stoją skupiskami tam,
gdzie mówi "spot": u stóp ścian i płotów, przy drzewach, na skarpie i na krawędzi urwiska; krzewy
i drzewka z daleka od tras, przedmiotów i drzwi ("clear", "ban"). Mapa prawie bez nieba to podziemie: bez kępek i chwastów. Siatka z losowym przesunięciem i stałym ziarnem:
ten sam wynik za każdym razem.

veg.bin: 'VG01', u32 klasy, u32 sztuki, klasy x (u32 początek, u32 liczba), potem rekordy 12f:
pozycja UE (cm), obrót (rad), skala, normalna x y, odcień r g b (liniowy), ranga 0..1, gęstość 0..1.
Użycie: RB_HOST=... python3 Tools/veg.py <mapa>...|all
"""
import collections, json, math, os, re, struct, sys, time
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "Tools"), str(ROOT / "Tools/oryginal")]
os.environ.setdefault("RB_PBR", "")
import dane_lib
import disp_grid
import entlump
import map_grass
import mesh
import model
from light_lib import MAPS, tag_of

CONFIG = json.loads((ROOT / "Unreal/Config/LightLib/veg.json").read_text())
CM = 2.54
PLANTS = re.compile(r"tree|bush|plant|leaf|leaves|ivy|fern|bouleau|vegetal|shrub|grass|herb|ray_of_lux|/fx/|sky|web|optim|trunk")
LAYERS = ("under", "tuft", "weed", "tall", "leaf", "stone", "twig", "herb", "bush", "sapling")
# The ground rule a layer without one of its own follows.
AS = {"tall": "tuft", "leaf": "under"}


_BYTE = np.arange(256) / 255.
LINEAR = np.where(_BYTE <= .04045, _BYTE / 12.92, ((_BYTE + .055) / 1.055) ** 2.4)


def hash01(x, y, salt):
    """Repeatable noise in [0,1) from whole numbers."""
    h = (x.astype(np.int64) * 73856093) ^ (y.astype(np.int64) * 19349663) ^ (salt * 83492791)
    h = (h ^ (h >> 13)) * 1274126177 & 0x7FFFFFFF
    h = (h ^ (h >> 16)) * 668265263 & 0x7FFFFFFF
    return ((h ^ (h >> 15)) & 0xFFFFFF) / float(1 << 24)


def smooth(x, y, size, salt):
    """Value noise, `size` in Source units."""
    u, v = x / size, y / size
    i, j = np.floor(u), np.floor(v)
    a, b = u - i, v - j
    a, b = a * a * (3 - 2 * a), b * b * (3 - 2 * b)
    g = lambda p, q: hash01(i + p, j + q, salt)
    return (g(0, 0) * (1 - a) + g(1, 0) * a) * (1 - b) + (g(0, 1) * (1 - a) + g(1, 1) * a) * b


class World:
    """Faces with what grows on them, and everything solid as triangles."""

    def __init__(self, name):
        data, self.source = dane_lib.map_bytes(name, original=False)
        self.data = mesh.b = data
        for cache in (mesh._vmtcache, mesh._paircache, mesh._vtfcache, mesh._problems):
            cache.clear()
        found = entlump.loaded(name)
        text = found[0] if found else self.lump(0)
        self.entities = [dane_lib.ed(p) for p in dane_lib.parse_entities(text.decode("latin1"))]
        self.surfaces, self.solid, self.cover = [], [], []
        self._faces()
        self._props()

    def lump(self, i):
        at, size = struct.unpack_from("<ii", self.data, 8 + i * 16)
        return self.data[at:at + size]

    def _faces(self):
        vertices = np.frombuffer(self.lump(3), "<f4").reshape(-1, 3).astype(float)
        edges = np.frombuffer(self.lump(12), "<u2").reshape(-1, 2)
        surf = np.frombuffer(self.lump(13), "<i4")
        ring = vertices[edges[np.abs(surf), (surf < 0).astype(int)]]
        planes = np.frombuffer(self.lump(1), "<f4").reshape(-1, 5)[:, :3]
        strings = self.lump(43)
        names = [strings[i:strings.index(b"\0", i)].decode("latin1").lower() for i in np.frombuffer(self.lump(44), "<i4")]
        tex = [(names[i], w, h) for i, w, h in struct.iter_unpack("<12xiii8x", self.lump(2))]
        infos = list(struct.iter_unpack("<8f56xii", self.lump(6)))
        faces = list(struct.iter_unpack("<HBxihhh2x4xif28x", self.lump(7)))
        disp, dverts = self.lump(26), np.frombuffer(self.lump(33), "<f4").reshape(-1, 5)
        models = list(struct.iter_unpack("<44x2i", self.lump(14)))
        todo = [(i, 0., True) for i in range(models[0][0], sum(models[0]))]
        for e in self.entities:
            m = e.get("model", "")
            if not m.startswith("*") or e.get("classname") not in ("func_brush", "func_wall", "func_detail", "func_lod", "func_breakable", "func_door", "func_door_rotating", "func_physbox"):
                continue
            if e.get("StartDisabled") == "1" or e.get("solidity") == "1":
                continue
            first, count = models[int(m[1:])]
            origin = np.array([float(v) for v in e.get("origin", "0 0 0").split()])
            todo += [(i, origin, False) for i in range(first, first + count)]
        for index, shift, world in todo:
            plane, _side, first, count, tid, di, _off, _area = faces[index]
            *axes, flags, j = infos[tid]
            name, w, h = tex[j]
            if count < 3:
                continue
            sky = bool(flags & 6) or name.startswith("tools/toolsskybox")
            if not sky and (flags & 0x80 or name.startswith(("tools/", "effects/", "decals/", "sprites/"))):
                continue
            pts = ring[first:first + count] + shift
            normal = planes[plane]
            weight = None
            if di >= 0 and count == 4:
                x, y, z, at, _, power = struct.unpack_from("<3f3i", disp, di * 176)
                pts = np.roll(pts, -np.argmin(np.linalg.norm(pts - [x, y, z] - shift, axis=1)), axis=0)
                size = 2 ** power + 1
                a, c = np.meshgrid(np.linspace(0, 1, size), np.linspace(0, 1, size))
                a, c = a.ravel()[:, None], c.ravel()[:, None]
                base = (1 - a) * ((1 - c) * pts[0] + c * pts[1]) + a * ((1 - c) * pts[3] + c * pts[2])
                dv = dverts[at:at + size * size]
                pts = base + dv[:, :3] * dv[:, 3:4]
                weight = np.clip(dv[:, 4] / 255, 0, 1)
                tri = disp_grid.triangles(size)
            else:
                base = pts
                tri = np.array([(0, k, k + 1) for k in range(1, count - 1)])
            cross = np.cross(base[tri[:, 1]] - base[tri[:, 0]], base[tri[:, 2]] - base[tri[:, 0]])
            tri = tri[np.abs(cross @ normal) > .001]
            if not len(tri):
                continue
            if np.cross(base[tri[0, 1]] - base[tri[0, 0]], base[tri[0, 2]] - base[tri[0, 0]]) @ normal < 0:
                tri = tri[:, [0, 2, 1]]
            if sky:
                self.cover.append((pts[tri], "sky"))
                continue
            if "water" in name or "lava" in name:
                self.cover.append((pts[tri], "water"))
                continue
            self.solid.append(pts[tri])
            if world:
                t = np.array(axes).reshape(2, 4)
                uv = (base @ t[:, :3].T + t[:, 3]) / [max(w, 1), max(h, 1)]
                self.surfaces.append((name, pts[tri], uv[tri], np.zeros((len(tri), 3)) if weight is None else weight[tri], (w, h)))

    def _static(self):
        """(model, origin, angles) of the static props (this game's 136 byte records)."""
        data = self.data
        at = struct.unpack_from("<i", data, 8 + 35 * 16)[0]
        for index in range(struct.unpack_from("<i", data, at)[0]):
            ident, _f, _v, offset, _l = struct.unpack_from("<4sHHii", data, at + 8 + index * 20)
            if ident == b"prps":
                break
        else:
            return
        text = lambda p: data[p:p + 128].split(b"\0")[0].decode("latin1")
        names = [text(offset + 4 + 128 * i) for i in range(struct.unpack_from("<i", data, offset)[0])]
        at = offset + 4 + 128 * len(names)
        at += 4 + 2 * struct.unpack_from("<i", data, at)[0]
        for index in range(struct.unpack_from("<i", data, at)[0]):
            v = struct.unpack_from("<6fH", data, at + 4 + index * 136)
            yield names[v[6]], v[:3], v[3:6]

    def _props(self):
        """Solid static and dynamic models; plants themselves are no obstacle."""
        shapes = {}
        self.missing = collections.Counter()

        def add(path, origin, angles):
            path = path.lower().replace("\\", "/")
            if not path.endswith(".mdl") or PLANTS.search(path):
                return
            if path not in shapes:
                try:
                    _m, _b, a, parts, _d = model.data(path)
                    faces = np.concatenate([f for _, f in parts])
                    shapes[path] = a[:, 4:7][faces].astype(float)
                except Exception:
                    shapes[path] = None
            if shapes[path] is None:
                self.missing[path] += 1
                return
            p, y, r = np.radians(angles)
            cp, sp, cy, sy, cr, sr = math.cos(p), math.sin(p), math.cos(y), math.sin(y), math.cos(r), math.sin(r)
            turn = np.array([[cp * cy, sr * sp * cy - cr * sy, cr * sp * cy + sr * sy],
                             [cp * sy, sr * sp * sy + cr * cy, cr * sp * sy - sr * cy], [-sp, sr * cp, cr * cp]])
            self.solid.append(shapes[path] @ turn.T + origin)
        for path, origin, angles in self._static():
            add(path, np.array(origin), angles)
        for e in self.entities:
            if e.get("classname", "") in ("prop_dynamic", "prop_physics") and e.get("origin") and e.get("StartDisabled") != "1":
                add(e.get("model", ""), np.array([float(v) for v in e["origin"].split()]), [float(v) for v in (e.get("angles") or "0 0 0").split()][:3])


class Up:
    """First things straight above points, by columns."""

    def __init__(self, tris, kind, wanted, cell=64.):
        self.cell = cell
        self.a = tris[:, 0]
        self.e1, self.e2 = tris[:, 1] - self.a, tris[:, 2] - self.a
        self.det = self.e1[:, 0] * self.e2[:, 1] - self.e1[:, 1] * self.e2[:, 0]   # > 0: faces up
        self.kind = kind
        low = np.floor(tris[..., :2].min(1) / cell).astype(int)
        high = np.floor(tris[..., :2].max(1) / cell).astype(int)
        self.bins = collections.defaultdict(list)
        keep = np.abs(self.det) > 1e-3
        for k in np.where(keep)[0]:
            (x0, y0), (x1, y1) = low[k], high[k]
            if (x1 - x0 + 1) * (y1 - y0 + 1) > len(wanted):
                cells = [c for c in wanted if x0 <= c[0] <= x1 and y0 <= c[1] <= y1]
            else:
                cells = [(i, j) for i in range(x0, x1 + 1) for j in range(y0, y1 + 1) if (i, j) in wanted]
            for c in cells:
                self.bins[c].append(k)

    def hits(self, p, start):
        """Per point, above z + start: (distance, kind, faces up) of the nearest hit."""
        dist = np.full(len(p), np.inf)
        kind = np.full(len(p), -1)
        up = np.zeros(len(p), bool)
        for key, rows in groups(np.floor(p[:, :2] / self.cell).astype(int)):
            ids = np.array(self.bins.get(key, ()), int)
            if not len(ids):
                continue
            for at in range(0, len(rows), 512):
                r = rows[at:at + 512]
                d = p[r][:, None] - self.a[ids][None]
                u = (d[..., 0] * self.e2[ids, 1] - d[..., 1] * self.e2[ids, 0]) / self.det[ids]
                v = (self.e1[ids, 0] * d[..., 1] - self.e1[ids, 1] * d[..., 0]) / self.det[ids]
                z = self.a[ids, 2] + u * self.e1[ids, 2] + v * self.e2[ids, 2] - p[r, 2][:, None]
                z = np.where((u >= -1e-6) & (v >= -1e-6) & (u + v <= 1 + 1e-6) & (z > start), z, np.inf)
                k = np.argmin(z, 1)
                best = z[np.arange(len(r)), k]
                dist[r] = best
                kind[r] = np.where(np.isfinite(best), self.kind[ids[k]], -1)
                up[r] = self.det[ids[k]] > 0
        return dist, kind, up


def groups(keys):
    order = np.lexsort((keys[:, 1], keys[:, 0]))
    k = keys[order]
    edge = np.r_[0, np.where((np.diff(k, axis=0) != 0).any(1))[0] + 1, len(k)] if len(k) else [0]
    for a, b in zip(edge[:-1], edge[1:]):
        yield (int(k[a, 0]), int(k[a, 1])), order[a:b]


def near(points, targets, radius):
    """Horizontal distance to the nearest target with a similar height, capped at radius."""
    best = np.full(len(points), radius)
    if not len(targets) or not len(points):
        return best
    bins = collections.defaultdict(list)
    for i, (x, y) in enumerate(np.floor(targets[:, :2] / radius).astype(int)):
        bins[(x, y)].append(i)
    for (x, y), rows in groups(np.floor(points[:, :2] / radius).astype(int)):
        ids = [i for dx in (-1, 0, 1) for dy in (-1, 0, 1) for i in bins.get((x + dx, y + dy), ())]
        if not ids:
            continue
        t = targets[ids]
        for at in range(0, len(rows), 2048):
            r = rows[at:at + 2048]
            d = np.linalg.norm(points[r][:, None, :2] - t[None, :, :2], axis=2)
            d = np.where(np.abs(points[r][:, None, 2] - t[None, :, 2]) < t[None, :, 3], d, radius)
            best[r] = np.minimum(best[r], d.min(1))
    return best


def origins(world, pattern, tall=100.):
    out = []
    for e in world.entities:
        if re.search(pattern, e.get("classname", "")) and e.get("origin"):
            try:
                out.append([float(v) for v in e["origin"].split()[:3]] + [tall])
            except ValueError:
                pass
    return np.array(out, float).reshape(-1, 4)


def gltf(path):
    """{mesh name: (positions in Source units, uv)} per triangle corner of a local glb."""
    raw = path.read_bytes()
    size = struct.unpack_from("<I", raw, 12)[0]
    j, blob = json.loads(raw[20:20 + size]), 28 + size
    wide, kind = {"SCALAR": 1, "VEC2": 2, "VEC3": 3}, {5121: "u1", 5123: "<u2", 5125: "<u4", 5126: "<f4"}

    def read(i):
        a = j["accessors"][i]
        v, n = j["bufferViews"][a["bufferView"]], wide[a["type"]]
        return np.frombuffer(raw, kind[a["componentType"]], a["count"] * n, blob + v.get("byteOffset", 0) + a.get("byteOffset", 0)).reshape(-1, n)
    out = {}
    for m in j["meshes"]:
        q = m["primitives"][0]
        f = read(q["indices"]).ravel().astype(int)
        at = read(q["attributes"]["POSITION"]).astype(float)[f] * 100 / CM
        out[m["name"]] = (np.column_stack([at[:, 0] + 1408, 320 - at[:, 2], at[:, 1] - 416]).reshape(-1, 3, 3),
                          read(q["attributes"]["TEXCOORD_0"]).astype(float)[f].reshape(-1, 3, 2))
    return out


def carpets(tag, pattern, step):
    """Points on the map's own decals of fallen leaves: (position, linear colour, cover 0..1)."""
    folder = ROOT / "Private" / f"{tag}Decals"
    if not (folder / "decals.json").exists():
        return np.zeros((0, 3)), np.zeros((0, 3)), np.zeros(0)
    parts = [q for q in json.loads((folder / "decals.json").read_text())["parts"] if re.search(pattern, q.get("source", "")) and not q.get("late")]
    shapes = gltf(folder / "Decals.glb") if parts else {}
    found = []
    for n, q in enumerate(parts):
        image = np.asarray(Image.open(folder / "textures" / f"{q['texture']}.png").convert("RGBA"))
        h, w = (v // 32 * 32 for v in image.shape[:2])
        a = image[:h, :w, 3] / 255.
        rgb = LINEAR[image[:h, :w, :3]] * np.array(q.get("tint", [1, 1, 1]))
        small = lambda v: v.reshape(32, h // 32, 32, w // 32, -1).mean((1, 3))
        cover = small(a)[..., 0]
        colour = small(rgb * (a[..., None] > .5)) / np.maximum(small(a[..., None] > .5), 1e-3)
        tri, uv = shapes[q["mesh"]]
        p, k, b = scatter(tri, step, 400 + n)
        t = ((uv[k] * b[..., None]).sum(1) % 1 * 32).astype(int) % 32
        whole = (rgb * (a[..., None] > .5)).sum((0, 1)) / max((a > .5).sum(), 1)
        c = cover[t[:, 1], t[:, 0]]
        found.append((p, np.where(c[:, None] > .05, colour[t[:, 1], t[:, 0]], whole), c))
    return tuple(np.concatenate(v) for v in zip(*found)) if found else (np.zeros((0, 3)), np.zeros((0, 3)), np.zeros(0))


def drop(points, tris, reach=24., cell=64.):
    """(kept rows, position on the ground, triangle, barycentric) of points near a ground triangle."""
    bins = collections.defaultdict(list)
    used = set(map(tuple, np.unique(np.floor(points[:, :2] / cell).astype(int), axis=0))) if len(points) else set()
    low, high = np.floor(tris[..., :2].min(1) / cell).astype(int), np.floor(tris[..., :2].max(1) / cell).astype(int)
    for k, ((x0, y0), (x1, y1)) in enumerate(zip(low, high)):
        for i in range(x0, x1 + 1):
            for j in range(y0, y1 + 1):
                if (i, j) in used:
                    bins[(i, j)].append(k)
    rows, where, which, weight = [], [], [], []
    for key, r in groups(np.floor(points[:, :2] / cell).astype(int)) if len(points) else ():
        ids = np.array(bins.get(key, ()), int)
        if not len(ids):
            continue
        a, e1, e2 = tris[ids, 0], tris[ids, 1] - tris[ids, 0], tris[ids, 2] - tris[ids, 0]
        det = e1[:, 0] * e2[:, 1] - e1[:, 1] * e2[:, 0]
        det = np.where(np.abs(det) < 1e-6, 1e-6, det)
        d = points[r][:, None] - a[None]
        u = (d[..., 0] * e2[:, 1] - d[..., 1] * e2[:, 0]) / det
        v = (e1[:, 0] * d[..., 1] - e1[:, 1] * d[..., 0]) / det
        z = a[:, 2] + u * e1[:, 2] + v * e2[:, 2]
        off = np.where((u >= -1e-6) & (v >= -1e-6) & (u + v <= 1 + 1e-6), np.abs(z - points[r][:, None, 2]), np.inf)
        best = np.argmin(off, 1)
        n = np.arange(len(r))
        ok = off[n, best] < reach
        u, v, z = u[n, best], v[n, best], z[n, best]
        rows.append(r[ok]); which.append(ids[best][ok])
        where.append(np.column_stack([points[r][:, :2], z])[ok]); weight.append(np.column_stack([1 - u - v, u, v])[ok])
    if not rows:
        return np.zeros(0, int), np.zeros((0, 3)), np.zeros(0, int), np.zeros((0, 3))
    return tuple(np.concatenate(v) for v in (rows, where, which, weight))


def pools(tag, least):
    """Where the map's light shafts meet the floor: (x, y, z, radius) in Source units."""
    path = ROOT / "Private" / f"{tag}Beams/beams.json"
    rows = json.loads(path.read_text())["beams"] if path.exists() else []
    out = [[b["b"][0] / CM + 1408, 320 - b["b"][1] / CM, b["b"][2] / CM - 416, max(b["w"]) / 2 / CM] for b in rows if b.get("t") == "snop" and b.get("k", 1) >= least]
    return np.array(out, float).reshape(-1, 4)


def brushes(world, pattern):
    """Boxes of the brush entities a player uses."""
    out = []
    models = list(struct.iter_unpack("<9f4i", world.lump(14)))
    for e in world.entities:
        m = e.get("model", "")
        if re.search(pattern, e.get("classname", "")) and m.startswith("*"):
            box = np.array(models[int(m[1:])][:6]).reshape(2, 3)
            origin = np.array([float(v) for v in e.get("origin", "0 0 0").split()])
            out.append(box + origin)
    return out


class Material:
    """What a surface lets grow, and its colours."""
    cache = {}

    def __init__(self, name):
        name = mesh._cleanpath(name) or name
        p = mesh._vmt_params(name) or mesh._vmt_params(mesh.original_name(name)) or {}
        text = lambda k: p[k].lower() if isinstance(p.get(k), str) else ""
        self.layers = []
        for tex, prop in (("$basetexture", "$surfaceprop"), ("$basetexture2", "$surfaceprop2")):
            path = text(tex) or ("" if tex.endswith("2") else mesh.original_name(name))
            if not path:
                continue
            image, _ = mesh._tex(path)
            if image is None:
                continue
            label = path.replace("\\", "/").rsplit("/", 1)[-1]
            rule = next(r for r in CONFIG["ground"] if re.search(r["match"], label))
            if rule["name"] == "kamień" and text(prop) in ("grass", "dirt", "mud"):
                rule = next(r for r in CONFIG["ground"] if re.search(r["match"], text(prop)))
            tint = np.ones(3)
            for key in ("$color2", "$color"):
                v = re.findall(r"[\d.]+", text(key))
                if len(v) == 3:
                    tint = np.array([float(x) for x in v]) / (255 if "{" in text(key) else 1)
                    break
            rgb = LINEAR[np.asarray(image.convert("RGB"))]
            size = image.size
            n = 16
            h, w = (s // n * n for s in rgb.shape[:2])
            small = rgb[:h, :w].reshape(n, h // n, n, w // n, 3).mean((1, 3)) if h and w else rgb.mean((0, 1)).reshape(1, 1, 3)
            self.layers.append(dict(rule=rule, small=small * tint, mean=rgb.mean((0, 1)) * tint, size=size))
        self.scale = np.array(mesh._uvscale(p))
        banned = any(l["rule"].get("grow") == 0 for l in self.layers[:1])
        self.grows = bool(self.layers) and not banned

    @classmethod
    def get(cls, name):
        if name not in cls.cache:
            cls.cache[name] = cls(name)
        return cls.cache[name]


def scatter(tris, step, salt):
    """Points of a jittered grid inside the triangles: (point, triangle, barycentric)."""
    out_p, out_t, out_w = [], [], []
    a, e1, e2 = tris[:, 0], tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0]
    det = e1[:, 0] * e2[:, 1] - e1[:, 1] * e2[:, 0]
    low = np.floor(tris[..., :2].min(1) / step).astype(int) - 1
    high = np.floor(tris[..., :2].max(1) / step).astype(int) + 1
    for k in np.where(np.abs(det) > 1e-3)[0]:
        x, y = np.meshgrid(np.arange(low[k, 0], high[k, 0] + 1), np.arange(low[k, 1], high[k, 1] + 1))
        x, y = x.ravel(), y.ravel()
        px, py = (x + hash01(x, y, salt)) * step, (y + hash01(x, y, salt + 1)) * step
        dx, dy = px - a[k, 0], py - a[k, 1]
        u = (dx * e2[k, 1] - dy * e2[k, 0]) / det[k]
        v = (e1[k, 0] * dy - e1[k, 1] * dx) / det[k]
        ok = (u >= 0) & (v >= 0) & (u + v < 1)
        if ok.any():
            u, v = u[ok], v[ok]
            out_p.append(np.column_stack([px[ok], py[ok], a[k, 2] + u * e1[k, 2] + v * e2[k, 2]]))
            out_t.append(np.full(len(u), k))
            out_w.append(np.column_stack([1 - u - v, u, v]))
    if not out_p:
        return np.zeros((0, 3)), np.zeros(0, int), np.zeros((0, 3))
    return np.concatenate(out_p), np.concatenate(out_t), np.concatenate(out_w)


def merge(base, extra):
    out = dict(base)
    for k, v in extra.items():
        out[k] = merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def walls(world, low, high):
    """Points along the foot of everything upright, every 20 cm or so."""
    t = np.concatenate(world.solid)
    n = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
    size = np.linalg.norm(n, axis=1)
    t = t[(np.abs(n[:, 2]) < .45 * size) & (size > 40)]
    edge = np.linalg.norm(np.concatenate([t[:, [1]] - t[:, [0]], t[:, [2]] - t[:, [1]], t[:, [0]] - t[:, [2]]], 1), axis=2).max(1)
    found = []
    for steps in (2, 4, 8, 16, 32, 64, 128):
        some = t[(edge <= steps * 10) & (edge > (steps * 5 if steps > 2 else 0))] if steps < 128 else t[edge > 640]
        if len(some):
            u, v = np.meshgrid(np.linspace(0, 1, steps + 1), np.linspace(0, 1, steps + 1))
            ok = u + v <= 1.0001
            u, v = u[ok], v[ok]
            p = some[:, None, 0] + u[None, :, None] * (some[:, None, 1] - some[:, None, 0]) + v[None, :, None] * (some[:, None, 2] - some[:, None, 0])
            found.append(np.unique(np.round(p.reshape(-1, 3) / [8, 8, 12]).astype(np.int32), axis=0))
    return np.unique(np.concatenate(found), axis=0) * [8., 8., 12.] if found else np.zeros((0, 3))


def wall_distance(points, cells, low, high, radius):
    """Distance to an upright surface whose samples lie low..high above the point."""
    best = np.full(len(points), radius)
    bins = collections.defaultdict(list)
    for i, key in enumerate(map(tuple, np.floor(cells[:, :2] / radius).astype(int))):
        bins[key].append(i)
    for (x, y), rows in groups(np.floor(points[:, :2] / radius).astype(int)):
        ids = [i for dx in (-1, 0, 1) for dy in (-1, 0, 1) for i in bins.get((x + dx, y + dy), ())]
        if ids:
            t = cells[ids]
            for at in range(0, len(rows), 1024):
                r = rows[at:at + 1024]
                dz = t[None, :, 2] - points[r][:, None, 2]
                d = np.hypot(points[r][:, None, 0] - t[None, :, 0], points[r][:, None, 1] - t[None, :, 1])
                best[r] = np.minimum(best[r], np.where((dz > low) & (dz < high), d, radius).min(1))
    return best


class Rim:
    """Edge of the ground: no surface at a similar height 2 to 3.5 m away in some direction."""

    def __init__(self, surfaces, wanted):
        size = 32.
        flat = []
        for _, t, *_ in surfaces:
            n = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
            flat.append(t[n[:, 2] > .3 * np.linalg.norm(n, axis=1)])
        t = np.concatenate(flat)
        low, high = np.floor(t[:, :, :2].min(1) / 64).astype(int), np.floor(t[:, :, :2].max(1) / 64).astype(int)
        t = t[[any((i, j) in wanted for i in range(a, min(c, a + 24) + 1) for j in range(b, min(d, b + 24) + 1)) for (a, b), (c, d) in zip(low, high)]]
        p, _, _ = scatter(t, size / 2, 9)
        c = np.floor(p / [size, size, 48]).astype(int)
        self.size, self.cells = size, set(map(tuple, np.unique(np.concatenate([c + [0, 0, z] for z in (-1, 0, 1)]), axis=0)))

    def share(self, points):
        """0 in the open field, 1 on a spur."""
        gone = np.zeros(len(points))
        for k in range(12):
            a = k * math.pi / 6
            for far in (80, 130):
                c = np.floor((points + [far * math.cos(a), far * math.sin(a), 0]) / [self.size, self.size, 48]).astype(int)
                gone += [tuple(q) not in self.cells for q in c]
        return np.clip(gone / 24 * 2.2 - .15, 0, 1)


def pick(shares, chance):
    names = list(shares)
    edge = np.cumsum([shares[n] for n in names])
    return np.array(names)[np.minimum(np.searchsorted(edge / edge[-1], chance, side="right"), len(names) - 1)]


def run(name, kinds):
    t0 = time.time()
    cfg = merge(CONFIG, CONFIG["maps"].get(name.upper(), {}))
    world = World(name.lower())
    Material.cache.clear()
    sprites, tufts = map_grass.dprp(world.data)
    # x, y, z, height tolerance, height and width in cm of the tuft the authors put there
    original = np.array([[*o[0], 60., o[3] * (sprites[o[1]][1] - sprites[o[1]][3]) * CM, (sprites[o[1]][2] - sprites[o[1]][0]) * CM] for o in tufts], float).reshape(-1, 6)
    reach = origins(world, cfg["reach"]["match"], max(cfg["reach"]["up"], cfg["reach"]["down"]) / CM)
    path = origins(world, cfg["path"]["match"], 80.)
    trees = [o for n, o, _ in world._static() if re.search(cfg["trees"], n.lower()) and not re.search(r"sky|optim|lux|windows", n.lower())]
    trees += [[float(v) for v in e["origin"].split()] for e in world.entities if e.get("classname", "").startswith("prop_") and e.get("origin") and re.search(cfg["trees"], e.get("model", "").lower())]
    trees = np.column_stack([np.array(trees, float).reshape(-1, 3), np.full(len(trees), 150.)])
    bans = [(origins(world, k["match"], 90.), brushes(world, k["match"]), k["radius"] / CM) for k in cfg["keepout"]]

    # Upward triangles of surfaces on which something grows, near a place a player can reach.
    tri, uv, weight, mats, scale = [], [], [], [], []
    for surface, t, u, w, size in world.surfaces:
        m = Material.get(surface)
        n = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
        flat = n[:, 2] > .55 * np.linalg.norm(n, axis=1)
        if not m.grows or not flat.any():
            continue
        tri.append(t[flat]); uv.append(u[flat] * m.scale * np.array(size) / m.layers[0]["size"]); weight.append(w[flat])
        mats += [m] * int(flat.sum())
        scale += [surface] * int(flat.sum())
    tag = tag_of(name.upper())
    beams = pools(tag, cfg["shade"]["beam"])
    out = ROOT / "Private" / f"{tag}Veg"
    out.mkdir(parents=True, exist_ok=True)
    (out / "ready").unlink(missing_ok=True)
    report = dict(map=name.upper(), source=world.source, original=len(original), why={})
    rows = {k: [] for k in kinds}
    checks = []
    if tri:
        tri, uv, weight = np.concatenate(tri), np.concatenate(uv), np.concatenate(weight)
        far = max(L["reach"] for L in cfg["layers"].values()) / CM
        centre = np.column_stack([tri.mean(1), ])
        span = np.linalg.norm(tri - centre[:, None], axis=2).max(1)
        close = np.zeros(len(tri), bool)
        for at in range(0, len(tri), 2048):
            d = np.linalg.norm(centre[at:at + 2048, None, :2] - reach[None, :, :2], axis=2) - span[at:at + 2048, None]
            dz = np.abs(centre[at:at + 2048, None, 2] - reach[None, :, 2])
            close[at:at + 2048] = ((d < far) & (dz < reach[None, :, 3] + span[at:at + 2048, None])).any(1)
        tri, uv, weight = tri[close], uv[close], weight[close]
        mats = [m for m, c in zip(mats, close) if c]
        names = np.array([m for m, c in zip(scale, close) if c])
        normal = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
        normal /= np.linalg.norm(normal, axis=1)[:, None]
        wanted = set()
        for k in range(len(tri)):
            (x0, y0), (x1, y1) = np.floor(tri[k, :, :2].min(0) / 64).astype(int), np.floor(tri[k, :, :2].max(0) / 64).astype(int)
            wanted.update((i, j) for i in range(x0, x1 + 1) for j in range(y0, y1 + 1))
        solid = np.concatenate(world.solid)
        cover = [solid] + [t for t, _ in world.cover]
        kind = np.concatenate([np.zeros(len(solid), int)] + [np.full(len(t), 1 if k == "sky" else 2) for t, k in world.cover])
        above = Up(np.concatenate(cover), kind, wanted)
        foot = walls(world, *cfg["wall_height"])
        ids, who = np.unique([id(m) for m in mats], return_inverse=True)
        table = [next(m for m in mats if id(m) == i) for i in ids]

        # Daylight: the sky right above. The share of the ground that has it tells a cave from a street.
        q, _, _ = scatter(tri, 200 / CM, 5)
        day = q[above.hits(q, .2)[1] == 1]
        report["day"] = round(len(day) / max(len(q), 1), 3)
        under_ground = bool(cfg.get("underground", report["day"] < cfg["shade"]["underground"]))
        report["underground"] = under_ground
        q, _, _ = scatter(tri, 50 / CM, 6)
        day = q[above.hits(q, .2)[1] == 1]
        mouth = np.column_stack([day, np.full(len(day), 60.)])
        rim = None
        for index, layer in enumerate(LAYERS):
            L = cfg["layers"][layer]
            why = collections.Counter()
            if under_ground and layer not in cfg["shade"]["layers"]:
                report["why"][layer] = {"podziemie": 1}
                continue
            tall = found = np.zeros(0)
            if layer == "tall":
                big = original[original[:, 5] >= L["original"]]
                kept, p, k, b = drop(big[:, :3], tri)
                tall = big[kept, 4]
            elif layer == "leaf":
                p, found, cover = carpets(tag, L["decal"], L["step"] / CM)
                lot = np.floor(p * 8).astype(int)
                lucky = hash01(lot[:, 0], lot[:, 1], 881) < np.clip(cover * L["density"], 0, 1)
                kept, p, k, b = drop(p[lucky], tri)
                found = found[lucky][kept]
            else:
                p, k, b = scatter(tri, L["step"] / CM, 100 * index + 7)
            if not len(p):
                continue
            a = np.clip((weight[k] * b).sum(1), 0, 1)
            t = (uv[k] * b[..., None]).sum(1)
            m = who[k]
            amount, dry, stone = np.zeros(len(p)), np.zeros(len(p)), np.zeros(len(p))
            ground, own = np.zeros((len(p), 3)), np.zeros((len(p), 3))
            mean = np.zeros((len(p), 3))
            for i, material in enumerate(table):
                rows_i = np.where(m == i)[0]
                shares = [1 - a[rows_i], a[rows_i]] if len(material.layers) == 2 else [np.ones(len(rows_i))]
                total = np.zeros(len(rows_i))
                for share, part in zip(shares, material.layers):
                    rule = part["rule"]
                    grow = share * L["soil"].get(rule["name"], 0) if "soil" in L else share ** 1.6 * rule.get(AS.get(layer, layer), 0)
                    # A tuft the authors put on paving still belongs to the soil between the stones.
                    trace = share * (1e-4 if rule.get("under", 0) + rule.get("tuft", 0) > 0 else 1e-9) + 1e-12
                    small = part["small"]
                    q = t[rows_i]
                    colour = small[(q[:, 1] % 1 * small.shape[0]).astype(int) % small.shape[0], (q[:, 0] % 1 * small.shape[1]).astype(int) % small.shape[1]]
                    ground[rows_i] += share[:, None] * colour
                    mean[rows_i] += share[:, None] * part["mean"]
                    own[rows_i] += (grow + trace)[:, None] * colour
                    dry[rows_i] += (grow + trace) * rule.get("dry", .5)
                    amount[rows_i] += grow
                    stone[rows_i] += share * (rule["name"] == "kamień")
                    total += grow + trace
                own[rows_i] /= np.maximum(total, 1e-13)[:, None]
                dry[rows_i] /= np.maximum(total, 1e-13)
            if under_ground:
                # Seedlings in the soil under an opening of a cave.
                for x, y, z, radius in beams:
                    far_off = np.hypot(p[:, 0] - x, p[:, 1] - y) / max(radius, 1)
                    amount = np.maximum(amount, cfg["shade"]["seed"] * np.clip(1.2 - far_off, 0, 1) * (np.abs(p[:, 2] - z) < 120) * (stone < .5))
            o = near(p, original[:, :4], cfg["original_radius"] / CM) if L["near_original"] else np.full(len(p), cfg["original_radius"] / CM)
            o = 1 - o / (cfg["original_radius"] / CM)
            # A tuft of the authors on paving stands alone: no meadow round it.
            o = np.where((stone > .6) & (o < .7), 0, o)
            amount = np.maximum(amount, np.clip(o * 1.6, 0, 1) * L["near_original"])
            # Uneven like a real meadow: patches of 3 m and of 80 cm.
            patch = .6 * smooth(p[:, 0], p[:, 1], 120, 31) + .4 * smooth(p[:, 0], p[:, 1], 32, 57)
            # Withered ground: wide patches, and the worn edge of every meadow.
            arid = np.clip(cfg["arid"]["base"] + cfg["arid"]["patch"] * (2 * (.65 * smooth(p[:, 0], p[:, 1], 300, 83) + .35 * smooth(p[:, 0], p[:, 1], 70, 91)) - .9)
                           + cfg["arid"]["edge"] * np.clip(1 - amount, 0, 1), 0, 1)
            lush = np.clip(amount * (.62 + .76 * patch), 0, 1)
            if layer == "under":
                lush = np.clip(amount * (.84 + .5 * patch), 0, 1)
            if layer == "weed":
                lush = amount * .999
            if "soil" in L:
                lush = np.clip(amount, 0, 1)
            if layer in ("tall", "leaf"):
                lush = np.ones(len(p))
            else:
                lush = lush * cfg["density"]
            gx, gy = np.floor(p[:, 0] * 8).astype(int), np.floor(p[:, 1] * 8).astype(int)
            chance = hash01(gx, gy, 900 + index)
            ok = chance < lush
            why["rzadko"] = int((~ok).sum())
            slope = normal[k, 2] > L["slope"]
            why["stromo"] = int((ok & ~slope).sum())
            ok &= slope
            sel = np.where(ok)[0]
            d = near(p[sel], reach, L["reach"] / CM) < L["reach"] / CM
            why["poza zasięgiem gracza"] = int((~d).sum())
            sel = sel[d]
            if "spot" in L and len(sel):
                # Natural places: the foot of a wall or a fence, the surroundings of a tree,
                # a bank, the edge of a cliff. Clumps, with bare ground between them.
                spot, q = L["spot"], p[sel]
                if rim is None:
                    rim = Rim(world.surfaces, {(i + a, j + b) for i, j in wanted for a in (-3, 0, 3) for b in (-3, 0, 3)})
                score = np.full(len(sel), float(spot["base"]))
                reach_wall, much = spot["wall"]
                score += much * np.clip(1.25 * (1 - wall_distance(q, foot, cfg["wall_height"][0] / CM, cfg["wall_height"][1] / CM, reach_wall / CM) * CM / reach_wall), 0, 1)
                reach_tree, much = spot["tree"]
                if len(trees):
                    score += much * np.clip(1.4 * (1 - near(q, trees, reach_tree / CM) * CM / reach_tree), 0, 1)
                score += spot["rim"] * rim.share(q)
                score += spot["slope"] * np.clip((.97 - normal[k[sel], 2]) / .17, 0, 1)
                size, share = L["clump"]
                # The same noise for herbs, bushes and saplings: one thicket of all heights.
                wave = .7 * smooth(q[:, 0], q[:, 1], size / CM * 2, 611) + .3 * smooth(q[:, 0], q[:, 1], size / CM * .8, 613)
                wave = np.argsort(np.argsort(wave)) / max(len(wave), 1)
                score *= np.clip((wave - (1 - share)) / .15, 0, 1)
                keep = hash01(gx[sel], gy[sel], 931 + index) < score
                why["poza skupiskiem"] = int((~keep).sum())
                sel = sel[keep]
            # Above: nothing within half a metre, no body of rock or model around, no water, daylight.
            dist, kind_up, faces_up = above.hits(p[sel], .2)
            buried = (kind_up == 0) & faces_up & (dist < 400 / CM)
            low = (kind_up == 0) & (dist < L.get("head", 45) / CM)
            wet = kind_up == 2
            dark = (kind_up != 1) & ~wet & ~buried & (o[sel] <= 0)
            if layer in cfg["shade"]["layers"]:
                edge = near(p[sel], mouth, cfg["shade"]["mouth"] / CM) < cfg["shade"]["mouth"] / CM
                for x, y, z, radius in beams:
                    edge |= (np.hypot(p[sel, 0] - x, p[sel, 1] - y) < radius) & (np.abs(p[sel, 2] - z) < 120)
                dark &= ~edge
            if layer == "leaf":
                # The decal already lies where the map wants its leaves.
                buried, low, dark = (np.zeros(len(sel), bool) for _ in range(3))
            for label, bad in (("w bryle", buried), ("za nisko nad ziemią", low & ~buried), ("pod wodą", wet), ("bez nieba", dark & ~low)):
                why[label] = int(bad.sum())
            sel = sel[~(buried | low | wet | dark)]
            # Zones a player has to read or use.
            bad = np.zeros(len(sel), bool)
            for points, boxes, radius in bans:
                radius += L.get("ban", 0) / CM
                if len(points):
                    bad |= near(p[sel], points, radius) < radius
                for box in boxes:
                    q = p[sel]
                    bad |= ((q[:, :2] > box[0, :2] - radius) & (q[:, :2] < box[1, :2] + radius)).all(1) & (q[:, 2] > box[0, 2] - 60) & (q[:, 2] < box[1, 2] + 20)
            why["strefa zakazu"] = int(bad.sum())
            sel = sel[~bad]
            if layer != "leaf":
                # The way through stays bare, unless it leads across a meadow.
                lane = (near(p[sel], path, cfg["path"]["bare"] / CM) < cfg["path"]["bare"] / CM) & ((amount[sel] < .5) | (layer == "tall"))
                if "clear" in L:
                    lane = near(p[sel], path, L["clear"] / CM) < L["clear"] / CM
                why["przejście"] = int(lane.sum())
                sel = sel[~lane]
            wall = wall_distance(p[sel], foot, cfg["wall_height"][0] / CM, cfg["wall_height"][1] / CM, 60 / CM) * CM
            if layer == "weed":
                lo, hi = L["wall"]
                lucky = hash01(gx[sel], gy[sel], 977)
                keep = ((wall >= lo) & (wall < hi)) | ((wall >= hi) & (lucky < L["open"]))
                why["nie przy murze"] = int((~keep).sum())
                sel, wall = sel[keep], wall[keep]
            else:
                keep = wall > min(L.get("gap", 6), 59)
                sel, wall = sel[keep], wall[keep]
            if not len(sel):
                report["why"][layer] = dict(why)
                continue
            g = lambda salt: hash01(gx[sel], gy[sel], salt)
            size = L["scale"][0] + (L["scale"][1] - L["scale"][0]) * (.55 * g(41) + .45 * patch[sel])
            size *= .8 + .2 * np.clip(amount[sel], 0, 1)
            if layer == "tuft":
                size *= 1 + .3 * (wall < 60)
                withered = np.clip(dry[sel] * (.6 + .8 * patch[sel]) + .9 * arid[sel], 0, .92)
                species = np.where(g(43) < withered, pick(L["dry"], g(44)), pick(L["green"], g(44)))
            elif layer == "leaf":
                species = np.where(amount[sel] > .3, "leaf_up", "leaf_low")
            else:
                species = pick(L["kinds"], g(44))
            high = np.array([kinds[s]["height"] for s in species])
            on_path = near(p[sel], path, cfg["path"]["radius"] / CM) < cfg["path"]["radius"] / CM
            if layer == "tall":
                size = tall[sel] * (L["scale"][0] + (L["scale"][1] - L["scale"][0]) * g(41)) / high
            tops = (L.get("path_height", cfg["path"]["height"]), L.get("height", cfg["path"]["other_height"]))
            size = np.minimum(size, np.where(on_path, *tops) / high)
            if "low" in L:
                # Beside a route nothing taller than the waist: enemies stay in sight.
                beside = near(p[sel], path, L["low"][0] / CM) < L["low"][0] / CM
                size = np.where(beside, np.minimum(size, L["low"][1] / high), size)
            # Colour: the ground below, leaning to the layer the plant belongs to.
            c = cfg["colour"]
            tint = ground[sel] * (1 - c["own_layer"]) + own[sel] * c["own_layer"]
            goal = mean[sel] * (1 - c["own_layer"]) + own[sel] * c["own_layer"]
            tint = np.clip(tint, goal * .8, goal * 1.25)
            light = 1 + c["vary"] * (2 * g(46) - 1)
            warm = c["vary"] * .5 * (2 * g(47) - 1)
            tint = tint * light[:, None] * np.column_stack([1 + warm, np.ones(len(sel)), 1 - warm])
            if layer == "tuft":
                withered = np.char.startswith(species, "dry")
                # On a green lawn dead stalks are straw; on sand the ground already has that colour.
                lawn = np.clip((own[sel][:, 1] / np.maximum(own[sel][:, 0], 1e-4) - 1) / .25, 0, 1)[:, None]
                straw = np.array(c["dry"]) * (1 - lawn) + np.array(c["straw"]) * lawn
                tint *= np.where(withered[:, None], straw, c["green"])
            if layer in ("under", "tuft"):
                fresh = np.ones(len(sel), bool) if layer == "under" else ~withered
                tint *= 1 + (arid[sel] * fresh)[:, None] * (np.array(c["arid"]) - 1)
            base = own[sel]
            if layer == "tall":
                tint *= np.where((g(52) < L["rust"])[:, None], c["rust"], c["tall"])
            if layer == "leaf":
                # From yellow to brown round the colour of the decal itself.
                base = found[sel]
                turn = (2 * g(52) - 1)[:, None]
                tint = base * light[:, None] * (1 + turn * np.array([.1, .28, .2]))
            if "paint" in L:
                # Colour of its own; one thicket keeps to one of them.
                hue = np.floor(4096 * smooth(p[sel, 0], p[sel, 1], 260, 641)).astype(int) // 300 if L.get("paint_by_clump") else np.floor(g(54) * 997).astype(int)
                base = np.array(L["paint"])[(hue + (g(55) < .35)) % len(L["paint"])]
                tint = tint * (1 - L["paint_share"]) + base * light[:, None] * np.column_stack([1 + warm, np.ones(len(sel)), 1 - warm]) * L["paint_share"]
                base = tint
            n = normal[k[sel]]
            rec = np.column_stack([(p[sel, 0] - 1408) * CM, (320 - p[sel, 1]) * CM, (p[sel, 2] + 416) * CM,
                                   g(48) * 2 * math.pi, size, n[:, 0], -n[:, 1], tint, g(49), np.clip(amount[sel], 0, 1)]).astype("<f4")
            for s in np.unique(species):
                rows[s].append(rec[species == s])
            report["why"][layer] = dict(why)
            checks.append(dict(layer=layer, p=p[sel], tint=tint, own=base, mat=names[k[sel]], size=size * high, path=on_path, tops=tops))
        # Share of each square metre really covered, where the grass layer rules.
        cell = np.concatenate([np.floor(c["p"][:, :2] * CM / 100).astype(int) for c in checks]) if checks else np.zeros((0, 2), int)
        report["layers"] = {c["layer"]: len(c["p"]) for c in checks}
        _, n = np.unique(cell, axis=0, return_counts=True)
        report["per_m2"] = dict(cells=len(n), median=float(np.median(n)) if len(n) else 0, p10=float(np.percentile(n, 10)) if len(n) else 0, p90=float(np.percentile(n, 90)) if len(n) else 0)

    data = [np.concatenate(rows[k]) if rows[k] else np.zeros((0, 12), "<f4") for k in kinds]
    count = sum(len(d) for d in data)
    if count > cfg["max"]:
        # Thin all classes alike by rank, which is random.
        share = cfg["max"] / count
        data = [d[d[:, 10] < share] for d in data]
        for d in data:
            d[:, 10] /= share
        count = sum(len(d) for d in data)
        report["thinned"] = round(share, 3)
    head, at = b"", 0
    for d in data:
        head += struct.pack("<II", at, len(d)); at += len(d)
    (out / "veg.bin").write_bytes(struct.pack("<4sII", b"VG01", len(data), count) + head + b"".join(d.tobytes() for d in data))
    wind = next((e for e in world.entities if e.get("classname") == "env_wind"), {})
    yaw = math.radians(float((wind.get("angles") or "0 0 0").split()[1]))
    meta = dict(map=name.upper(), kinds=list(kinds), count=count, wind=[round(math.cos(yaw), 4), round(-math.sin(yaw), 4)], wind_speed=float(wind.get("maxwind", 30)) * CM)
    (out / "meta.json").write_text(json.dumps(meta, indent=1) + "\n")

    # Acceptance: zones, heights, colours.
    bad = tall = 0
    worst = []
    for c in checks:
        for points, boxes, radius in bans:
            if len(points):
                bad += int((near(c["p"], points, radius * .999) < radius * .998).sum())
        tall += int((c["size"] > np.where(c["path"], *c["tops"]) + .1).sum())
        for m in np.unique(c["mat"]):
            q = c["mat"] == m
            if q.sum() >= 200:
                worst.append((float(np.abs(c["tint"][q].mean(0) / c["own"][q].mean(0) - 1).max()), c["layer"], m, int(q.sum())))
    report.update(count=count, keepout=bad, too_tall=tall, kinds={k: len(d) for k, d in zip(kinds, data)},
                  colour_off=[(round(a, 3), b, c, d) for a, b, c, d in sorted(worst, reverse=True)[:6]], missing_models=len(world.missing), seconds=round(time.time() - t0, 1))
    (out / "report.json").write_text(json.dumps(report, indent=1, ensure_ascii=False) + "\n")
    # Nothing grows here but the map has tufts of its own: AshenGround.h keeps drawing them.
    if count or not len(original):
        (out / "ready").write_text("ready\n")
    print(f"{name.upper()} sztuk={count} keepout={bad} za_wysokie={tall} na_m2={report.get('per_m2')} kolor={report['colour_off'][:2]} {report['seconds']} s")
    print("  ", report["kinds"])
    for l, w in report["why"].items():
        print("  ", l, w)
    if bad or tall:
        raise SystemExit("odbiór: rośliny w strefie zakazu albo za wysokie")


if __name__ == "__main__":
    todo = [m.lower() for m in (MAPS if sys.argv[1:] == ["all"] else sys.argv[1:])]
    table = {k: v for f in ("meshes.json", "wood.json") for k, v in json.loads((ROOT / "Private/Veg" / f).read_text())["kinds"].items()}
    failed = []
    for m in todo:
        try:
            run(m, table)
        except SystemExit as e:
            failed.append(f"{m}: {e}")
    if failed:
        raise SystemExit("\n".join(failed))
