"""NewGround: real relief on roads, earth and bone floors, as Nanite meshes.

  cd Private && RB_MAP=l01_a python3 ../Tools/new_ground.py        (L00: RB_MAP=l00)

Works on the blended ground materials chosen by Tools/new_ground.json, in any
map. Reads <Tag>Materials and the map, writes NewGround/<Tag>/:
  Meshes.glb   one mesh per sector with the whole ground slots of that sector
  Decals.glb   the map's decals laid on the new surface (not L00)
  veg.bin      the plants of <Tag>Veg, moved to the new surface
               both again with --relay, from the current veg.bin and decals
  spec.json    sector -> mesh and slots to hide, materials, measured deviation

The collision stays in Source, so the surface follows its triangles: the engine
turns the diagonal of every second displacement quad, the older meshes do not.
Nothing leaves that surface by more than "limit" (Source units, 1.16 = 2.95 cm),
outer edges do not move at all, steep faces (over 45 degrees) stay as they were.
"""
import collections
import faulthandler
import json
import multiprocessing
import os
import re
import struct
import sys
import time
from pathlib import Path

os.environ.update(OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="1")   # numpy sorts with OpenMP, which a fork would block
import numpy as np  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
faulthandler.register(10, all_threads=True)          # SIGUSR1: where it is
L00 = os.environ.get("RB_MAP", "l00").lower() == "l00"
if L00:
    os.environ.pop("RB_MAP", None)          # the shared modules know only the later maps
import mesh  # noqa: E402
from l00_bones import (ORIGIN, Glb, add_part, blend, boundary, coarse_fade, distance, new_file, new_mesh, norm,  # noqa: E402
                       packed_height, sample, segments_near, slot, source, terrain_height, tjoints, unit, KEY)
from l00_look_mats import blur, height  # noqa: E402
from l00_walls import label  # noqa: E402
from veg import drop  # noqa: E402

if L00:
    TAG = "L00"
else:
    from maps import TAG  # noqa: E402
    import chapter  # noqa: E402
    mesh.b = chapter.select_maps(chapter.ROOT / "mm/gameinfo.txt")[0].read_bytes()
    mesh._pakcache, mesh._loosefiles = (None, {}), None
CFG = json.loads((Path(__file__).resolve().parent / "new_ground.json").read_text())
OUT = Path("NewGround") / TAG
SCAN = Path("SurfaceLook/T_Surface3.png")      # brown_mud_dry, CC0: height in alpha
LIMIT = CFG["limit"]


WORKERS = int(os.environ.get("RB_GROUND_WORKERS", "6"))
SHARED = None


def beside(points, a, b, reach):
    """segments_near() for points of one tile: only the segments that reach it."""
    lo, hi = points.min(0) - reach, points.max(0) + reach
    ok = ((np.maximum(a, b) > lo) & (np.minimum(a, b) < hi)).all(1)
    return segments_near(points, a[ok], b[ok], reach) if ok.any() else np.full(len(points), float(reach))


