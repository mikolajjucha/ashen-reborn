"""<Tag>Facades: painted windows, doors, arches, pilasters and mouldings get a body.

For every map (RB_MAP, L00 too). Run from Private/ after the map's materials:
  RB_MAP=l05_a python3 ../Tools/facade_relief.py
The bodies are the kits of facade_kit.py, one per texture, so nothing here knows
a map, a place or a texture. Here they are laid on the walls:
 - every wall triangle is divided by the kit cells lying on it and moved along
   its normal; where two cells differ in height a reveal joins them, its picture
   running on from the higher side instead of being stretched;
 - at the edge of a wall the heights of both sides are compared. Equal ones meet
   on the mitre of the corner, the rest is closed by a cap, so nothing opens;
 - out of the wall by RAISE at most, into it by SINK, and by less where another
   surface lies behind it; a body of which hardly anything is seen stays flat;
 - the walls nearest the player's way come first, until the map's limit.
Writes <Tag>Facades/<sector>.glb and spec.json; a map whose inputs did not change
is skipped (--force builds it again).
"""
import argparse
import hashlib
import json
import multiprocessing as mp
import os
import resource
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
import facade_kit as kits  # noqa: E402

RAISE, SINK = 4.5 / 2.54, 25 / 2.54     # Source units
SPARE = .8                              # left between a recess and what lies behind it
LEAST = .35                             # lower bodies are not worth their triangles
STEEP = .35                             # walls: at most this much of the normal is up or down
SEEN = .25                              # share of a body that has to be on the wall
L00 = os.environ.get("RB_MAP", "l01_a").lower() == "l00"
if L00:
    os.environ["RB_MAP"] = "l01_a"      # maps.py knows the maps after L00 only
from l00_bones import UNIT, Glb, add_part, new_file, new_mesh, norm, slot, source  # noqa: E402
from maps import TAG as _TAG  # noqa: E402
TAG = "L00" if L00 else _TAG


# ---- kits ----------------------------------------------------------------

class Kit:
    def __init__(self, shapes, size):
        self.size = W, H = size
        cells = kits.build(shapes, size)
        comp = np.array(kits.groups(cells, size))
        self.plane = np.array([h for _, h in cells])
        owner = {}
        for i, (p, _) in enumerate(cells):
            for s, e in zip(p.tolist(), np.roll(p, -1, 0).tolist()):
                owner[tuple(s), tuple(e)] = i
        # Reveals: p, q, cells a and b (b in the tile dx, dy further), second = the
        # same edge seen from b, used only where a's tile is left flat.
        rows = []
        for (s, e), i in owner.items():
            j, move, second = owner.get((e, s)), (0, 0), 0
            if j is None:
                for k, L in ((0, W), (1, H)):
                    if s[k] == e[k] and s[k] in (0, L):
                        a, b = list(s), list(e)
                        a[k] = b[k] = L - s[k]
                        j = owner.get((tuple(b), tuple(a)))
                        move = tuple((1 if s[k] else -1) if x == k else 0 for x in (0, 1))
                        second = int(s[k] == 0)
                if j is None:
                    continue
            elif (e, s) < (s, e):
                continue
            pq = np.array([s, e])
            ha = pq @ self.plane[i][:2] + self.plane[i][2]
            hb = (pq - np.array(move) * size) @ self.plane[j][:2] + self.plane[j][2]
            if (comp[i] or comp[j]) and (abs(ha - hb).max() > .02 or move != (0, 0) and abs(ha).max() > .02):
                rows.append((*s, *e, *ha, *hb, comp[i], comp[j], *move, second))
        self.segs = np.array(rows, float).reshape(-1, 13)
        solid = [i for i, (p, _) in enumerate(cells) if abs(kits.area(p)) > 1e-3]
        self.cells = [cells[i][0] for i in solid]
        self.comp, self.plane = comp[solid], self.plane[solid]
        self.start = np.cumsum([0] + [len(p) for p in self.cells])[:-1]
        self.points = np.vstack(self.cells)
        self.height = np.array([max(abs(p @ h[:2] + h[2])) for p, h in zip(self.cells, self.plane)])
        top = np.concatenate([p @ h[:2] + h[2] for p, h in zip(self.cells, self.plane)])
        self.top, self.deep = max(top.max(), 0), max(-top.min(), 0)
        self.area = {c: sum(abs(kits.area(p)) for p, k in zip(self.cells, self.comp) if k == c) for c in set(self.comp.tolist())}
        faces = [triangles(p) for p in self.cells]
        self.mesh = np.vstack(faces)                       # triangle corners, texels
        self.cell_of = np.repeat(np.arange(len(faces)), [len(f) for f in faces])
        self.each = np.array([len(f) for f in faces])
        self.rim = self.border()

    def border(self):
        """The tile's outline with every kit corner on it."""
        W, H = self.size
        p = np.unique(self.points, axis=0)
        a, b = p[p[:, 1] == 0], p[p[:, 0] == W]
        c, d = p[p[:, 1] == H][::-1], p[p[:, 0] == 0][::-1]
        r = np.vstack((a, b[b[:, 1] > 0], c[c[:, 0] < W], d[(d[:, 1] < H) & (d[:, 1] > 0)]))
        return r


def cross(a, b):
    """np.cross of two single vectors, without its overhead."""
    a0, a1, a2 = a.tolist()
    b0, b1, b2 = b.tolist()
    return np.array([a1 * b2 - a2 * b1, a2 * b0 - a0 * b2, a0 * b1 - a1 * b0])


def crosses(a, b):
    """np.cross of two lists of vectors."""
    a, b = a.T, b.T
    return np.array([a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]).T


def thin(t):
    """Height of the thinnest of the triangles (n, 3, 2+)."""
    d = np.roll(t[:, :, :2], -1, 1) - t[:, :, :2]
    area = np.abs(d[:, 0, 0] * d[:, 1, 1] - d[:, 0, 1] * d[:, 1, 0])
    return (area / np.maximum(np.hypot(d[:, :, 0], d[:, :, 1]).max(1), 1e-9)).min()


def triangles(p):
    """Triangles (n, 3, columns) of a cell; corners in the middle of a side stay used."""
    d0, d1 = p[:, :2] - np.roll(p[:, :2], 1, 0), np.roll(p[:, :2], -1, 0) - p[:, :2]
    turn = d0[:, 0] * d1[:, 1] - d0[:, 1] * d1[:, 0]
    size = np.hypot(*d0.T) * np.hypot(*d1.T)
    n = len(p)
    if n == 3:
        return p[None]
    if (turn > 1e-4 * size).all():
        fan = np.stack((np.repeat(p[:1], n - 2, 0), p[1:-1], p[2:]), 1)
    else:
        real = p[turn > 1e-4 * size]
        mid = (real if len(real) > 2 else p).mean(0)
        fan = np.stack((np.repeat(mid[None], n, 0), p, np.roll(p, -1, 0)), 1)
    # Nanite turns needles over when it simplifies a flat face, and they shine: cut the cell
    # so that its thinnest triangle is as thick as possible.
    if n > 24 or thin(fan) > .3:
        return fan
    x, y = p[:, 0].tolist(), p[:, 1].tolist()
    best, cut = {(i, i + 1): 1e9 for i in range(n)}, {}
    for span in range(2, n):
        for i in range(n - span):
            k = i + span
            top = (-1e9, i + 1)
            for j in range(i + 1, k):
                area = (x[j] - x[i]) * (y[k] - y[i]) - (y[j] - y[i]) * (x[k] - x[i])
                side = max((x[j] - x[i]) ** 2 + (y[j] - y[i]) ** 2, (x[k] - x[i]) ** 2 + (y[k] - y[i]) ** 2,
                           (x[k] - x[j]) ** 2 + (y[k] - y[j]) ** 2) ** .5
                top = max(top, (min(area / max(side, 1e-9), best[i, j], best[j, k]), j))
            best[i, k], cut[i, k] = top
    if best[0, n - 1] <= thin(fan):
        return fan
    todo, out = [(0, n - 1)], []
    while todo:
        i, k = todo.pop()
        if k - i > 1:
            j = cut[i, k]
            out.append((i, j, k))
            todo += [(i, j), (j, k)]
    return p[np.array(out)]


class Pictures:
    """Colour and normal of a material: in the map's file or in the shared library."""

    def __init__(self, glb):
        self.glb = glb
        self.own = {m["name"]: m for m in glb.doc["materials"] if "baseColorTexture" in m.get("pbrMetallicRoughness", {})}
        meta = Path("SharedMeta/materials.json")
        self.shared = json.loads(meta.read_text())["assets"] if meta.is_file() else {}

    def get(self, name):
        if name in self.own:
            return self.glb.picture(name, "D"), self.glb.picture(name, "N") if "normalTexture" in self.own[name] else None
        row = self.shared.get("MI_" + name.split("_", 1)[1], {}).get("textures", {})
        load = lambda k: Image.open("SharedTex/%s.png" % row[k]).convert("RGB") if k in row else None
        return load("D"), load("N")


# ---- the map -------------------------------------------------------------

def files():
    """Sector name -> Glb that holds it now; relief of L00 stays under the facades."""
    main = Path(TAG + "Materials") / (TAG + "Stone.glb")
    base = Glb(main)
    out = [(base, m, main) for m in base.doc["meshes"]]
    if L00:
        for i, (_, m, _) in enumerate(out):
            name = "L00Stone" if m["name"] == "Sector000" else m["name"]
            path = Path("L00Walls") / (name + ".glb")
            if path.is_file():
                g = Glb(path)
                out[i] = g, g.doc["meshes"][0], path
    return base, out


def way():
    if L00:
        from l00_walls import way as nodes
        p = nodes(())
        return np.unique(np.round(p / 48), axis=0) * 48
    import chapter
    import map_walls
    import mesh
    chosen, _ = chapter.select_maps(chapter.ROOT / "mm/gameinfo.txt")
    mesh.b = chosen.read_bytes()
    return map_walls.way()


def distance(p, nodes):
    from map_walls import to_way
    return to_way(p, nodes)


class World:
    """Every triangle of the map's stone in one place."""

    def __init__(self, sectors):
        P, U, C, N, M, S = [], [], [], [], [], []
        self.parts, self.names, self.dense = [], [], {}
        for s, (glb, mesh, path) in enumerate(sectors):
            self.names.append(mesh["name"])
            for part in mesh["primitives"]:
                at, title = part["attributes"], glb.doc["materials"][part["material"]]["name"]
                many = glb.doc["accessors"][part["indices"] if "indices" in part else at["POSITION"]]["count"] // 3
                if path and path.parent.name.endswith("Walls") and many > 5000:
                    # Real relief already (the walls export divided it): only
                    # carried over. Building facade bodies on its fine mesh
                    # would spend the whole triangle budget on a few walls and
                    # starve the flat textures that still need their bodies.
                    self.dense[len(self.parts)] = glb, part
                    self.parts.append((s, title, "COLOR_0" in at))
                    continue
                p = source(glb.array(at["POSITION"]))
                f = glb.array(part["indices"]).reshape(-1, 3).astype(np.int64) if "indices" in part else np.arange(len(p)).reshape(-1, 3)
                n = glb.array(at["NORMAL"]).astype(float)[:, [0, 2, 1]] * [1, -1, 1]
                c = glb.array(at["COLOR_0"]).astype(float) if "COLOR_0" in at else None
                if c is not None and c.shape[1] == 3:
                    c = np.column_stack((c, np.ones(len(c))))
                P.append(p[f])
                U.append(glb.array(at["TEXCOORD_0"]).astype(float)[f])
                C.append(np.ones((len(f), 3, 4)) if c is None else c[f])
                N.append(n[f])
                M += [len(self.parts)] * len(f)
                S += [s] * len(f)
                self.parts.append((s, title, c is not None))
        self.P, self.U, self.C, self.N = (np.concatenate(x) for x in (P, U, C, N))
        self.part, self.sector = np.array(M), np.array(S)
        g = np.cross(self.P[:, 1] - self.P[:, 0], self.P[:, 2] - self.P[:, 0])
        self.area = norm(g) / 2
        self.n = g / np.maximum(norm(g), 1e-12)[:, None]
        self.lo, self.hi = self.P.min(1), self.P.max(1)