def tiles(p, size=400.):
    """Rows of points grouped by place, a few ten thousand each."""
    c = np.floor(p[:, :2] / size).astype(np.int64)
    key = (c[:, 0] + 100000) * 1000000 + c[:, 1] + 100000
    order = np.argsort(key, kind="stable")
    cut = np.flatnonzero(np.diff(key[order])) + 1
    return [q for part in np.split(order, cut) for q in np.array_split(part, len(part) // 60000 + 1)]


def job(args):
    return SHARED.lift(*args)


def everywhere(ground, v, g):
    """lift() for all rows, in parallel."""
    global SHARED
    SHARED = ground
    rows = tiles(v)
    near = ground.detail(v, g)
    if len(v) < 60000:
        return ground.lift(v, g, near)
    out = [np.zeros(len(v)) for _ in range(5)]
    with multiprocessing.get_context("fork").Pool(WORKERS) as pool:
        for i, res in zip(rows, pool.imap(job, ((v[i], g[i], near[i]) for i in rows))):
            for o, x in zip(out, res):
                o[i] = x
    return out


def weld(p):
    """One number per place (1/64 unit)."""
    q = np.round(p * 64).astype(np.int64) + (1 << 20)
    return np.unique((q[:, 0] << 42) + (q[:, 1] << 21) + q[:, 2], return_inverse=True)[1].ravel()


def smooth_normals(p, ids, f):
    area = np.cross(p[f[:, 1]] - p[f[:, 0]], p[f[:, 2]] - p[f[:, 0]])
    n = np.column_stack([np.bincount(ids[f].T.ravel(), np.tile(area[:, c], 3), ids.max() + 1) for c in range(3)])
    return unit(n)[ids]


def judge(span):
    want, v, g, a, b = SHARED
    return want(v, g, a[span[0]:span[1]], b[span[0]:span[1]])


def ask(want, v, g, a, b):
    """want() for many edges, in parallel."""
    global SHARED
    if len(a) < 300000:
        return want(v, g, a, b)
    SHARED = want, v, g, a, b
    cut = np.linspace(0, len(a), WORKERS * 3 + 1).astype(int)
    with multiprocessing.get_context("fork").Pool(WORKERS) as pool:
        return np.concatenate(pool.map(judge, list(zip(cut[:-1], cut[1:])), 1))


def split(v, g, f, t, want):
    """Halve every edge want() selects, alike on both sides. An edge is judged
    once, when it appears, so only the newest faces are looked at."""
    V, G, n = [v], [g], len(v)
    ids = weld(v[:, :3])
    I, top = [ids], int(ids.max()) + 1
    done_f, done_t = [], []
    pool_v, pool_g, pool_i = v, g, ids
    for turn in range(16):
        # Long thin slivers would go on for ever for a handful of faces.
        if not len(f) or (turn > 8 and len(f) < 20000):
            break
        if len(f) > 200000:
            print("  split", len(f), flush=True)
        a, b = f.ravel(), np.roll(f, -1, 1).ravel()
        ia, ib = pool_i[a], pool_i[b]
        key = (np.minimum(ia, ib) << 32) + np.maximum(ia, ib)
        edges, inv = np.unique(key, return_inverse=True)
        inv = inv.ravel()
        chosen = np.zeros(len(edges), bool)
        chosen[inv[ask(want, pool_v, pool_g, a, b)]] = True
        mask = chosen[inv].reshape(-1, 3)
        still = ~mask.any(1)
        done_f.append(f[still]); done_t.append(t[still])
        f, t, mask, inv = f[~still], t[~still], mask[~still], inv.reshape(-1, 3)[~still]
        if not len(f):
            break
        a, b = f, np.roll(f, -1, 1)
        lo, hi = np.minimum(a, b)[mask], np.maximum(a, b)[mask]
        pair, first, back = np.unique((lo << 32) + hi, return_index=True, return_inverse=True)
        i, j = pair >> 32, pair & 0xffffffff
        new_id = np.cumsum(chosen) - 1 + top
        mid = np.zeros_like(f)
        mid[mask] = n + back.ravel()
        row = (pool_v[i] + pool_v[j]) * .5
        V.append(row); G.append(pool_g[i]); I.append(new_id[inv[mask][first]])
        n += len(row); top += int(chosen.sum())
        pool_v, pool_g, pool_i = np.vstack([pool_v, row]), np.concatenate([pool_g, G[-1]]), np.concatenate([pool_i, I[-1]])
        count = mask.sum(1)
        out, tags = [], []
        for k in (1, 2, 3):
            idx = np.flatnonzero(count == k)
            if not len(idx):
                continue
            start = mask[idx].argmax(1) if k == 1 else (mask[idx].argmin(1) + 1) % 3
            rot = (start[:, None] + np.arange(3)) % 3
            x, y, z = f[idx[:, None], rot].T
            d, e, q = mid[idx[:, None], rot].T
            if k == 1:
                rows = [(x, d, z), (d, y, z)]
            elif k == 2:
                use = norm(pool_v[x, :3] - pool_v[e, :3]) < norm(pool_v[d, :3] - pool_v[z, :3])
                rows = [(d, y, e), (x, d, np.where(use, e, z)), (np.where(use, x, d), e, z)]
            else:
                rows = [(x, d, q), (d, y, e), (q, e, z), (d, e, q)]
            out += [np.column_stack(w) for w in rows]
            tags += [t[idx]] * len(rows)
        f, t = np.vstack(out), np.concatenate(tags)
    done_f.append(f); done_t.append(t)
    return pool_v, pool_g, np.vstack(done_f), np.concatenate(done_t)


# ---- noise ---------------------------------------------------------------

def rnd(i, j, seed):
    """0..1 from integers, the same everywhere."""
    h = (np.asarray(i, np.int64) * 374761393 + np.asarray(j, np.int64) * 668265263 + seed * 1442695041) & 0xffffffff
    h = ((h ^ (h >> 13)) * 1274126177) & 0xffffffff
    h = ((h ^ (h >> 16)) * 2246822519) & 0xffffffff
    return ((h ^ (h >> 13)) & 0xffffff) / 0xffffff


def noise(xy, size, seed):
    p = xy / size
    c = np.floor(p).astype(np.int64)
    f = p - c
    f = f * f * f * (f * (f * 6 - 15) + 10)
    g = lambda a, b: rnd(c[:, 0] + a, c[:, 1] + b, seed)
    return ((g(0, 0) * (1 - f[:, 0]) + g(1, 0) * f[:, 0]) * (1 - f[:, 1]) +
            (g(0, 1) * (1 - f[:, 0]) + g(1, 1) * f[:, 0]) * f[:, 1]) * 2 - 1


def ramp(x, a, b):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def pebbles(xy, cell, chance, low, high, seed):
    """Half buried stones: (height 0..1 over the earth, tone 0..1, groove beside them 0..1)."""
    best, tone, moat = np.zeros(len(xy)), np.zeros(len(xy)), np.zeros(len(xy))
    home = np.floor(xy / cell).astype(np.int64)
    for a in (-1, 0, 1):
        for b in (-1, 0, 1):
            i, j = home[:, 0] + a, home[:, 1] + b
            here = np.flatnonzero(rnd(i, j, seed) < chance)
            if not len(here):
                continue
            i, j = i[here], j[here]
            r = low + (high - low) * rnd(i, j, seed + 1) ** 2.2
            d = xy[here] - np.column_stack([i + .2 + .6 * rnd(i, j, seed + 2), j + .2 + .6 * rnd(i, j, seed + 3)]) * cell
            turn = 2 * np.pi * rnd(i, j, seed + 4)
            x = (d[:, 0] * np.cos(turn) + d[:, 1] * np.sin(turn)) / r
            y = (d[:, 1] * np.cos(turn) - d[:, 0] * np.sin(turn)) / (r * (.55 + .4 * rnd(i, j, seed + 5)))
            ang = np.arctan2(y, x)
            rim = 1 + .13 * np.sin(3 * ang + turn * 7) + .08 * np.sin(5 * ang + turn * 3)
            t = np.hypot(x, y) / rim
            # A worn facet: one side of the top is lower.
            cap = np.clip((1 - t ** 2.4) * 1.9, 0, 1) * (.78 + .22 * np.clip(x * .8 + .4, -1, 1)) * np.clip(r / 3.2, .35, 1)
            up = cap > best[here]
            best[here[up]], tone[here[up]] = cap[up], rnd(i, j, seed + 6)[up]
            gap = (t - 1) * r                                 # units outside the stone
            moat[here] = np.maximum(moat[here], np.clip(1 - np.abs(gap - .35) / (.7 + .16 * r), 0, 1) * np.clip(r / 3.2, .35, 1))
    return best, tone, moat * (best < .05)


# ---- pictures ------------------------------------------------------------

class Stones:
    """Single stones of a paving picture: outline, rounded profile, own tilt."""

    def __init__(self, normal, tile):
        size = 1024
        h = height(np.asarray(normal.convert("RGB").resize((size, size)), float) / 255)
        h = blur(h, 1.2) - blur(h, 45)
        h /= h.std()
        self.size, self.tile = size, tile
        px = tile / size                                   # Source units per texel
        free = h > -.3
        core = distance(free, 6) >= 4                      # opening: no bridges between neighbours
        ids = label(core)
        count = np.bincount(ids.ravel(), minlength=size * size + 1)
        big = count[ids] * px * px > 6
        ids = np.where(core & big, ids, size * size)
        for _ in range(5):                                 # back to the full outline
            for axis in (0, 1):
                for s in (-1, 1):
                    near = np.roll(ids, s, axis)
                    ids = np.where((ids == size * size) & free, near, ids)
        keep, back = np.unique(ids, return_inverse=True)
        back = back.reshape(ids.shape)
        self.ids = np.where(ids == size * size, -1, back)
        n = len(keep)
        # Large worn slabs have no clear outline: only their joints and cracks go down.
        self.slab = blur(ramp(h, -2.1, -1.), .8).astype("f")
        d = distance(self.ids >= 0, 14) * px
        edge = np.clip(d / CFG["stone"]["round"], 0, 1)
        self.profile = blur(np.sqrt(np.clip(1 - (1 - edge) ** 2, 0, 1)), .8).astype("f")
        fine = blur(h, .6) - blur(h, 9)
        self.grain = np.clip(fine / max(fine.std(), 1e-6), -2, 2).astype("f") * .07
        # Centres on the torus.
        y, x = np.mgrid[:size, :size]
        ok = self.ids >= 0
        which = self.ids[ok]
        total = np.maximum(np.bincount(which, minlength=n), 1)
        centre = []
        for q in (x, y):
            a = q[ok] * 2 * np.pi / size
            centre.append((np.arctan2(np.bincount(which, np.sin(a), n) / total, np.bincount(which, np.cos(a), n) / total) / (2 * np.pi)) % 1)
        self.centre = np.column_stack(centre)
        print("  stones", n - 1, "covering", round(ok.mean(), 2), "mean side", round(float(np.sqrt(ok.sum() / max(n - 1, 1)) * px), 1), "u", flush=True)

    def at(self, uv):
        """profile 0..1, height over the joints 0..1 scale, per stone random numbers."""
        s = CFG["stone"]
        c = np.floor((uv % 1) * self.size).astype(int) % self.size
        who = self.ids[c[:, 1], c[:, 0]]
        # Beside an outline the nearest texel may already be joint: height is ~0 there.
        d = uv - self.centre[who]
        turn = np.round(d).astype(np.int64)
        d = (d - turn) * self.tile
        r = lambda k: rnd(turn[:, 0] * 977 + who, turn[:, 1] * 991, k)
        offset = (r(1) * 2 - 1) * s["offset"] - 1.0 * (r(2) < s["sunk"])
        tilt = (d[:, 0] * (r(3) * 2 - 1) + d[:, 1] * (r(4) * 2 - 1)) * s["tilt"]
        p = sample(self.profile, uv)
        top = s["top"] + offset + np.clip(tilt, -.45, .45) + sample(self.grain, uv)
        return p, s["joint"] + p * (top - s["joint"]), r(5), r(6)


class Scan:
    def __init__(self):
        from PIL import Image
        a = np.asarray(Image.open(SCAN), float)[..., 3] / 255
        a = blur(a, 1.5)
        self.h = ((a - a.mean()) / a.std()).clip(-2.2, 2.2).astype("f")

    def at(self, xy):
        return sample(self.h, np.column_stack([xy[:, 0], -xy[:, 1]]) * 2.54 / 354)      # as in M_Surface


# ---- the surface ---------------------------------------------------------

POS, UV, W, NRM = slice(0, 3), slice(3, 5), 5, slice(6, 9)


def kind_of(name):
    for kind, pattern in CFG["kinds"]:
        if re.search(pattern, name):
            return kind
    return "earth"


def plain(slot_name):
    """M_<name> of the map's own materials, MI_<name> of those shared by maps."""
    return re.sub(r"^MI?_", "", slot_name)


def usable(world):
    """Whether the whole chain knows a ground: a material row, normals for its stones, masks for bones."""
    import map_look_mats_surface as look
    from joint_campaign import read
    shared = read(Path("SharedMeta/materials.json"))["assets"]
    level = next(x for x in look.LEVELS if x.tag == TAG)
    rows = look.prepare(level, shared, read(Path("SharedMeta/look.json")))
    own = {m["name"] for m in world.doc["materials"]}
    known = {}

    def can(name):
        if name not in known:
            kinds = [kind_of(x) for x in Ground.pictures(name)]
            known[name] = any(k in rows for k in (TAG + "_Relief_" + name, TAG + "_" + name, "Shared_" + name)) and \
                (L00 or "bones" not in kinds) and \
                ("M_" + name in own or all(k != "stone" or n in shared["MI_" + name]["textures"] for k, n in zip(kinds, ("N", "N2"))))
        return known[name]
    return can


def displacements():
    """Grid corners of every displacement, in the units of the glb."""
    surf = np.frombuffer(mesh.lump(3), "<f4").reshape(-1, 3)[
        np.frombuffer(mesh.lump(12), "<u2").reshape(-1, 2)[np.abs(np.frombuffer(mesh.lump(13), "<i4")),
                                                            (np.frombuffer(mesh.lump(13), "<i4") < 0).astype(int)]].astype(float)
    info, dv = mesh.lump(26), np.frombuffer(mesh.lump(33), "<f4").reshape(-1, 5)
    for _, _, start, num, _, di, _, _ in mesh.items(7, "HBxihhh2x4xif28x"):
        if di < 0 or num != 4:
            continue
        x, y, z, at, _, power = struct.unpack_from("<3f3i", info, di * 176)
        q = surf[start:start + 4]
        q = np.roll(q, -np.argmin(norm(q - [x, y, z])), axis=0)
        k = 2 ** power + 1
        a, b = (t.ravel()[:, None] for t in np.meshgrid(np.linspace(0, 1, k), np.linspace(0, 1, k)))
        d = dv[at:at + k * k]
        yield k, (1 - a) * ((1 - b) * q[0] + b * q[1]) + a * ((1 - b) * q[3] + b * q[2]) + d[:, :3] * d[:, 3:4] - ORIGIN


def load(world):
    only, rules = CFG["maps"].get(TAG, {}).get("only"), CFG["ground"]
    parts, can, left = [], usable(world), set()
    for mi, m in enumerate(world.doc["meshes"]):
        for pi, p in enumerate(m["primitives"]):
            name = plain(world.doc["materials"][p["material"]]["name"])
            if not any(re.search(r["match"], name) and not re.search(r.get("skip", "$^"), name) for r in rules):
                continue
            if only and not re.search(only, name):
                continue
            if not can(name):
                left.add(name)
                continue
            # Trial: only the sectors around x,y (map units) within r.
            if os.environ.get("RB_GROUND_AROUND"):
                spots = [[float(x) for x in q.split(",")] for q in os.environ["RB_GROUND_AROUND"].split(";")]
                box = source(world.array(p["attributes"]["POSITION"])) + ORIGIN
                if not any((box[:, 0].min() < x + r and box[:, 0].max() > x - r and box[:, 1].min() < y + r and box[:, 1].max() > y - r) for x, y, r in spots):
                    continue
            a = p["attributes"]
            pos = np.round(source(world.array(a["POSITION"])) * 256) / 256
            weight = world.array(a["COLOR_0"])[:, 3] if "COLOR_0" in a else np.zeros(len(pos))
            f = world.array(p["indices"]).reshape(-1, 3).astype(np.int64)
            parts.append(dict(where=(mi, pi), sector=m["name"], name=name, v=np.column_stack([pos, world.array(a["TEXCOORD_0"]), weight]).astype(float), f=f))
    # Every second quad of a displacement is cut the other way in the engine.
    first = collections.defaultdict(list)
    for n, p in enumerate(parts):
        for i, q in enumerate(np.round(p["v"][:, :3] * 4).astype(int)):
            first[tuple(q)].append((n, i))
    turned = total = 0
    for k, grid in displacements():
        for n, i in first.get(tuple(np.round(np.round(grid[0] * 256) / 256 * 4).astype(int)), ()):
            p = parts[n]
            if i + k * k > len(p["v"]) or np.abs(p["v"][i:i + k * k, :3] - grid).max() > .05:
                continue
            inside = ((p["f"] >= i) & (p["f"] < i + k * k)).all(1)
            old = p["f"][inside]
            if len(old) != 2 * (k - 1) ** 2:
                continue
            q = np.arange(k * k).reshape(k, k)[:-1, :-1].ravel()
            odd = (q // k + q % k) % 2 == 1
            new = np.where(odd[:, None], q[:, None] + [0, 1, k, 1, k + 1, k], q[:, None] + [0, 1, k + 1, 0, k + 1, k]).reshape(-1, 3) + i
            way = lambda f: np.cross(p["v"][f[:, 1], :3] - p["v"][f[:, 0], :3], p["v"][f[:, 2], :3] - p["v"][f[:, 0], :3]).sum(0)
            if way(new) @ way(old) < 0:
                new = new[:, [0, 2, 1]]
            p["f"] = np.vstack([p["f"][~inside], new])
            turned += odd.sum(); total += 1
            break
    if left:
        print("left as it was:", *sorted(left), flush=True)
    if not parts:
        print("no such ground in", TAG, flush=True)
        raise SystemExit(0)
    print("parts", len(parts), sorted({p["sector"] for p in parts}), "displacements", total, "quads turned", turned, flush=True)
    names = sorted({p["name"] for p in parts})
    v, g, f, t, n = [], [], [], [], 0
    for i, p in enumerate(parts):
        v.append(p["v"]); g.append(np.full(len(p["v"]), names.index(p["name"])))
        f.append(p["f"] + n); t.append(np.full(len(p["f"]), i)); n += len(p["v"])
    return parts, names, np.vstack(v), np.concatenate(g), np.vstack(f), np.concatenate(t)


class Ground:
    def __init__(self, world):
        self.parts, self.names, v, g, f, t = load(world)
        old = (v, f)
        v, g, f, t = tjoints(v, g, f, t)
        area = norm(np.cross(v[f[:, 1], :3] - v[f[:, 0], :3], v[f[:, 2], :3] - v[f[:, 0], :3]))
        f, t = f[area > 1e-3], t[area > 1e-3]
        n = smooth_normals(v[:, :3], weld(v[:, :3]), f)
        self.v, self.g, self.f, self.t = np.column_stack([v, n]), g, f, t
        self.old = old
        self.edge = boundary(v, f)
        print("welded", len(f), "faces", len(self.edge[0]), "edges", flush=True)
        second = Path(TAG + "Materials") / (TAG + "Blend.glb")
        second = Glb(second) if second.is_file() else None
        self.layers = []
        for i, name in enumerate(self.names):
            pair = []
            texture = self.pictures(name)
            for side in (0, 1):
                kind = kind_of(texture[side])
                print(name, side, texture[side], kind, flush=True)
                stones = None
                if kind == "stone":
                    use = np.flatnonzero(self.g[self.f[:, 0]] == i)
                    q = self.v[self.f[use]]
                    e1, e2 = q[:, 1] - q[:, 0], q[:, 2] - q[:, 0]
                    uv = np.abs(e1[:, 3] * e2[:, 4] - e1[:, 4] * e2[:, 3])
                    stones = Stones(self.normal(world, second, name, side), float(np.median(np.sqrt(norm(np.cross(e1[:, :3], e2[:, :3])) / np.maximum(uv, 1e-9)))))
                pair.append((kind, stones))
            self.layers.append(pair)
        self.scan = Scan()
        self.bones = None
        if any(k == "bones" for p in self.layers for k, _ in p):
            self.bones = terrain_height(second.picture("M_" + KEY, "D"), second.picture("M_" + KEY, "N"))
            self.contact = self.loose()
        nodes = self.way()
        self.nodes = nodes
        self.props = self.standing()
        self.road = None
        self.road = self.pavement()

    @staticmethod
    def normal(world, second, name, side):
        glb, own = (world, "M_" + name) if side == 0 else (second, "M_" + name + "_B")
        if glb and any(m["name"] == own for m in glb.doc["materials"]):
            return glb.picture(own, "N")
        from PIL import Image
        row = json.loads(Path("SharedMeta/materials.json").read_text())["assets"]["MI_" + name]
        return Image.open(Path("SharedTex") / (row["textures"]["N2" if side else "N"] + ".png")).convert("RGB")

    @staticmethod
    def pictures(name):
        """Names of both textures, from the VMT."""
        for path in {mesh.original_name(s.split(b"\0", 1)[0].decode("latin1").lower()) for s in
                     (mesh.lump(43)[i:] for i, in mesh.items(44, "i"))}:
            if path.replace("/", "_") == name:
                p = mesh._vmt_params(mesh._cleanpath(path)) or {}
                return [str(p.get("$basetexture" + s, name)).lower().replace("\\", "/").split("/")[-1] for s in ("", "2")]
        return [name, name]

    @staticmethod
    def way():
        out = []
        for text in re.findall(r"\{[^{}]*\}", mesh.lump(0).decode("latin1")):
            e = dict(re.findall(r'"([^"]+)"\s*"([^"]*)"', text))
            if e.get("classname", "").startswith(("info_node", "info_player", "path_track", "npc_", "item_")) and "origin" in e:
                out.append([float(x) for x in e["origin"].split()])
        return np.unique(np.round((np.array(out) - ORIGIN) / 48), axis=0) * 48

    def detail(self, v, g):
        """1 beside the way, 0 far from it. Paving keeps its relief longest, turf loses it first."""
        d, reach = self.distance(v[:, :3]), CFG["reach"]
        if self.bones:
            return 1 - ramp(d, *reach["bones"])
        out, rest = np.zeros(len(v)), np.ones(len(v))
        for kind in ("stone", "grass", "rubble"):
            s = self.share(v, g, kind)
            out += s * (1 - ramp(d, *reach[kind])); rest -= s
        return out + rest.clip(0, 1) * (1 - ramp(d, *reach["earth"]))

    def distance(self, p):
        """Units to the nearest place somebody walks or stands."""
        q = np.round(p / 32).astype(np.int64) + (1 << 16)
        key, back = np.unique((q[:, 0] << 40) + (q[:, 1] << 20) + q[:, 2], return_inverse=True)
        cells = np.column_stack([key >> 40, key >> 20 & 0xfffff, key & 0xfffff]) - (1 << 16)
        best = np.full(len(cells), 1e9)
        reach = max(b for a, b in CFG["reach"].values()) + 64
        for part in np.array_split(self.nodes[np.lexsort(self.nodes.T)], max(1, len(self.nodes) // 8)):
            at = cells * 32.
            use = np.flatnonzero(((at > part.min(0) - reach) & (at < part.max(0) + reach)).all(1))
            if len(use):
                best[use] = np.minimum(best[use], norm(at[use][:, None] - part[None]).min(1))
        return best[back.ravel()]

    @staticmethod
    def standing():
        """Places where something rests on the ground."""
        file = Path("L00Materials/props.json" if L00 else os.environ.get("RB_MAP", "").upper() + "/props.json")
        return np.array([p for _, p, _ in json.loads(file.read_text())["inst"]], float)

    def loose(self):
        """Single bones (Tools/l00_bones.py): axis segments."""
        rows = json.loads(Path("L00Bones2/loose.json").read_text())
        a, b = [], []
        for name, r in rows.items():
            r = np.array(r)
            r = r[r[:, 12] > .7]
            p, axis = r[:, :3] / 2.54 * [1, -1, 1], r[:, 3:6] * [1, -1, 1]
            reach = {"Bone_Skull": 2.}.get(name, 5.)
            a.append(p - axis * reach); b.append(p + axis * reach)
        return np.vstack(a), np.vstack(b)

    def share(self, v, g, kind):
        """How much of the surface is of this kind."""
        out = np.zeros(len(v))
        for i, pair in enumerate(self.layers):
            m = g == i
            out[m] = (pair[0][0] == kind) * (1 - v[m, W]) + (pair[1][0] == kind) * v[m, W]
        return out

    def pavement(self):
        """Distance from the paved road, on an 8 unit raster; for the ruts."""
        if not any(k == "stone" for p in self.layers for k, _ in p) or self.bones:
            return None
        v, g, f, _ = split(self.v, self.g, self.f, self.t, lambda v, g, a, b: norm(v[a, :3] - v[b, :3]) > 7)
        low = v[:, :2].min(0) - 200
        size = ((v[:, :2].max(0) + 200 - low) / 8).astype(int) + 1
        c = ((v[:, :2] - low) / 8).astype(int)
        paved = np.zeros(size[::-1], bool)
        hard = self.share(v, g, "stone") > .5
        paved[c[hard, 1], c[hard, 0]] = True
        big = distance(~paved, 4) <= 2          # close the holes of the raster
        big = distance(big, 5) >= 3
        return low, size, blur(distance(~big, 14) * 8., 1.3)

    def stones(self, xy, near):
        """Stones in the earth, in patches: (height 0..1, tone, groove)."""
        big, small = CFG["rubble" if self.bones else "pebbles"]
        chance = ramp(noise(xy, 95, 7) + .4 * noise(xy, 31, 8), -.5, .6)
        one = pebbles(xy, big[0], big[3] * (.6 + .4 * chance if self.bones else chance), big[1], big[2], 20)
        two = pebbles(xy, small[0], small[3] * (.4 + .6 * chance if self.bones else chance), small[1], small[2], 40)
        if not self.bones:
            two = [x * ramp(near, .7, .95) for x in two]
        up = two[0] > one[0]
        peb = np.maximum(one[0], two[0])
        return peb, np.where(up, two[1], one[1]), np.maximum(one[2], two[2]) * (peb < .05)

    def lift(self, v, g, near):
        """(height over the collision, weight, paint, stone share, tone)"""
        xy, w = v[:, :2], v[:, W]
        low = noise(xy, 61, 1) * .6 + noise(xy, 23, 2) * .4
        e = CFG["earth"]
        # Earth: clods with soft tops and narrow valleys, the grain of the scan.
        c1, c2, c3 = np.abs(noise(xy, 17, 3)), np.abs(noise(xy, 7.5, 4)), np.abs(noise(xy + 3.3, 4.2, 5))
        clod = (c1 * .9 + c2 * .75 + c3 * .4) - .72
        rough = .5 + .5 * ramp(noise(xy, 140, 6), -.4, .5)
        earth = -.25 + .25 * low + near * (e["clod"] * rough * clod * 1.5 + e["scan"] * self.scan.at(xy) * .5)
        track, rims = np.zeros(len(v)), np.zeros(len(v))
        if self.road:
            lo, size, far = self.road
            d = sample(far, ((xy - lo) / 8 + .5) / size)
            d = d + noise(xy, 70, 9) * 5
            on = near * (.55 + .45 * ramp(noise(xy, 190, 10), -.6, .1))
            for at in e["tracks"]:
                x = np.abs(d - at)
                track = np.maximum(track, on * (1 - ramp(x, 4.5, 10.)))
                rims += on * np.exp(-((x - 13.) / 4.) ** 2)
        peb, tone, moat = self.stones(xy, near)
        peb *= near * (track < .25)
        moat *= near * (1 - track)
        soil = np.clip(earth * (1 - .8 * track) - e["rut"] * track + .7 * rims * (1 - track), -LIMIT, .85)
        soil = np.where(peb > 0, np.maximum(soil * .5 - .25, -.6) + peb * 1.75, soil - .55 * moat)
        # Turf: higher than bare earth, in soft tussocks. Roots must stay covered.
        turf = .35 + .35 * low + near * .35 * (np.abs(noise(xy, 27, 11)) * 2 - .8)
        rubble = -.35 + near * (.9 * c1 + .9 * c2 - .55 + 1.1 * peb)

        h, alpha = np.zeros(len(v)), w.copy()
        paint, stone, cover = np.ones(len(v)), np.zeros(len(v)), np.ones(len(v))
        for i, pair in enumerate(self.layers):
            m = np.flatnonzero(g == i)
            if not len(m):
                continue
            (a, sa), (b, sb) = pair
            if "bones" in (a, b):
                ground, share = self.bones
                s = blend(w[m], sample(share, v[m, UV]))
                bone = np.clip(sample(ground, v[m, UV]), -1, 2.6)
                # The old floor rose to 6.6 cm; the same bones, rounder, within the limit.
                bone = -.6 + np.where(bone > 0, 1.9 * (1 - np.exp(-bone / 1.4)), bone * .5)
                base = soil[m] * .95 - .18
                if sa:
                    p = sample(sa.slab, v[m, UV])
                    dust = ramp(noise(v[m, :2], 47, 14) + .5 * noise(v[m, :2], 15, 15), -.1, .5)      # earth on the slabs
                    worn = -.3 + .25 * low[m] + near[m] * (.85 * (p - 1) + sample(sa.grain, v[m, UV]) * 2)
                    base = worn * (1 - dust) + np.maximum(worn, soil[m] * .8 + .05) * dust
                # The bones lie in broken earth, also where the slabs end.
                soft = soil[m] * .9 - .2
                bed = base + (soft - base) * ramp(w[m], .08, .5)
                h[m] = np.maximum(bed, bone * ramp(s, .1, .6) + bed * (1 - ramp(s, .1, .6)))
                # Among the bones only every third stone stays.
                keep = (peb[m] > .02) & ((tone[m] * 7.3) % 1 > ramp(s, .15, .5) * .66)
                h[m] = np.where(keep, np.maximum(h[m], -.55 + peb[m] * 1.75), h[m] - .5 * moat[m] * (1 - ramp(s, .2, .6)))
                stone[m] = ramp(peb[m], .04, .22) * keep
                paint[m] = 1 - .6 * moat[m] * (1 - .6 * ramp(s, .2, .6))
                continue
            flip = b in ("stone", "grass", "rubble") and a not in ("stone",)
            s = w[m] if flip else 1 - w[m]                  # share of the harder (or green) layer
            soft = soil[m]
            if "stone" in (a, b):
                p, top, r1, r2 = (sb if flip and sb else sa).at(v[m, UV])
                # Whole stones disappear one by one under the earth.
                seen = ramp(s + (r1 - .5) * .42 * near[m], .1, .4)
                hard = near[m] * top + (1 - near[m]) * -.1
                h[m] = np.maximum(hard * seen + (1 - seen) * (soft - .25 * seen), np.where(seen < .98, soft - 2.2 * seen, -9))
                sharp = np.clip(seen * ramp(p, .05, .5) + ramp(seen, .7, 1), 0, 1)
                s = near[m] * sharp + (1 - near[m]) * s
                paint[m] = 1 - near[m] * seen * .55 * (1 - ramp(p, .1, .95))
                tone[m] = np.where(seen > .5, .5 + .5 * (r2 - .5) * 2, tone[m])
                stone[m] = ramp(peb[m], .04, .22) * (1 - ramp(seen, .05, .35))
            else:
                hard = turf[m] if "grass" in (a, b) else rubble[m]
                s = near[m] * ramp(s + .45 * noise(xy[m], 13, 12) * 4 * s * (1 - s) + .2 * noise(xy[m], 5, 13) * 4 * s * (1 - s), .2, .8) + (1 - near[m]) * s
                h[m] = hard * s + soft * (1 - s)
                stone[m] = ramp(peb[m], .04, .22) * (1 - ramp(s, .15, .6)) if "grass" in (a, b) else 0
            alpha[m] = s if flip else 1 - s
            cover[m] = s
        # Valleys are darker: the sky does not reach them.
        bare = 1 - ramp(h, -1.1, .1)
        paint = np.minimum(paint, 1 - near * .38 * bare) * (1 - e["trodden"] * track * (1 - cover))
        if self.bones:
            rim = np.clip(beside(v[:, POS], *self.contact, 6.) / 5., 0, 1)
            paint *= .38 + .62 * rim ** .8
        h = np.clip(h, -LIMIT, LIMIT)
        up = ramp(v[:, 8], .7, .78)
        if len(self.props):
            at = self.props
            d = beside(v[:, POS], at, at, CFG["keep_props"] + 15.)
            floor = -LIMIT + (LIMIT - .15) * (1 - ramp(d, CFG["keep_props"], CFG["keep_props"] + 14.9))
            h = np.maximum(h, floor)
        fade = coarse_fade(beside(v[:, POS], *self.edge, 9.), 8.)
        return h * up * fade, alpha, paint, stone, tone

    def refine(self):
        def want(v, g, a, b):
            d = norm(v[a, :3] - v[b, :3])
            pick = d > CFG["coarse"]
            rest = np.flatnonzero(~pick & (d > CFG["fine"]))
            mid = (v[a[rest]] + v[b[rest]]) * .5
            near = self.detail(mid, g[a[rest]])
            flat = mid[:, 8] > .7
            s = self.share(mid, g[a[rest]], "stone") + self.share(mid, g[a[rest]], "bones")
            size = CFG["earth_fine"] + (CFG["turf_fine"] - CFG["earth_fine"]) * ramp(self.share(mid, g[a[rest]], "grass"), .45, .8)
            # Stones need points at their rounded edges, not on top of them.
            for i, pair in enumerate(self.layers):
                for _, stones in pair:
                    if stones is None:
                        continue
                    m = np.flatnonzero((g[a[rest]] == i) & (s > .25))
                    p = np.stack([sample(stones.profile, q[m][:, UV]) for q in (v[a[rest]], mid, v[b[rest]])])
                    size[m] = np.where(np.ptp(p, axis=0) > .12, CFG["fine"], CFG["earth_fine"] * 1.3)
            if self.bones:
                size[s > .2] = CFG["bone_fine"]
            rim = np.flatnonzero((near > .6) & (d[rest] < CFG["earth_fine"] * 1.3) & (d[rest] > CFG["fine"] * 1.15) & (size > CFG["fine"]))
            if len(rim):
                q = [self.stones(x[rim][:, :2], near[rim])[0] for x in (v[a[rest]], mid, v[b[rest]])]
                size[rim[np.ptp(np.stack(q), axis=0) > .2]] = CFG["fine"]
            size = size / np.maximum(near, .12) ** .9
            pick[rest] = flat & (d[rest] > size * 1.15)
            return pick
        return split(self.v, self.g, self.f, self.t, want)


def put(ground, points, reach=50.):
    """Attributes of the collision surface under points: (rows, attributes, material)."""
    rows, where, which, bary = drop(points, ground.v[ground.f][..., :3], reach=reach)
    corner = ground.v[ground.f[which]]
    a = (corner * bary[..., None]).sum(1)
    a[:, NRM] = unit(a[:, NRM])
    return rows, a, ground.g[ground.f[which, 0]]


def plants(ground):
    raw = Path(TAG + "Veg/veg.bin")
    if not raw.exists():
        return 0
    data = bytearray(raw.read_bytes())
    count, total = struct.unpack_from("<2I", data, 4)
    rows = np.frombuffer(data, "<f4", total * 12, 12 + count * 8).reshape(-1, 12).copy()
    p = rows[:, :3].astype(float) / 2.54 * [1, -1, 1]
    # Only what stood on the old surface of these parts.
    on, where, _, _ = drop(p, ground.old[0][ground.old[1]][..., :3], reach=3.)
    i, a, g = put(ground, p[on])
    h = everywhere(ground, a, g)[0]
    new = a[:, 2] + h * a[:, 8] - .12
    shift = new - where[i, 2]
    rows[on[i], 2] += (shift * 2.54).astype("f")
    data[12 + count * 8:] = rows.tobytes()
    (OUT / "veg.bin").write_bytes(data)
    print("plants", len(i), "of", total, "moved, cm p50/p95/max", np.percentile(np.abs(shift), [50, 95, 100]).round(2) * 2.54, flush=True)
    return len(i)


def decals(ground):
    file = Path(TAG + "Decals/Decals.glb")
    (OUT / "Decals.glb").unlink(missing_ok=True)
    if not file.exists():
        return []
    glb, out, made = Glb(file), new_file(), []
    for m in glb.doc["meshes"]:
        part, = m["primitives"]
        a = part["attributes"]
        v = np.column_stack([source(glb.array(a["POSITION"])), glb.array(a["TEXCOORD_0"])]).astype(float)
        colour = glb.array(a["COLOR_0"]) if "COLOR_0" in a else None
        f = glb.array(part["indices"]).reshape(-1, 3).astype(np.int64)
        if not len(drop(v[:, :3], ground.old[0][ground.old[1]][..., :3], reach=2.)[0]):
            continue
        if colour is not None:
            v = np.column_stack([v, colour])
        v, _, f, _ = split(v, np.zeros(len(v), int), f, np.zeros(len(f), int), lambda v, g, a, b: norm(v[a, :3] - v[b, :3]) > 6.)
        on, where, _, _ = drop(v[:, :3], ground.old[0][ground.old[1]][..., :3], reach=2.)
        if len(on) < .2 * len(v):
            continue
        i, att, g = put(ground, v[on, :3])
        h = everywhere(ground, att, g)[0]
        # Highest point close by: a flat leaf lies on the stones, not through them.
        for dx, dy in ((1.3, 0), (-1.3, 0), (0, 1.3), (0, -1.3)):
            q = att.copy(); q[:, 0] += dx; q[:, 1] += dy
            h = np.maximum(h, everywhere(ground, q, g)[0] - .15)
        v[on[i], 2] = att[:, 2] + h * att[:, 8] + .25
        n = smooth_normals(v[:, :3], weld(v[:, :3]), f)
        new_mesh(out, m["name"])
        add_part(out, v[:, :3], n, v[:, 3:5], v[:, 5:9] if colour is not None else None, f, slot(out, {}, "M_" + m["name"]))
        made.append(m["name"])
    if made:
        out.keep_names = True
        out.save(OUT / "Decals.glb")
    print("decals relaid", len(made), flush=True)
    return made


def main():
    start = time.time()
    OUT.mkdir(parents=True, exist_ok=True)
    world = Glb(Path(TAG + "Materials") / (TAG + "Stone.glb"))
    ground = Ground(world)
    if "--relay" in sys.argv:
        # Only what lies on the ground; the surface itself is the same function of place.
        spec = json.loads((OUT / "spec.json").read_text())
        spec.update(decals=decals(ground), plants=plants(ground))
        (OUT / "spec.json").write_text(json.dumps(spec, indent=1))
        print("relaid", TAG, round(time.time() - start), "s", flush=True)
        return
    v, g, f, t = ground.refine()
    print("triangles", len(f), "vertices", len(v), round(time.time() - start), "s", flush=True)
    v[:, NRM] = unit(v[:, NRM])
    h, alpha, paint, stone, tone = everywhere(ground, v, g)
    print("lifted", round(time.time() - start), "s", flush=True)
    ids = weld(v[:, :3])
    h = (np.bincount(ids, h) / np.bincount(ids))[ids]              # one height per point
    p = v[:, :3] + v[:, NRM] * h[:, None]
    # Shading: the smooth normal of the terrain bent by the relief, no facets.
    n = unit(v[:, NRM] + smooth_normals(p, ids, f) - smooth_normals(v[:, :3], ids, f))
    # Independent check against the collision triangles of the map, vertical.
    rng = np.random.default_rng(1)
    some = rng.choice(len(p), min(len(p), 150000), replace=False)
    on, where, _, _ = drop(p[some], ground.v[ground.f][..., :3], reach=24.)
    off = np.abs(p[some][on, 2] - where[:, 2]) * ground_cos(ground, p[some][on]) * 2.54
    stats = dict(max_cm=round(float(np.abs(h).max() * 2.54), 2), p95_cm=round(float(np.percentile(np.abs(h), 95) * 2.54), 2),
                 check_max_cm=round(float(off.max()), 2), check_p95_cm=round(float(np.percentile(off, 95)), 2), triangles=int(len(f)),
                 check_over=int((off > 3.2).sum()), check_points=int(len(off)))    # over: beside a ledge the ray meets the lower floor
    print("deviation", stats, flush=True)
    if stats["max_cm"] > 3.0 or np.percentile(off, 99.9) > 3.2:
        raise SystemExit("The surface leaves the collision by more than 3 cm")
    out, seen, sectors = new_file(), {}, {}
    for s in sorted({q["sector"] for q in ground.parts}):
        rows = [i for i, q in enumerate(ground.parts) if q["sector"] == s]
        name = "L00Stone" if s == "Sector000" else s
        new_mesh(out, "NG_" + name)
        for i in rows:
            use = f[t == i]
            if len(use):
                add_part(out, p, n, v[:, UV], np.column_stack([paint, stone, tone, alpha]), use, slot(out, seen, "M_" + ground.parts[i]["name"]))
        sectors[name] = dict(mesh="NG_" + name, hide=sorted({ground.parts[i]["name"] for i in rows}), triangles=int(np.isin(t, rows).sum()))
    out.keep_names = True
    out.save(OUT / "Meshes.glb")
    materials = {}
    for name, pair in zip(ground.names, ground.layers):
        tex = ground.pictures(name)
        gain = [next((k for m, k in CFG["earth_gain"] if re.search(m, x + " " + (name if kind != "bones" else ""))), 1.) if kind == "earth" else 1. for x, (kind, _) in zip(tex, pair)]
        if "bones" in (pair[0][0], pair[1][0]):       # floors side by side: one brightness, whatever lies under the bones
            gain = [next((k for m, k in CFG["earth_gain"] if re.search(m, name)), 1.)] * 2
        materials[name] = dict(kinds=[k for k, _ in pair], gain=gain)
    spec = dict(sectors=sectors, materials=materials, decals=[] if L00 else decals(ground), plants=0 if L00 else plants(ground), stats=stats)
    if L00:
        spec["lower"] = 1.4         # cm: loose bones follow the lowered floor
    (OUT / "spec.json").write_text(json.dumps(spec, indent=1))
    print("done", TAG, round((OUT / "Meshes.glb").stat().st_size / 1e6), "MB", round(time.time() - start), "s", flush=True)


def ground_cos(ground, p):
    rows, a, _ = put(ground, p, 24.)
    out = np.ones(len(p))
    out[rows] = a[:, 8]
    return out


if __name__ == "__main__":
    main()