class Edges:
    """Which triangle lies along which stretch of an edge."""
    CELL = 96.

    def __init__(self, P):
        self.P = P
        a = P.reshape(-1, 3)
        b = P[:, [1, 2, 0]].reshape(-1, 3)
        steps = np.maximum(np.ceil(norm(b - a) / (self.CELL * .5)).astype(int), 1) + 1
        who = np.repeat(np.arange(len(a)), steps)
        k = np.arange(len(who)) - np.repeat(np.cumsum(steps) - steps, steps)
        x = a[who] + (b - a)[who] * (k / (steps[who] - 1))[:, None]
        c = np.floor(x / self.CELL).astype(np.int64)
        rows = np.unique(np.column_stack((c, who)), axis=0)
        order = self.key(rows[:, :3])
        o = np.argsort(order, kind="stable")
        self.keys, first = np.unique(order[o], return_index=True)
        self.first = np.append(first, len(o))
        self.who = rows[o, 3]
        self.a, self.b = a, b

    @staticmethod
    def key(c):
        return ((c[..., 0] + 4096) << 40) + ((c[..., 1] + 4096) << 20) + c[..., 2] + 4096

    def along(self, e, tol=.06):
        """[(t0, t1, other edge)] for edge e, t in 0..1."""
        a, b = self.a[e], self.b[e]
        d = b - a
        size = np.sqrt(d @ d)
        if size < .05:
            return []
        lo = np.floor((np.minimum(a, b) - .1) / self.CELL).astype(np.int64)
        hi = np.floor((np.maximum(a, b) + .1) / self.CELL).astype(np.int64)
        g = np.stack(np.meshgrid(*(np.arange(x, y + 1) for x, y in zip(lo, hi)), indexing="ij"), -1).reshape(-1, 3)
        if len(g) > 8:          # only the cells the edge runs through
            s = np.linspace(0, 1, int(size / self.CELL * 4) + 2)[:, None]
            x = a + d * s
            g = np.unique(np.vstack([np.floor((x + o) / self.CELL).astype(np.int64) for o in (-.1, .1)]), axis=0)
        ks = self.key(g)
        i = np.searchsorted(self.keys, ks)
        i = i[(i < len(self.keys))]
        ks = ks[:len(i)] if len(i) == len(ks) else ks[np.searchsorted(self.keys, ks) < len(self.keys)]
        i = i[self.keys[i] == ks]
        if not len(i):
            return []
        w = np.unique(np.concatenate([self.who[self.first[k]:self.first[k + 1]] for k in i]))
        w = w[w // 3 != e // 3]
        u = d / size
        ra, rb = self.a[w] - a, self.b[w] - a
        ta, tb = ra @ u, rb @ u
        near = (norm(ra - ta[:, None] * u) < tol) & (norm(rb - tb[:, None] * u) < tol)
        t0, t1 = np.minimum(ta, tb).clip(0, size), np.maximum(ta, tb).clip(0, size)
        near &= t1 - t0 > .05
        return [(x / size, y / size, int(k)) for x, y, k in zip(t0[near], t1[near], w[near])]


def clip_all(poly, planes):
    """Convex polygon in space against n x <= c; None when nothing is left."""
    for n, c in planes:
        d = poly @ n - c
        if (d <= 0).all():
            continue
        if (d >= 0).all():
            return None
        out = []
        for i in range(len(poly)):
            j = (i + 1) % len(poly)
            if d[i] <= 0:
                out.append(poly[i])
            if d[i] * d[j] < 0:
                out.append(poly[i] + (poly[j] - poly[i]) * (d[i] / (d[i] - d[j])))
        poly = np.array(out)
    return poly if len(poly) > 2 else None


def flat_area(poly):
    g = np.cross(poly[1:-1] - poly[0], poly[2:] - poly[0]).sum(0)
    return .5 * float(np.sqrt(g @ g))


# ---- parallel work (fork: workers inherit the Facades, read-only) ---------

PAR = None


def jobs():
    """Worker processes for divide/lay; RB_FACADE_JOBS=1 keeps the old path."""
    try:
        return max(1, min(6, int(os.environ.get("RB_FACADE_JOBS", "5"))))
    except ValueError:
        return 1


def chunks(items, n):
    items = list(items)
    k = (len(items) + n - 1) // n
    return [items[i:i + k] for i in range(0, len(items), k)]


def _divide_chunk(chunk):
    return [PAR._divide_one(i, tiles) for i, tiles in chunk]


def _lay_chunk(chunk):
    return [(i, *PAR._lay_one(i, PAR._live_set)) for i in chunk]


def _scale_chunk(chunk):
    return [PAR._scale_one(kv) for kv in chunk]


class Facades:
    def __init__(self, world, kit_of, nodes, limit, decals, solid=None, only=None, spot=None):
        """kit_of: part -> Kit or None. solid: the map without relief, for what lies behind."""
        w = self.w = world
        self.solid = solid or world
        self.kit = [kit_of.get(k) for k in range(len(w.parts))]
        has = np.array([k is not None for k in self.kit])
        size = np.array([k.size if k else (1, 1) for k in self.kit], float)
        self.T = w.U * size[w.part][:, None]
        d1, d2 = self.T[:, 1] - self.T[:, 0], self.T[:, 2] - self.T[:, 0]
        det = d1[:, 0] * d2[:, 1] - d1[:, 1] * d2[:, 0]
        ok = has[w.part] & (abs(w.n[:, 2]) < STEEP) & (w.area > 2) & (abs(det) > 1e-3)
        self.ids = np.flatnonzero(ok)
        self.J, self.s, self.unmap = {}, {}, {}
        for i in self.ids.tolist():
            m = np.array([d1[i], d2[i]])
            J = np.linalg.solve(m, np.array([w.P[i, 1] - w.P[i, 0], w.P[i, 2] - w.P[i, 0]]))
            self.J[i] = J
            self.s[i] = float(np.sqrt(2 * w.area[i] / abs(det[i])))
        keep = [i for i in self.ids.tolist() if self.fits(i)]
        if only is not None:            # trial/cache: only these sectors
            keep = [i for i in keep if int(w.sector[i]) in only]
        if spot is not None:            # trial: only near this point (x, y, z, r)
            c, r = np.array(spot[:3], float), float(spot[3])
            keep = [i for i in keep if norm(w.P[i].mean(0) - c) < r]
        self.ids = np.array(keep, int)
        self.is_wall = np.zeros(len(w.P), bool)
        self.is_wall[self.ids] = True
        self.edges = Edges(w.P)
        self.links, self.inner = {}, {}
        self.out = {}
        self.join()
        self.choose(nodes, limit)
        self.divide()
        self.scale(decals)
        self.ration(limit)
        self.lay()

    def fits(self, i):
        """A picture stretched or sheared on its wall has no proper body."""
        a, b = norm(self.J[i][0]), norm(self.J[i][1])
        return max(a, b) < 2.5 * min(a, b) and abs(self.J[i][0] @ self.J[i][1]) < .35 * a * b

    def link(self, i):
        """Per edge of i: [(t0, t1, other edge or -1, k or None)]; k is how far a point
        moves past the edge for each unit out of the wall, None on the same plane."""
        if i in self.links:
            return self.links[i]
        w, out = self.w, []
        for e in range(3 * i, 3 * i + 3):
            rows = []
            for t0, t1, o in self.edges.along(e):
                j = o // 3
                c = float(w.n[i] @ w.n[j])
                if w.area[j] < 1e-3 or c < -.999:
                    continue
                flat = c > .9995
                rows.append((not (flat and w.part[i] == w.part[j]), not flat, not self.is_wall[j], t0, t1, o, flat))
            rows.sort()
            free, mine = [(0., 1.)], []
            for *_, t0, t1, o, flat in rows:
                rest = []
                for a, b in free:
                    x, y = max(a, t0), min(b, t1)
                    if y - x < 1e-4:
                        rest.append((a, b))
                        continue
                    mine.append((x, y, o, flat))
                    rest += [r for r in ((a, x), (y, b)) if r[1] - r[0] > 1e-4]
                free = rest
            mine += [(a, b, -1, False) for a, b in free]
            out.append(sorted(mine))
        self.links[i] = out
        return out

    def inward(self, i, e):
        u = self.inner.get((i, e))
        if u is None:
            u = cross(self.w.n[i], self.edges.b[3 * i + e] - self.edges.a[3 * i + e])
            u = self.inner[i, e] = u / max(np.sqrt(u @ u), 1e-12)
        return u

    def join(self):
        """Walls on which one picture runs on: a common group and common tile numbers."""
        w, T = self.w, self.T
        self.group, self.shift = {}, {}
        for first in self.ids.tolist():
            if first in self.group:
                continue
            g = len(self.group)
            self.group[first], self.shift[first] = g, np.zeros(2)
            todo = [first]
            while todo:
                i = todo.pop()
                inv = np.linalg.pinv(self.J[i])
                for e, rows in enumerate(self.link(i)):
                    a, b = self.edges.a[3 * i + e], self.edges.b[3 * i + e]
                    for t0, t1, o, flat in rows:
                        j = o // 3
                        if o < 0 or not flat or not self.is_wall[j] or j in self.group:
                            continue
                        if self.kit[w.part[i]] is not self.kit[w.part[j]]:
                            continue
                        x = a + (b - a) * np.array([[t0], [t1]])
                        ti = T[i, 0] + (x - w.P[i, 0]) @ inv
                        tj = T[j, 0] + (x - w.P[j, 0]) @ np.linalg.pinv(self.J[j])
                        size = np.array(self.kit[w.part[i]].size, float)
                        step = np.round((tj - ti).mean(0) / size)
                        if abs(tj - ti - step * size).max() > 1.2:
                            continue
                        self.group[j], self.shift[j] = g, self.shift[i] + step
                        todo.append(j)
        for i in self.ids.tolist():
            self.T[i] = T[i] - self.shift[i] * self.kit[w.part[i]].size

    def choose(self, nodes, limit):
        """Tiles near enough to the way, and how near."""
        w, rows = self.w, {}
        pairs, middle = [], []
        for i in self.ids.tolist():
            kit, T = self.kit[w.part[i]], self.T[i]
            lo = np.floor(T.min(0) / kit.size + 1e-4).astype(int)
            hi = np.ceil(T.max(0) / kit.size - 1e-4).astype(int)
            if (hi - lo).prod() > 4000:
                continue
            for x in range(lo[0], hi[0]):
                for y in range(lo[1], hi[1]):
                    p = clip_flat(T, x * kit.size[0], y * kit.size[1], (x + 1) * kit.size[0], (y + 1) * kit.size[1])
                    if p is None:
                        continue
                    size = abs(kits.area(p))
                    if size < .5:
                        continue
                    pairs.append((i, x, y, size / (kit.size[0] * kit.size[1])))
                    near = np.vstack((p, p.mean(0)))
                    middle.append((w.P[i, 0] + (near - T[0]) @ self.J[i], len(near)))
        if not pairs:
            self.on, self.pairs = {}, []
            return
        d = distance(np.vstack([m for m, _ in middle]), nodes)
        d = np.minimum.reduceat(d, np.cumsum([0] + [n for _, n in middle])[:-1])
        for (i, x, y, share), far in zip(pairs, d):
            r = rows.setdefault((self.group[i], x, y), [1e9, 0., self.kit[w.part[i]]])
            r[0] = min(r[0], far)
            r[1] += share
        self.on = {key: far for key, (far, _, _) in rows.items() if far * UNIT <= limit["far_m"]}
        self.pairs = [(i, x, y) for i, x, y, _ in pairs]

    def _divide_one(self, i, tiles):
        kit, T, out = self.kit[self.w.part[i]], self.T[i], {}
        for x, y in tiles:
            move = np.array([x, y], float) * kit.size
            lines = np.array(kits.sides(T - move))
            D = kit.points @ lines[:, :2].T - lines[:, 2]
            # Distances on the wall, in Source units: one tolerance for all.
            D *= self.s[i]
            far = np.maximum.reduceat(D, kit.start)
            near = np.minimum.reduceat(D, kit.start)
            whole = (far < -.01).all(1)
            cutting = np.flatnonzero(~whole & (near < -.002).all(1))
            polys = []
            for c in cutting.tolist():
                p = kit.cells[c]
                for a, b, z in lines:
                    p, _ = kits.cut(p, a, b, z)
                    if p is None or len(p) < 3:
                        break
                else:
                    if abs(kits.area(p)) > 1e-3:
                        polys.append((c, p))
            out[i, x, y] = np.flatnonzero(whole), polys
        return out

    def divide(self):
        """Kit cells cut by their triangle."""
        self.pieces, self.active = {}, {}
        for i, x, y in self.pairs:
            if (self.group[i], x, y) in self.on:
                self.active.setdefault(i, []).append((x, y))
        items = list(self.active.items())
        n = jobs()
        if n > 1 and len(items) > 200:
            global PAR
            PAR = self
            with mp.get_context("fork").Pool(n) as pool:
                merged = {}
                for part in pool.map(_divide_chunk, chunks(items, n * 8)):
                    for d in part:
                        merged.update(d)
            self.pieces = {(i, x, y): merged[i, x, y] for i, x, y in self.pairs if (i, x, y) in merged}
        else:
            for i, tiles in items:
                self.pieces.update(self._divide_one(i, tiles))

    def scale(self, decals):
        """How much of its height each body keeps: (up, down) by group, tile, body."""
        w, seen = self.w, {}
        for (i, x, y), (whole, polys) in self.pieces.items():
            kit, g = self.kit[w.part[i]], self.group[i]
            for c, p in [(c, kit.cells[c]) for c in whole.tolist()] + polys:
                k = int(kit.comp[c])
                if not k:
                    continue
                r = seen.setdefault((g, x, y, k), [0., np.full(2, 1e9), np.full(2, -1e9), i])
                r[0] += abs(kits.area(p))
                r[1], r[2] = np.minimum(r[1], p.min(0)), np.maximum(r[2], p.max(0))
        self.keep = {}
        self.thin = self.covered = self.cut_off = 0
        self._behind = np.column_stack((self.solid.lo, self.solid.hi))
        self._decals = decals
        items = list(seen.items())
        n = jobs()
        if n > 1 and len(items) > 200:
            global PAR
            PAR = self
            with mp.get_context("fork").Pool(n) as pool:
                done = [row for part in pool.map(_scale_chunk, chunks(items, n * 8)) for row in part]
        else:
            done = [self._scale_one(kv) for kv in items]
        for key, val, thin, covered, cut_off in done:
            self.thin += thin
            self.covered += covered
            self.cut_off += cut_off
            if val is not None:
                self.keep[key] = val

    def _scale_one(self, kv):
        (g, x, y, k), (area, lo, hi, i) = kv
        w, kit, s = self.w, self.kit[self.w.part[i]], self.s[i]
        thin = covered = cut_off = 0
        if k > 0 and area < SEEN * kit.area[k]:
            return (g, x, y, k), None, thin, covered, 1
        up = min(1., RAISE / max(kit.top * s, 1e-9))
        down = min(1., SINK / max(kit.deep * s, 1e-9))
        deep = kit.deep * s * down
        if deep > LEAST:
            move = np.array([x, y], float) * kit.size
            T0, n, J = self.T[i, 0], w.n[i], self.J[i]
            at = lambda t: w.P[i, 0] + (np.asarray(t, float) + move - T0) @ J
            box = np.array([at(lo), at([hi[0], lo[1]]), at(hi), at([lo[0], hi[1]])])
            size = flat_area(box)
            room, hit = self.room(box, n, deep + SPARE, self._behind)
            if hit:
                room = room / 2 if self.solid is not w or self.is_wall[hit - 1] else room
                down *= np.clip((room - SPARE) / deep, 0, 1)
                thin = 1
            if down * kit.deep * s > LEAST and self._decals is not None and self.painted(box, n, self._decals) > .1 * size:
                down = 0
                covered = 1
        val = (up, down) if max(up * kit.top, down * kit.deep) * s > LEAST else None
        return (g, x, y, k), val, thin, covered, cut_off

    def ration(self, limit):
        """Nearest to the way first until the map's limit; the rest stays flat."""
        cost = {}
        kept = {k[:3] for k in self.keep}
        for (i, x, y), (whole, polys) in self.pieces.items():
            key = self.group[i], x, y
            if key in kept:
                kit = self.kit[self.w.part[i]]
                share = (len(whole) + len(polys)) / len(kit.cells)
                cost[key] = cost.get(key, 0) + kit.each[whole].sum() + sum(len(p) for _, p in polys) + 2.2 * share * len(kit.segs)
        used, self.reach, self.tiles, self.drawn = 0, 0., len(cost), 0
        for key in sorted(cost, key=lambda k: (self.on[k], k)):
            used += cost[key]
            if used > limit["triangles"]:
                kept.discard(key)
            else:
                self.reach, self.drawn = self.on[key] * UNIT, self.drawn + 1
        self.keep = {k: v for k, v in self.keep.items() if k[:3] in kept}

    def room(self, box, n, deep, behind):
        """Distance to the nearest surface behind a footprint."""
        whole = np.vstack((box, box - n * deep))
        lo, hi = whole.min(0), whole.max(0)
        ids = np.flatnonzero(((behind[:, :3] <= hi) & (behind[:, 3:] >= lo)).all(1))
        mid, c0 = box.mean(0), float(n @ box[0])
        planes = [(n, c0 - .3), (-n, deep - c0)]
        for a, b in zip(box, np.roll(box, -1, 0)):
            m = cross(b - a, n)
            m /= max(norm(m), 1e-9)
            if m @ (mid - a) > 0:
                m = -m
            planes.append((m, float(m @ a) - min(1., .3 * abs(m @ (mid - a)))))
        best, who = deep, 0
        for j in ids.tolist():
            p = clip_all(self.solid.P[j], planes)
            if p is not None:
                d = float(c0 - (p @ n).max())
                if d < best:
                    best, who = d, j + 1
        return best, who

    def painted(self, box, n, decals):
        lo, hi = box.min(0) - 1.5, box.max(0) + 1.5
        ids = np.flatnonzero(((decals.min(1) <= hi) & (decals.max(1) >= lo)).all(1))
        if not len(ids):
            return 0.
        mid, c0 = box.mean(0), float(n @ box[0])
        planes = [(n, c0 + 1.5), (-n, 1.5 - c0)]
        for a, b in zip(box, np.roll(box, -1, 0)):
            m = cross(b - a, n)
            m = -m if m @ (mid - a) > 0 else m
            planes.append((m, float(m @ a)))
        rest = [clip_all(decals[j], planes) for j in ids.tolist()]
        return sum(flat_area(p) for p in rest if p is not None)

    # ---- geometry --------------------------------------------------------

    def heights(self, i, x, y, comps, h):
        """Texel heights of bodies in world units."""
        g, s = self.group[i], self.s[i]
        out = np.zeros(len(h))
        for k in np.unique(comps):
            row = self.keep.get((g, x, y, int(k)))
            if k and row:
                at = comps == k
                out[at] = np.where(h[at] > 0, h[at] * row[0], h[at] * row[1]) * s
        return out

    def corners(self):
        """Constraints of the corners: a point stays on the mitre of every edge there."""
        w, out = self.w, {}
        for i in self.live:
            for e, rows in enumerate(self.link(i)):
                a, b = self.edges.a[3 * i + e], self.edges.b[3 * i + e]
                u = self.inward(i, e)
                for t0, t1, o, flat in rows:
                    if flat:
                        continue
                    k = self.slide(i, u, o)
                    for t in (t0, t1):
                        out.setdefault((self.group[i], self.spot(a + (b - a) * t)), []).append((u, k))
        self.corner = out

    @staticmethod
    def spot(p):
        return tuple(np.floor(p * 8 + .2931).astype(int).tolist())

    def slide(self, i, u, o):
        j = o // 3
        if o < 0 or j not in self.live:
            return 0.
        c = float(self.w.n[i] @ self.w.n[j])
        return -float(self.w.n[j] @ u) / (1 + c) if c > -.6 else 0.

    def turn(self, i, p):
        """Where a point of triangle i goes for each unit out of the wall."""
        n = self.w.n[i]
        rules = self.corner.get((self.group[i], self.spot(p)))
        if rules is not None and not any(k for _, k in rules):
            return n
        if rules is None:
            rules = []
            for e in range(3):
                a, b = self.edges.a[3 * i + e], self.edges.b[3 * i + e]
                d = b - a
                size = d @ d
                t = (p - a) @ d / size
                u = self.inward(i, e)
                if abs((p - a) @ u) > .02 or not -1e-3 < t < 1.001:
                    continue
                for t0, t1, o, flat in self.link(i)[e]:
                    if t0 - 1e-6 <= t <= t1 + 1e-6 and not flat:
                        rules.append((u, self.slide(i, u, o)))
                        break
        if not rules or all(k == 0 for _, k in rules):
            return n
        A = np.array([u for u, _ in rules] + [n])
        t = np.linalg.lstsq(A, np.array([-k for _, k in rules] + [0.]), rcond=.05)[0]
        size = norm(t)
        return n + t * min(1., 2.5 / max(size, 1e-9))

    def _emit_row(self, i, tri, t, normal=None):
        """(part, rows) of emit(), without touching self.out (worker-safe)."""
        w = self.w
        g = crosses(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
        size = np.sqrt((g * g).sum(1))
        ok = size > 1e-5
        if not ok.any():
            return None
        tri, t, g = tri[ok], t[ok], g[ok] / size[ok][:, None]
        weight = self.weights(i, t)
        if normal is None:
            soft = (weight[..., None] * w.N[i][None, None]).sum(2)
            soft += g[:, None] - w.n[i]
        else:
            soft = np.repeat(g[:, None], 3, 1)
        soft /= np.maximum(norm(soft), 1e-9)[..., None]
        colour = np.clip((weight[..., None] * w.C[i][None, None]).sum(2), 0, 1)
        uv = (t + self.shift[i] * self.kit[w.part[i]].size) / self.kit[w.part[i]].size
        return int(w.part[i]), (tri.reshape(-1, 3), soft.reshape(-1, 3), uv.reshape(-1, 2), colour.reshape(-1, 4))

    def emit(self, i, tri, t, normal=None):
        """tri (m, 3, 3) world corners, t (m, 3, 2) texels of triangle i."""
        row = self._emit_row(i, tri, t, normal)
        if row is not None:
            self.out.setdefault(row[0], []).append(row[1])

    def weights(self, i, t):
        T = self.T[i]
        m = np.linalg.inv(np.array([T[1] - T[0], T[2] - T[0]]))
        b = (t - T[0]) @ m
        return np.stack((1 - b[..., 0] - b[..., 1], b[..., 0], b[..., 1]), -1)

    def quad(self, i, base, ways, low, high, t, side, want):
        """Strip between two heights over the line base[0]-base[1]. side: unit texel step
        towards the higher part; want: the way it has to face."""
        s = self.s[i]
        parts = [(low, high)]
        if (high[0] - low[0]) * (high[1] - low[1]) < 0:     # the heights cross
            r = (high[0] - low[0]) / ((high[0] - low[0]) - (high[1] - low[1]))
            m = base[0] + (base[1] - base[0]) * r
            way_ = ways[0] + (ways[1] - ways[0]) * r
            tm, hm = t[0] + (t[1] - t[0]) * r, low[0] + (low[1] - low[0]) * r
            self.quad(i, [base[0], m], [ways[0], way_], (low[0], hm), (high[0], hm), [t[0], tm], side, want)
            self.quad(i, [m, base[1]], [way_, ways[1]], (hm, low[1]), (hm, high[1]), [tm, t[1]], side, want)
            return
        for lo, hi in parts:
            if hi[0] + hi[1] < lo[0] + lo[1]:
                lo, hi, side, want = hi, lo, -side, -want
            p = np.array([base[0] + ways[0] * lo[0], base[1] + ways[1] * lo[1], base[1] + ways[1] * hi[1], base[0] + ways[0] * hi[0]])
            q = np.array([t[0] + side * (hi[0] - lo[0]) / s, t[1] + side * (hi[1] - lo[1]) / s, t[1], t[0]])
            tri, uv = p[[[0, 1, 2], [0, 2, 3]]], q[[[0, 1, 2], [0, 2, 3]]]
            g = crosses(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]).sum(0)
            if g @ want < 0:
                tri, uv = tri[:, ::-1], uv[:, ::-1]
            self.strips.setdefault(i, []).append((tri, uv))

    def _lay_one(self, i, live):
        """Rows, rim and strips of one live triangle (worker-safe)."""
        w = self.w
        rim, strips, payloads = {}, {}, []
        old_strips, self.strips = self.strips, strips
        try:
            kit, T, J, n, s = self.kit[w.part[i]], self.T[i], self.J[i], w.n[i], self.s[i]
            P0 = w.P[i, 0]
            world = lambda t: P0 + (t - T[0]) @ J
            lines = [(self.edges.a[3 * i + e], self.edges.b[3 * i + e] - self.edges.a[3 * i + e], self.inward(i, e)) for e in range(3)]
            marks = []
            for e, rows in enumerate(self.link(i)):
                marks.append([t for t0, t1, *_ in rows for t in (t0, t1) if 1e-5 < t < 1 - 1e-5])
            span = T.max(0), T.min(0)
            lo = np.floor(span[1] / kit.size + 1e-4).astype(int)
            hi = np.ceil(span[0] / kit.size - 1e-4).astype(int)

            turn_over = np.linalg.det(np.array([J[0], J[1], n])) < 0

            def polygon(p, comp, plane, x, y):
                """A cell that touches the triangle's edge."""
                move = np.array([x, y], float) * kit.size
                t = p + move
                q = world(t)
                on = [abs((q - a) @ u) < .02 for a, d, u in lines]
                rows = []
                for k in range(len(p)):         # corners where the neighbour changes
                    m = (k + 1) % len(p)
                    rows.append(t[k])
                    for e, (a, d, u) in enumerate(lines):
                        if marks[e] and on[e][k] and on[e][m]:
                            r0, r1 = (q[k] - a) @ d / (d @ d), (q[m] - a) @ d / (d @ d)
                            for r in sorted((r for r in marks[e] if min(r0, r1) + 1e-5 < r < max(r0, r1) - 1e-5), reverse=r1 < r0):
                                rows.append(t[k] + (t[m] - t[k]) * (r - r0) / (r1 - r0))
                t = np.array(rows)
                q = world(t)
                h = self.heights(i, x, y, np.full(len(t), comp), (t - move) @ plane[:2] + plane[2])
                on = np.array([abs((q - a) @ u) < .02 for a, d, u in lines])
                moved = np.array([a + (self.turn(i, a) if on[:, k].any() else n) * b if b else a for k, (a, b) in enumerate(zip(q, h))])
                for k in range(len(t)):
                    m = (k + 1) % len(t)
                    for e, (a, d, u) in enumerate(lines):
                        if on[e, k] and on[e, m] and (h[k] or h[m]):
                            r0, r1 = (q[k] - a) @ d / (d @ d), (q[m] - a) @ d / (d @ d)
                            if abs(r1 - r0) > 1e-6:
                                rim.setdefault(3 * i + e, []).append((r0, r1, h[k], h[m]) if r0 < r1 else (r1, r0, h[m], h[k]))
                f = triangles(np.column_stack((t if kits.area(t) > 0 else t * [1, -1], np.arange(len(t)))))
                # triangles() may add the middle point: carry everything by hand then.
                idx = f[..., 2]
                known = (np.arange(3) > 0) | (len(f) == len(t) - 2)
                mid_t, mid_q = t.mean(0), moved.mean(0)
                ii = np.round(idx).astype(int)
                tt = np.where(known[..., None], t[ii], mid_t)
                qq = np.where(known[..., None], moved[ii], mid_q)
                if turn_over != (kits.area(t) < 0):
                    tt, qq = tt[:, ::-1], qq[:, ::-1]
                flats.append((qq, tt))
            flats = []
            for x in range(lo[0], hi[0]):
                for y in range(lo[1], hi[1]):
                    move = np.array([x, y], float) * kit.size
                    got = self.pieces.get((i, x, y))
                    if got is None or (self.group[i], x, y) not in live:
                        p = kit.rim
                        for a, b, z in kits.sides(T - move):
                            p, _ = kits.cut(p, a, b, z)
                            if p is None or len(p) < 3:
                                break
                        else:
                            if abs(kits.area(p)) > 1e-3:
                                polygon(p, 0, np.zeros(3), x, y)
                        got = None
                    if got:
                        whole, polys = got
                        pick = np.isin(kit.cell_of, whole)
                        t = kit.mesh[pick]
                        c = kit.cell_of[pick]
                        h = (t * kit.plane[c][:, None, :2]).sum(-1) + kit.plane[c][:, None, 2]
                        h = self.heights(i, x, y, np.repeat(kit.comp[c], 3), h.ravel())
                        q = world(t.reshape(-1, 2) + move) + n * h[:, None]
                        q, t = q.reshape(-1, 3, 3), t + move
                        if turn_over:
                            q, t = q[:, ::-1], t[:, ::-1]
                        flats.append((q, t))
                        for c, p in polys:
                            polygon(p, kit.comp[c], kit.plane[c], x, y)
                    self.reveals(i, kit, x, y, got is not None, live, world, lines, move)
            if flats:
                payloads.append(self._emit_row(i, *(np.concatenate(x) for x in zip(*flats))))
        finally:
            self.strips = old_strips
        return [r for r in payloads if r is not None], rim, strips

    def lay(self):
        w = self.w
        self.strips = {}
        live = {(g, x, y) for g, x, y, _ in self.keep}
        self.live = {i for i, tiles in self.active.items() if any((self.group[i], x, y) in live for x, y in tiles)}
        self._live_set = live
        self.corners()
        rim = {}
        order = sorted(self.live)
        n = jobs()
        if n > 1 and len(order) > 200:
            global PAR
            PAR = self
            with mp.get_context("fork").Pool(n) as pool:
                done = [row for part in pool.map(_lay_chunk, chunks(order, n * 8)) for row in part]
        else:
            done = [(i, *self._lay_one(i, live)) for i in order]
        for i, payloads, r, strips in sorted(done):
            for part, row in payloads:
                self.out.setdefault(part, []).append(row)
            rim.update(r)
            self.strips.update(strips)
        self.caps(rim)
        for i, rows in self.strips.items():
            self.emit(i, *(np.concatenate(x) for x in zip(*rows)), normal=True)

    def reveals(self, i, kit, x, y, here, live, world, lines, move):
        g, T, J, n = self.group[i], self.T[i], self.J[i], self.w.n[i]
        S = kit.segs
        if not len(S):
            return
        other = np.array([(g, x + int(dx), y + int(dy)) in live for dx, dy in S[:, 10:12]]) if here else None
        if not here:
            return
        S = S[(S[:, 12] == 0) | ~other]
        p, q = S[:, :2] + move, S[:, 2:4] + move
        t0, t1 = np.zeros(len(S)), np.ones(len(S))
        alive = np.ones(len(S), bool)
        for a, b, c in kits.sides(T):
            dp, dq = (p @ [a, b] - c) * self.s[i], (q @ [a, b] - c) * self.s[i]
            alive &= (np.minimum(dp, dq) < -.01)        # lines on the edge belong to caps()
            r = dp / np.where(dp == dq, 1, dp - dq)
            t0 = np.where((dp > 0) & (dq < 0), np.maximum(t0, r), t0)
            t1 = np.where((dp < 0) & (dq > 0), np.minimum(t1, r), t1)
            alive &= ~((dp >= 0) & (dq >= 0))
        alive &= t1 - t0 > 1e-6
        for row, a, b in zip(S[alive], t0[alive], t1[alive]):
            lerp = lambda u, v: np.array([u + (v - u) * a, u + (v - u) * b])
            t = np.array([row[:2] + (row[2:4] - row[:2]) * r for r in (a, b)]) + move
            ha = self.heights(i, x, y, np.full(2, row[8]), lerp(row[4], row[5]))
            hb = self.heights(i, x + int(row[10]), y + int(row[11]), np.full(2, row[9]), lerp(row[6], row[7]))
            if abs(ha - hb).max() < .008:
                continue
            base = world(t)
            d = row[2:4] - row[:2]
            # Cell a has positive area with y down: it lies at (-dy, dx) of its side.
            side = np.array([-d[1], d[0]]) / max(np.hypot(*d), 1e-9)
            ways = [self.turn(i, v) if any(abs((v - o) @ u) < .02 for o, _, u in lines) else n for v in base]
            self.quad(i, base, ways, hb, ha, t, side, -(side @ J))

    def caps(self, rim):
        """Close what differs in height along the edges of the triangles."""
        w = self.w
        self.gaps = 0
        for i in sorted(self.live):
            inv = np.linalg.pinv(self.J[i])
            for e, rows in enumerate(self.link(i)):
                mine = rim.get(3 * i + e, [])
                a, d = self.edges.a[3 * i + e], self.edges.b[3 * i + e] - self.edges.a[3 * i + e]
                u = self.inward(i, e)
                side = (u @ inv) / max(norm(u @ inv), 1e-9)
                for t0, t1, o, flat in rows:
                    j = o // 3
                    theirs = []
                    if o >= 0 and j in self.live:
                        if j < i:
                            continue
                        b, f = self.edges.a[o], self.edges.b[o] - self.edges.a[o]
                        for r0, r1, h0, h1 in rim.get(o, []):
                            s0, s1 = (b + f * r0 - a) @ d / (d @ d), (b + f * r1 - a) @ d / (d @ d)
                            theirs.append((s0, s1, h0, h1) if s0 < s1 else (s1, s0, h1, h0))
                    if not mine and not theirs:
                        continue
                    inner = o >= 0 and not flat and j not in self.live and float(w.n[j] @ u) > .5
                    cuts = np.unique(np.round([t0, t1] + [r for m in mine + theirs for r in m[:2] if t0 < r < t1], 6))
                    for s0, s1 in zip(cuts, cuts[1:]):
                        if s1 - s0 < 2e-6:
                            continue
                        A, B = value(mine, s0, s1), value(theirs, s0, s1)
                        if abs(A - B).max() < .008:
                            continue
                        if inner and A.min() >= 0:      # it would lie in the neighbour's face
                            continue
                        who = j if abs(B).max() > abs(A).max() else i
                        if o < 0 and self.closed(a + d * (s0 + s1) / 2, w.n[i], A.mean()):
                            continue
                        base = np.array([a + d * s0, a + d * s1])
                        ways = [self.turn(who, v) for v in base]
                        if who == i:
                            t, k, v = self.T[i, 0] + (base - w.P[i, 0]) @ inv, side, u
                        else:
                            vj = self.inward(j, o % 3)
                            ij = np.linalg.pinv(self.J[j])
                            t, k, v = self.T[j, 0] + (base - w.P[j, 0]) @ ij, vj @ ij / max(norm(vj @ ij), 1e-9), vj
                            A, B = B, A
                        self.quad(who, base, ways, B, A, t, k, -v)


    def closed(self, p, n, h):
        """A wall that ends in the middle of a ceiling or floor needs no cap there:
        that face runs on past the edge, and a cap would flicker in it."""
        w, q = self.solid, p + n * h
        lo, hi = np.minimum(p, q) - .05, np.maximum(p, q) + .05
        ids = np.flatnonzero(((w.lo <= hi) & (w.hi >= lo)).all(1))
        ids = ids[(abs(w.n[ids] @ n) < .1) & (abs(((p - w.P[ids, 0]) * w.n[ids]).sum(1)) < .06)]
        for j in ids.tolist():
            edge = [cross(w.n[j], w.P[j, (e + 1) % 3] - w.P[j, e]) for e in range(3)]
            edge = [u / max(norm(u), 1e-9) for u in edge]
            if min(min((x - w.P[j, e]) @ edge[e] for e in range(3)) for x in (p, q)) > -.05:
                return True
        return False


def value(rows, s0, s1):
    m = (s0 + s1) / 2
    for r0, r1, h0, h1 in rows:
        if r0 <= m <= r1:
            f = lambda s: h0 + (h1 - h0) * (s - r0) / (r1 - r0)
            return np.array([f(s0), f(s1)])
    return np.zeros(2)


def clip_flat(p, x0, y0, x1, y1):
    for a, b, c in ((-1, 0, -x0), (1, 0, x1), (0, -1, -y0), (0, 1, y1)):
        p, _ = kits.cut(p, a, b, c)
        if p is None or len(p) < 3:
            return None
    return p


# ---- files ---------------------------------------------------------------

def stamp(sectors, limit, known):
    """Changes only with what this map is made of: its files, its textures' masks, the code."""
    names = {kits.key(g.doc["materials"][p["material"]]["name"]) for g, m, _ in sectors for p in m["primitives"]}
    drawn = {k: v for k, v in known.get("shapes", {}).items() if k in names}
    h = hashlib.sha1(json.dumps([limit, known.get("flat"), drawn], sort_keys=True).encode())
    here = Path(__file__).resolve().parent
    for p in [here / n for n in ("facade_kit.py", "facade_relief.py")]:
        h.update(p.read_bytes())
    for p in sorted({str(p) for _, _, p in sectors}):
        s = Path(p).stat()
        h.update(("%s %d %d" % (p, s.st_size, int(s.st_mtime))).encode())
    return h.hexdigest()


def sector_stamps(sectors, names, limit, known):
    """Per-sector stamp: its input file, the code, its textures' masks."""
    here = Path(__file__).resolve().parent
    code = b"".join((here / n).read_bytes() for n in ("facade_kit.py", "facade_relief.py"))
    out = {}
    for (g, m, p), name in zip(sectors, names):
        keys = {kits.key(g.doc["materials"][q["material"]]["name"]) for q in m["primitives"]}
        drawn = {k: v for k, v in known.get("shapes", {}).items() if k in keys}
        h = hashlib.sha1(json.dumps([limit, known.get("flat"), drawn], sort_keys=True).encode())
        h.update(code)
        s = Path(p).stat()
        h.update(("%s %d %d" % (p, s.st_size, int(s.st_mtime))).encode())
        out[name] = h.hexdigest()
    return out


def carry(out, glb, part, paint, material):
    """A primitive as it is, into another file."""
    at = part["attributes"]
    attr = {k: out.array(glb.array(at[k])) for k in ("POSITION", "NORMAL", "TEXCOORD_0")}
    count = glb.doc["accessors"][at["POSITION"]]["count"]
    if paint:
        attr["COLOR_0"] = out.array(glb.array(at["COLOR_0"]) if "COLOR_0" in at else np.ones((count, 4), "f"))
    index = glb.array(part["indices"]).ravel() if "indices" in part else np.arange(count)
    out.j["meshes"][-1]["primitives"].append(dict(attributes=attr, indices=out.array(index, True), material=material))
    return len(index) // 3


def decal_triangles():
    path = Path(TAG + "Decals") / "Decals.glb"
    if not path.is_file():
        return None
    g, out = Glb(path), []
    for m in g.doc["meshes"]:
        for part in m["primitives"]:
            p = source(g.array(part["attributes"]["POSITION"]))
            f = g.array(part["indices"]).reshape(-1, 3).astype(np.int64) if "indices" in part else np.arange(len(p)).reshape(-1, 3)
            out.append(p[f])
    return np.concatenate(out) if out else None


def main():
    args = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    args.add_argument("--out", default=None, help="output folder, default <Tag>Facades")
    args.add_argument("--force", action="store_true")
    args.add_argument("--sektor", default=None, help="trial: only these sector names, comma separated")
    args.add_argument("--obszar", default=None, help="trial: only near x,y,z,r (Source units)")
    args.add_argument("--cache", action="store_true", help="recompute only sectors whose stamp changed")
    opt = args.parse_args()
    started = time.time()
    known = kits.data()
    limit = {**known["limits"]["default"], **known["limits"].get(TAG, {})}
    base, sectors = files()
    out_dir = Path(opt.out or TAG + "Facades")
    mark = stamp(sectors, limit, known)
    spec_path = out_dir / "spec.json"
    if spec_path.is_file() and not opt.force and not opt.cache and json.loads(spec_path.read_text()).get("stamp") == mark:
        print(TAG + "Facades up to date")
        return
    world = World(sectors)
    wall = abs(world.n[:, 2]) < STEEP
    pictures, made, kit_of, report = Pictures(base), {}, {}, {}
    for k, (s, name, _) in enumerate(world.parts):
        if k in world.dense or not (wall & (world.part == k)).any():
            continue
        key = kits.key(name)
        if key not in made:
            colour, normal = pictures.get(name)
            shapes, how = kits.shapes_of(key, colour, normal, known) if colour is not None and max(colour.size) > 16 else ([], "nothing")
            made[key] = Kit(shapes, colour.size) if shapes else None
            if shapes:
                report[key] = how
        if made[key] is not None:
            kit_of[k] = made[key]
    out_dir.mkdir(exist_ok=True)
    spec = dict(stamp=mark, sectors={}, kits=report)
    only = spot = None
    trial = bool(opt.sektor or opt.obszar)
    stamps = sector_stamps(sectors, world.names, limit, known)
    stamps_path = out_dir / "stamps.json"
    old_stamps = json.loads(stamps_path.read_text()) if stamps_path.is_file() else {}
    old_spec = json.loads(spec_path.read_text()) if spec_path.is_file() else {}
    cache_changed = None
    if opt.sektor:
        want = {x.strip() for x in opt.sektor.split(",") if x.strip()}
        only = {s for s, name in enumerate(world.names) if name in want}
        if not only:
            print("no sector named", sorted(want))
            return
    if opt.obszar:
        spot = tuple(float(v) for v in opt.obszar.split(","))
        if len(spot) != 4:
            print("--obszar wants x,y,z,r")
            return
    if opt.cache and not opt.force and not trial:
        changed = [s for s, name in enumerate(world.names)
                   if old_stamps.get(name) != stamps[name] or not (out_dir / (name + ".glb")).is_file()]
        if not changed:
            print(TAG + "Facades up to date (cache)")
            return
        if len(changed) < len(world.names):
            only, cache_changed = set(changed), changed
    if kit_of:
        solid = World([(base, m, None) for m in base.doc["meshes"]]) if world.dense else None
        made_ = Facades(world, kit_of, way(), limit, decal_triangles(), solid, only, spot)
        done = made_.out
        gone = np.zeros(len(world.P), bool)
        gone[sorted(made_.live)] = True
        touched = sorted({world.parts[k][0] for k in done})
        for s in touched:
            out, seen, total, fresh = new_file(), {}, 0, 0
            new_mesh(out, world.names[s])
            parts = [k for k, row in enumerate(world.parts) if row[0] == s]
            paint = any(world.parts[k][2] for k in parts)
            for k in parts:
                if k in world.dense:
                    total += carry(out, *world.dense[k], paint, slot(out, seen, world.parts[k][1]))
                    continue
                rest = np.flatnonzero((world.part == k) & ~gone)
                rows = [(world.P[rest].reshape(-1, 3), world.N[rest].reshape(-1, 3), world.U[rest].reshape(-1, 2), world.C[rest].reshape(-1, 4))]
                rows += done.get(k, [])
                fresh += sum(len(r[0]) for r in rows[1:]) // 3
                p, n, uv, c = (np.concatenate(x) for x in zip(*rows))
                if not len(p):
                    continue
                table = np.column_stack((np.round(p, 4), np.round(n, 3), np.round(uv, 6), np.round(c, 3)))
                _, first, back = np.unique(table, axis=0, return_index=True, return_inverse=True)
                f = back.reshape(-1, 3)
                total += len(f)
                add_part(out, p[first], n[first], uv[first], c[first] if paint else None, f, slot(out, seen, world.parts[k][1]))
            out.save(str(out_dir / (world.names[s] + ".glb")))
            spec["sectors"][world.names[s]] = dict(triangles=total, facades=fresh, slots=list(seen))
        if cache_changed is not None and old_spec.get("sectors"):
            merged = dict(old_spec["sectors"])
            merged.update(spec["sectors"])
            spec["sectors"] = merged
        if not trial:
            for f in out_dir.glob("*.glb"):
                if f.stem not in spec["sectors"]:
                    f.unlink()
        used = {}
        for g, x, y, k in made_.keep:
            used[g] = used.get(g, 0) + 1
        spec["summary"] = dict(bodies=len(made_.keep), tiles=made_.drawn, tiles_all=made_.tiles, reach_m=round(made_.reach, 1),
                               thin=made_.thin, under_decals=made_.covered, cut_off=made_.cut_off,
                               triangles=sum(v["facades"] for v in spec["sectors"].values()),
                               seconds=round(time.time() - started, 1),
                               memory_mb=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024)
    if trial:
        (out_dir / "spec-trial.json").write_text(json.dumps(spec, indent=1))
        print(TAG + "Facades trial", len(spec["sectors"]), "sectors -> spec-trial.json", flush=True)
        return
    spec_path.write_text(json.dumps(spec, indent=1))
    stamps_path.write_text(json.dumps(stamps, indent=1))
    print(TAG + "Facades", len(spec["sectors"]), "sectors", json.dumps(spec.get("summary", {})), flush=True)


if __name__ == "__main__":
    main()
