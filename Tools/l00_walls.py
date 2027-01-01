"""L00Walls: real stone relief for the walls, pillars, arches and vaults of L00.

Run from Private/ after ./ashen l00-materials, l00-extras and l00-entities.
Reads L00Materials/L00Stone.glb and the sandbox copy of the game, never changes
a game file. Writes L00Walls/<sector>.glb and spec.json: whole sectors that take
the place of the L00Refine ones.

Joints, cracks and lost chips recede into the wall; nothing comes out of it.
Each face has its own depth. A corner moves by the depths of all its faces at
once, and the faces beside it slide along, so the surface cannot fold.
"""
import argparse
import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
from l00_bones import (ORIGIN, UNIT, Glb, add_part, distance, edge_keys, metres, new_file, new_mesh, norm, sample,
                       source, turn_matrix, unit, weld)
from l00_bones import segments_near as segments_one
from l00_look_mats import blur, height, step

SRC = Path("L00Materials/L00Stone.glb")
OUT = Path("L00Walls")
KEEP_ALL = ("bones", "metal", "wood", "frieze", "ornament", "relief", "water", "spider", "coffin", "parquet",
            "border", "templearch", "intwall", "pillar", "flashback", "stonesquare", "templeceiling")
# Frozen faces are copied flat, so a corner between two frieze faces stayed
# knife-sharp and its picture cut at the edge. Frieze faces therefore take
# part in the relief like stone; RB_FRIEZE_CORNERS=0 keeps them frozen.
KEEP = KEEP_ALL if os.environ.get("RB_FRIEZE_CORNERS") == "0" else tuple(k for k in KEEP_ALL if k != "frieze")
# Joint depth and rim width in Source units, size of one picture repeat.
JOINTS = dict(stone_base=(5.2, 6.5, 512), stone_plaster2=(4.2, 5.5, 256), stone_dark=(4.2, 5.5, 256),
              sandstone_01=(4.0, 5., 256), pavestone_bright=(1.2, 2.5, 256), pavestone_dark=(1.2, 2.5, 256),
              stoneblocks=(3.5, 4.5, 187), blend_l00_pavemud_b=(1.0, 2.5, 256))
SAME = ("stone_base", "stone_plaster2", "stone_dark")   # one layout of blocks
REACH = 28.     # how far a corner pulls the faces beside it
SLOTS = 9       # columns of a vertex: position, uv, colour


# ---- pictures -------------------------------------------------------------

def label(free):
    """Connected regions on a torus: least index wins, with pointer jumping."""
    H, W = free.shape
    ids = np.where(free, np.arange(H * W).reshape(H, W), H * W)
    parent = np.append(np.arange(H * W), H * W)
    while True:
        low = ids.copy()
        for axis in (0, 1):
            for s in (-1, 1):
                np.minimum(low, np.where(free, np.roll(ids, s, axis), H * W), out=low)
        if (low == ids).all():
            return ids
        np.minimum.at(parent, ids.ravel(), low.ravel())
        parent[H * W] = H * W
        while True:
            hop = parent[parent]
            if (hop == parent).all():
                break
            parent = hop
        ids = np.where(free, parent[low], H * W)


def valley(z, s):
    """Strength of a dark line: greatest second derivative at scale s."""
    b = blur(z, s)
    r = lambda y, x: np.roll(b, (y, x), (0, 1))
    xx = r(0, 1) + r(0, -1) - 2 * b
    yy = r(1, 0) + r(-1, 0) - 2 * b
    xy = (r(1, 1) + r(-1, -1) - r(1, -1) - r(-1, 1)) / 4
    return (xx + yy) / 2 + np.sqrt(((xx - yy) / 2) ** 2 + xy ** 2)


def linked(strong, weak):
    """Weak pixels connected to enough strong ones."""
    ids = label(weak)
    n = np.bincount(ids[strong & weak].ravel(), minlength=ids.size + 1)
    size = np.bincount(ids.ravel(), minlength=ids.size + 1)
    return (n[ids] > 25) & (size[ids] > 220) & weak


def picture(glb, name):
    """dist: units to the nearest joint; fine: small relief; du, dv: way to the block's middle."""
    key = next((k for k in JOINTS if name.endswith("l00_" + k) or name.endswith("l12_" + k)), None)
    nm = glb.picture("M_" + name, "N")
    size = min(1024, nm.width), min(1024, nm.height)
    z = height(np.asarray(nm.resize(size), float) / 255)
    z = blur(z, .8) - blur(z, 26)
    z = np.tanh(z / (2.2 * max(z.std(), 1e-3))) if nm.width > 16 else np.zeros(z.shape)
    if key is None:
        return dict(key=None, fine=z)
    depth, rim, tile = JOINTS[key]
    big = height(np.asarray(nm.resize(size), float) / 255)
    lum = np.log(np.asarray(glb.picture("M_" + name, "D").resize(size).convert("L"), float) + 12)
    lines = [valley(big, 2.), valley(lum, 1.6)]
    q = lines[0] / lines[0].std() + .6 * lines[1] / lines[1].std()
    joint = linked(q > 5.5, q > 2.6)
    texel = tile / size[0]
    d = distance(~joint, min(60, int(16 / texel))) * texel
    out = dict(key=key, fine=z, dist=d, depth=depth, rim=rim, tile=tile)
    if key in SAME[1:]:
        return out                                     # blocks come from stone_base
    ids = label(~(distance(~joint, 3) < 1.6))
    H, W = ids.shape
    used, inv, count = np.unique(ids, return_inverse=True, return_counts=True)
    inv = inv.reshape(ids.shape)
    y, x = np.mgrid[:H, :W]
    middle = []
    for a, n in ((x, W), (y, H)):
        w = np.exp(2j * np.pi * a / n)
        c = np.angle(np.bincount(inv.ravel(), w.real.ravel()) + 1j * np.bincount(inv.ravel(), w.imag.ravel()))
        middle.append(((c[inv] / (2 * np.pi) - a / n + .5) % 1) - .5)
    small = (count[inv] < 2500) | (ids == ids.size)
    out["du"], out["dv"] = [np.where(small, 9., m) for m in middle]
    return out


def nearest(a, uv):
    H, W = a.shape
    x, y = np.floor(uv * [W, H]).astype(np.int64).T
    return a[y % H, x % W]


# ---- noise ----------------------------------------------------------------

def lattice(i, seed):
    h = (i[..., 0].astype(np.uint64) * np.uint64(0x9E3779B185EBCA87)
         ^ i[..., 1].astype(np.uint64) * np.uint64(0xC2B2AE3D27D4EB4F)
         ^ i[..., 2].astype(np.uint64) * np.uint64(0x165667B19E3779F9)) + np.uint64(seed * 7919 + 1)
    for _ in range(2):
        h ^= h >> np.uint64(29)
        h *= np.uint64(0xBF58476D1CE4E5B9)
    return ((h ^ (h >> np.uint64(32))) & np.uint64(0xFFFFFF)).astype(float) / 0xFFFFFF


def noise(p, size, seed):
    """Value noise in the world, 0..1, one number per point."""
    q = p / size
    i = np.floor(q).astype(np.int64)
    f = q - i
    f = f * f * (3 - 2 * f)
    out = np.zeros(len(p))
    for k in range(8):
        o = np.array([k & 1, k >> 1 & 1, k >> 2])
        out += np.prod(np.where(o, f, 1 - f), 1) * lattice(i + o, seed)
    return out


def shards(p, size, seed, soft=9.):
    """Flat broken facets, 0..1: tilted planes that meet over a short, continuous rim."""
    q = p / size
    i = np.floor(q).astype(np.int64)
    total, weight = np.zeros(len(p)), np.zeros(len(p))
    for k in range(27):
        c = i + [k % 3 - 1, k // 3 % 3 - 1, k // 9 - 1]
        at = c + np.stack([lattice(c, seed + s) for s in (1, 2, 3)], -1)
        g = np.stack([lattice(c, seed + s) for s in (4, 5, 6)], -1) - .5
        w = np.exp(-soft * norm(q - at))
        total += w * np.clip(lattice(c, seed + 7) + ((q - at) * g).sum(1) * 1.3, 0, 1)
        weight += w
    return total / weight


# ---- geometry of the map ---------------------------------------------------

def load(world, planes, names):
    """All faces of the chosen sectors, one row per face corner, looking into the room."""
    V, F, T, where = [], [], [], []
    count = flips = 0
    for mi, mesh in enumerate(world.doc["meshes"]):
        if names is not None and mesh["name"] not in names:
            continue
        for pi, part in enumerate(mesh["primitives"]):
            a = part["attributes"]
            raw = world.array(a["POSITION"]) / UNIT
            v = np.ones((len(raw), SLOTS))
            v[:, :3] = np.round(source(world.array(a["POSITION"])) * 256) / 256
            v[:, 3:5] = world.array(a["TEXCOORD_0"])
            if "COLOR_0" in a:
                v[:, 5:9] = world.array(a["COLOR_0"])
            f = world.array(part["indices"]).reshape(-1, 3).astype(np.int64).copy()
            keys = np.rint(np.round(raw.astype(float) * 1024) / 1024 * 1024).astype(int)
            cross = np.cross(raw[f[:, 1]] - raw[f[:, 0]], raw[f[:, 2]] - raw[f[:, 0]])
            for k, face in enumerate(f):
                n = planes.get(tuple(sorted(tuple(keys[i]) for i in face)))
                if n is not None and n @ cross[k] < 0:
                    f[k, 1], f[k, 2] = face[2], face[1]
                    flips += 1
            V.append(v[f.ravel()])
            F.append(np.arange(len(f) * 3).reshape(-1, 3) + count)
            T.append(np.full(len(f), len(where)))
            where.append((mi, pi))
            count += len(f) * 3
    v, f, t = np.vstack(V), np.vstack(F), np.concatenate(T)
    print("faces", len(f), "turned", flips, flush=True)
    return v, f, t, where


def tjoints(v, f, t):
    """Split faces at every vertex lying on their edges. New points repeat old ones."""
    cloud = np.unique(v[:, :3], axis=0)
    cloud = cloud[np.argsort(cloud[:, 0], kind="stable")]
    known = {}

    def between(s, e):
        key = (*s, *e) if tuple(s) < tuple(e) else (*e, *s)
        if key in known:
            return known[key]
        lo, hi = np.minimum(s, e) - .03, np.maximum(s, e) + .03
        i, j = np.searchsorted(cloud[:, 0], (lo[0], hi[0]))
        c = cloud[i:j]
        c = c[((c >= lo) & (c <= hi)).all(1)]
        d = e - s
        u = (c - s) @ d / max(d @ d, 1e-9)
        ok = (norm(c - s - u[:, None] * d) < .03) & (norm(c - s) > .08) & (norm(c - e) > .08) & (u > 0) & (u < 1)
        known[key] = c[ok]
        return known[key]

    rows, faces, tags, splits = [], [], [], 0
    for tag, tri in zip(t, f):
        queue = [([v[i] for i in tri], (True, True, True))]
        while queue:
            p, active = queue.pop()
            for k in range(3):
                a, b, c = p[k], p[(k + 1) % 3], p[(k + 2) % 3]
                cut = between(a[:3], b[:3]) if active[k] else ()
                if not len(cut):
                    continue
                d = b[:3] - a[:3]
                u = (cut - a[:3]) @ d / (d @ d)
                m = np.argmin(abs(u - .5))
                mid = a + u[m] * (b - a)
                mid[:3] = cut[m]
                queue += [([a, mid, c], (True, False, active[(k + 2) % 3])),
                          ([mid, b, c], (True, active[(k + 1) % 3], False))]
                splits += 1
                break
            else:
                faces.append(len(rows) + np.arange(3))
                rows += p
                tags.append(tag)
    v, f, t = np.array(rows), np.array(faces), np.array(tags)
    area = norm(np.cross(v[f[:, 1], :3] - v[f[:, 0], :3], v[f[:, 2], :3] - v[f[:, 0], :3]))
    print("T splits", splits, "slivers", int((area < 1e-3).sum()), flush=True)
    return v, f[area >= 1e-3], t[area >= 1e-3]


def face_normals(p, f):
    return np.cross(p[f[:, 1]] - p[f[:, 0]], p[f[:, 2]] - p[f[:, 0]])


def gather(ids, n, size):
    return np.column_stack([np.bincount(ids, c, minlength=size) for c in n.T])


def round_normals(v, f, limit=.8):
    """Per face corner: mean of the neighbouring faces that bend gently."""
    ids = weld(v[f].reshape(-1, SLOTS)[:, :3])
    n = np.repeat(unit(face_normals(v[:, :3], f)), 3, 0)
    order = np.argsort(ids, kind="stable")
    start = np.flatnonzero(np.r_[True, np.diff(ids[order]) > 0])
    out = n.copy()
    for g in np.split(order, start[1:]):
        if len(g) > 1:
            m = np.unique(n[g].round(4), axis=0)
            if len(m) > 1:
                near = (n[g] @ m.T) > limit
                out[g] = unit(near @ m)
    return out


def creases(v, f, frozen):
    """Edges between two faces at an angle, and edges that must not move."""
    ids = weld(v[:, :3])
    key = edge_keys(ids, f).ravel()
    n = unit(face_normals(v[:, :3], f))
    order = np.argsort(key, kind="stable")
    start = np.flatnonzero(np.r_[True, np.diff(key[order]) > 0])
    size = np.diff(np.r_[start, len(key)])
    lo, hi = v[f.ravel(), :3], v[np.roll(f, -1, 1).ravel(), :3]
    fixed = [order[s] for s, c in zip(start, size) if c == 1 or frozen[order[s:s + c] // 3].any()]
    # Three or more faces on one line: brushes that touch without a common corner.
    fixed += [order[s] for s, c in zip(start, size) if c > 2 and not frozen[order[s:s + c] // 3].any()]
    many = int((size > 2).sum())
    two = start[size == 2]
    i, j = order[two], order[two + 1]
    na, nb = n[i // 3], n[j // 3]
    away = v[np.roll(f, -2, 1).ravel()[i], :3]
    sign = np.where(((away - lo[i]) * nb).sum(1) < 0, 1, -1)
    dot = (na * nb).sum(1)
    pick = (dot < .8) & (dot > -.95) & ~(frozen[i // 3] | frozen[j // 3])
    print("edges: open", int((size == 1).sum()), "many", many, "fixed", len(fixed),
          "convex", int((pick & (sign > 0)).sum()), "concave", int((pick & (sign < 0)).sum()), flush=True)
    fixed = np.array(fixed, int)
    rows = dict(lo=lo[i][pick], hi=hi[i][pick], na=na[pick], nb=nb[pick], sign=sign[pick])
    return rows, (lo[fixed], hi[fixed])


class Near:
    """Points in a hash grid."""
    def __init__(self, p, cell):
        self.p, self.cell = p, cell
        key = self.key(np.floor(p / cell).astype(np.int64))
        self.order = np.argsort(key, kind="stable")
        cells, start = np.unique(key[self.order], return_index=True)
        self.grid = dict(zip(cells.tolist(), zip(start.tolist(), np.r_[start[1:], len(key)].tolist())))

    @staticmethod
    def key(c):
        c = np.asarray(c) + (1 << 18)
        return (c[..., 0] << 40) + (c[..., 1] << 20) + c[..., 2]

    def box(self, lo, hi):
        a, b = np.floor(lo / self.cell).astype(int), np.floor(hi / self.cell).astype(int)
        x, y, z = (np.arange(i, j + 1) for i, j in zip(a, b))
        keys = self.key(np.stack(np.meshgrid(x, y, z, indexing="ij"), -1).reshape(-1, 3)).tolist()
        spans = [self.order[slice(*self.grid[k])] for k in keys if k in self.grid]
        if not spans:
            return np.zeros(0, int)
        i = np.concatenate(spans)
        p = self.p[i]
        return i[((p >= lo) & (p <= hi)).all(1)]


def zones():
    """Doors, bars, nailed planks, buttons and traps: the wall round them stays put."""
    out = []
    for row in json.loads(Path("L00Entities/entities.json").read_text())["slots"]:
        if row["cls"] == "prop_physics":              # lies loose, nailed to nothing
            continue
        lo, hi, p = (np.array(row[k], float) for k in ("mins", "maxs", "pos"))
        if (hi - lo).max() > 500:                     # the glow in the pit
            continue
        c = np.array([[x, y, z] for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])])
        c = c @ turn_matrix(row["angles"])
        out.append((p + c.min(0) - ORIGIN, p + c.max(0) - ORIGIN))
    return out


def split(v, group, f, t, want):
    """Halve every edge that want() selects, as in l00_bones.

    The answer for an edge never changes and both faces of a new edge appear in
    the same round, so each round only looks at the faces made in the last one.
    """
    done, done_tags = [], []
    V, G, size = [v], [group], len(v)
    for _ in range(16):
        used, local = np.unique(f, return_inverse=True)
        local = local.reshape(-1, 3)
        x = v[used] if len(V) == 1 else np.vstack(V)[used]
        g = np.concatenate(G)[used]
        key = edge_keys(weld(x[:, :3]), local)
        uniq, inv = np.unique(key, return_inverse=True)
        inv = inv.ravel()
        a, b = local, np.roll(local, -1, 1)
        chosen = np.zeros(len(uniq), bool)
        np.logical_or.at(chosen, inv, want(x, g, a.ravel(), b.ravel()))
        mask = chosen[inv].reshape(-1, 3)
        count = mask.sum(1)
        done.append(f[count == 0])
        done_tags.append(t[count == 0])
        if not mask.any():
            break
        lo, hi = np.minimum(a, b)[mask], np.maximum(a, b)[mask]
        pair, back = np.unique(lo.astype(np.int64) * len(used) + hi, return_inverse=True)
        i, j = pair // len(used), pair % len(used)
        mid = np.zeros_like(f)
        mid[mask] = size + back.ravel()
        rows = (x[i] + x[j]) * .5
        V = [np.vstack(V), rows]
        G = [np.concatenate(G), g[i]]
        size += len(rows)
        P = lambda n: np.where((n < size - len(rows))[:, None],
                               x[np.minimum(np.searchsorted(used, n), len(used) - 1), :3],
                               rows[np.maximum(n - (size - len(rows)), 0), :3])
        out, tags = [], []
        for k in (1, 2, 3):
            idx = np.flatnonzero(count == k)
            if not len(idx):
                continue
            start = mask[idx].argmax(1) if k == 1 else (mask[idx].argmin(1) + 1) % 3
            rot = (start[:, None] + np.arange(3)) % 3
            c0, c1, c2 = f[idx[:, None], rot].T
            d, e, h = mid[idx[:, None], rot].T
            if k == 1:
                new = [(c0, d, c2), (d, c1, c2)]
            elif k == 2:
                use = norm(P(c0) - P(e)) < norm(P(d) - P(c2))
                new = [(d, c1, e), (c0, d, np.where(use, e, c2)), (np.where(use, c0, d), e, c2)]
            else:
                new = [(c0, d, h), (d, c1, e), (h, e, c2), (d, e, h)]
            out += [np.column_stack(r) for r in new]
            tags += [t[idx]] * len(new)
        f, t = np.vstack(out), np.concatenate(tags)
    return np.vstack(V), np.concatenate(G), np.vstack(done), np.concatenate(done_tags)


def fair(p, f, t, flat, rounds=24):
    """Swap diagonals inside flat faces until triangles are compact (Delaunay).

    Halving edges leaves long slivers, and relief on slivers looks like a comb.
    """
    rng = np.random.default_rng(3)
    f = f.copy()
    ask = np.arange(len(f))
    swaps = 0
    for _ in range(rounds):
        g = f[ask]
        a, b = g.ravel(), np.roll(g, -1, 1).ravel()
        c = np.roll(g, -2, 1).ravel()
        key = np.minimum(a, b).astype(np.int64) * len(p) + np.maximum(a, b)
        order = np.argsort(key, kind="stable")
        k = key[order]
        same = np.flatnonzero(k[1:] == k[:-1])
        alone = np.ones(len(same), bool)
        alone[1:] &= same[1:] != same[:-1] + 1
        alone[:-1] &= same[:-1] != same[1:] - 1
        i, j = order[same[alone]], order[same[alone] + 1]
        fi, fj = ask[i // 3], ask[j // 3]
        ok = (t[fi] == t[fj]) & (a[i] == b[j]) & ((flat[a[i]] * flat[c[j]]).sum(1) > .9999)
        ok &= (flat[a[i]] * flat[c[i]]).sum(1) > .9999
        i, j, fi, fj = i[ok], j[ok], fi[ok], fj[ok]
        A, B, C, D = a[i], b[i], c[i], c[j]
        n = flat[A]
        area = lambda x, y, z: (np.cross(p[y] - p[x], p[z] - p[x]) * n).sum(1)
        dot = lambda x, y, z: ((p[y] - p[x]) * (p[z] - p[x])).sum(1)
        s1, s2 = area(A, B, C), area(B, A, D)
        bad = dot(C, A, B) * s2 + dot(D, A, B) * s1 < -1e-3 * (s1 + s2) ** 2
        s3, s4 = area(A, D, C), area(D, B, C)
        bad &= (s3 > .02 * (s1 + s2)) & (s4 > .02 * (s1 + s2))
        i = np.flatnonzero(bad)
        if not len(i):
            break
        # A face takes part in one swap per round.
        rank = rng.random(len(i))
        best = np.zeros(len(f))
        np.maximum.at(best, fi[i], rank)
        np.maximum.at(best, fj[i], rank)
        i = i[(best[fi[i]] == rank) & (best[fj[i]] == rank)]
        f[fi[i]] = np.column_stack((A[i], D[i], C[i]))
        f[fj[i]] = np.column_stack((D[i], B[i], C[i]))
        swaps += len(i)
        touched = np.zeros(len(p), bool)
        touched[f[np.r_[fi[bad], fj[bad]]]] = True
        ask = np.flatnonzero(touched[f].any(1))
    return f, swaps


def leaves(points, ids, size):
    if len(ids) <= size:
        return [ids]
    p = points[ids]
    axis = np.argmax(p.max(0) - p.min(0))
    middle = np.median(p[:, axis])
    left = p[:, axis] <= middle
    if left.all():
        return [ids]
    return leaves(points, ids[left], size) + leaves(points, ids[~left], size)


POOL = None


def segments_near(points, a, b, reach):
    """Distance of points to the segments, clipped at reach: in parallel, box by box."""
    out = np.full(len(points), float(reach))
    if not len(points) or not len(a):
        return out
    jobs = []
    low, high = np.minimum(a, b) - reach, np.maximum(a, b) + reach
    for i in leaves(points, np.arange(len(points)), 30000):
        p = points[i]
        s = ((low <= p.max(0)) & (high >= p.min(0))).all(1)
        if s.any():
            jobs.append((i, p, a[s], b[s]))
    if len(jobs) < 4 or POOL is None:
        for i, p, x, y in jobs:
            out[i] = segments_one(p, x, y, reach)
        return out
    for i, d in [(j[0], POOL.submit(segments_one, j[1], j[2], j[3], reach)) for j in jobs]:
        out[i] = d.result()
    return out


# ---- depth -----------------------------------------------------------------

def build(v, f, t, look, mats, seams, fixed, fine, route, webs):
    """look: pictures by material number, mats: material number of every tag."""
    clock = time.time()
    said = lambda *a: print("%5.0f s" % (time.time() - clock), *a, flush=True)
    v = v[f].reshape(-1, SLOTS)                       # one row per face corner
    n = round_normals(v, np.arange(len(v)).reshape(-1, 3))
    group = np.repeat(mats[t], 3)
    flat = np.repeat(unit(face_normals(v[:, :3], np.arange(len(v)).reshape(-1, 3))), 3, 0)
    # Phong tessellation needs sums that stay linear while edges are halved.
    s = n * (n * v[:, :3]).sum(1)[:, None]
    m = n[:, [0, 0, 0, 1, 1, 2]] * n[:, [0, 1, 2, 1, 2, 2]]
    v = np.column_stack((v, n, flat, s, m))
    f = np.arange(len(v)).reshape(-1, 3)
    # Equal rows are one vertex, so the mesh stays indexed.
    _, first, inv = np.unique(np.column_stack((np.round(v[:, :15] * 1024), group)).astype(np.int64), axis=0,
                              return_index=True, return_inverse=True)
    v, group, f = v[first], group[first], inv.ravel()[f]
    ends = lambda pick: (seams["lo"][pick], seams["hi"][pick])
    out, inn = seams["sign"] > 0, seams["sign"] < 0

    def want(v, g, a, b):
        size = norm(v[a, :3] - v[b, :3])
        # Far from the player's way everything may be coarser. Only positions
        # count, so both sides of an edge agree.
        size = size / away_scale((v[a, :3] + v[b, :3]) / 2, route)
        pick = size > 24
        rest = np.flatnonzero(~pick & (size > fine))
        mid = (v[a[rest], :5] + v[b[rest], :5]) / 2
        size, g = size[rest], g[a[rest]]
        d = np.full(len(rest), 99.)
        for k, p in look.items():
            if p["key"] and p["depth"] > 2:            # floors stay flat
                i = np.flatnonzero(g == k)
                d[i] = nearest(p["dist"], mid[i, 3:5])
        # Halve towards joints and corners; the reach grows with the edge.
        go = d < 4.5 + size * .45
        i = np.flatnonzero(~go)
        near = segments_near(mid[i, :3], *ends(out), 24.)
        go[i[(near < 9 + size[i] * .5) | ((near < 23) & (size[i] > 1.7 * fine))]] = True
        i = np.flatnonzero(~go & (size > 2 * fine))
        near = segments_near(mid[i, :3], *ends(inn), 16.)
        go[i[near < 4 + size[i] * .5]] = True
        go |= (size > 15) & (d < 99)
        pick[rest[go]] = True
        return pick

    v, group, f, t = split(v, group, f, t, want)
    p, uv, flat = v[:, :3], v[:, 3:5], unit(v[:, 12:15])
    said("split", len(f), "triangles", len(v), "rows")
    f, swaps = fair(p, f, t, flat)
    said("swaps", swaps)
    n = unit(v[:, 9:12])
    s, m = v[:, 15:18], v[:, 18:24]
    pull = lambda i, j, k: (m[:, [i, j, k]] * p).sum(1)
    bow = .75 * (s - np.column_stack((pull(0, 1, 2), pull(1, 3, 4), pull(2, 4, 5))))
    bow *= np.minimum(1, 6 / np.maximum(norm(bow), 1e-6))[:, None]
    ids = weld(p)
    size = ids.max() + 1
    world = p + ORIGIN

    # 1. joints and block faces, from the picture and the world
    depth, dark = np.zeros(len(p)), np.zeros(len(p))
    rough = noise(world, 5.5, 11)
    chip = step(noise(world, 23, 12) * .65 + noise(world, 9, 13) * .35, .50, .72)
    for k, q in look.items():
        i = np.flatnonzero(group == k)
        fine_z = -.55 * sample(q["fine"], uv[i])
        if not q["key"]:
            depth[i] = .5 + fine_z + 1.3 * (noise(world[i], 46, 14) - .3)
            continue
        d = sample(q["dist"], uv[i])
        # Rims are rounded, here and there broken wide open.
        w = q["rim"] * (.65 + .7 * rough[i]) * (1 + 1.5 * chip[i])
        x = np.clip(d / w, 0, 1)
        rim = 1 - np.sqrt(np.clip(1 - (1 - x) ** 2, 0, 1))
        blocks = look[next(j for j, o in look.items() if "du" in o and (o["key"] == q["key"] or q["key"] in SAME))]
        mid = np.column_stack([nearest(blocks[c], uv[i]) for c in ("du", "dv")])
        own = mid[:, 0] < 5
        centre = np.floor((uv[i] + mid) * 64 + .5).astype(np.int64)
        cell = np.column_stack((centre, np.rint(flat[i] @ [3, 5, 7]).astype(np.int64)))
        r = [lattice(cell, 40 + c) for c in range(4)]
        face = 2.6 * r[0] ** 1.5 + 2.2 * ((r[1] - .5) * mid[:, 0] + (r[2] - .5) * mid[:, 1]) * q["tile"] / 60
        face = np.where(own, np.clip(face, 0, 4) + 2.6 * (r[3] > .93), .8) * min(1, q["depth"] / 4)
        face += fine_z + .9 * (noise(world[i], 31, 15) - .4)
        depth[i] = face * (1 - rim) + q["depth"] * (.8 + .4 * rough[i]) * rim
        dark[i] = step(x, .75, 0) * .55 * min(1, q["depth"] / 4)

    # 2. corners: every point beside one, with its distance and place on it
    grid = Near(p, 16.)
    at, line, side, dist, along = [], [], [], [], []
    for c in range(len(seams["lo"])):
        lo, hi = seams["lo"][c], seams["hi"][c]
        i = grid.box(np.minimum(lo, hi) - REACH, np.maximum(lo, hi) + REACH)
        e = hi - lo
        u = np.clip((p[i] - lo) @ e / (e @ e), 0, 1)
        off = p[i] - lo - u[:, None] * e
        r = norm(off)
        for k, (na, nb) in enumerate(((seams["na"][c], seams["nb"][c]), (seams["nb"][c], seams["na"][c]))):
            # On this very face: same plane, and on the inner side of the line.
            ok = (r < REACH) & (abs((p[i] - lo) @ na) < .06) & (flat[i] @ na > .98)
            ok &= (off @ nb) * seams["sign"][c] <= .02
            j = i[ok]
            at.append(j), line.append(np.full(len(j), c)), side.append(np.full(len(j), k))
            dist.append(r[ok]), along.append(u[ok])
    at, line, side, dist, along = map(np.concatenate, (at, line, side, dist, along))
    said("corners", len(at), "pairs")
    # Of a chain of short lines (an arch) only the nearest acts on a face.
    d1 = unit(seams["hi"] - seams["lo"])
    bend = np.abs(d1) @ [1.0, 2.0, 4.0]
    turn = np.rint(np.arctan2(np.abs(d1[:, 2]), norm(d1[:, :2])) / (np.pi / 2)).astype(int) * 2 \
        + (np.abs(d1[:, 0]) > np.abs(d1[:, 1])) * (np.abs(d1[:, 2]) < .7)
    facing = np.where(side[:, None] == 0, seams["nb"][line], seams["na"][line])
    octant = np.rint(facing * .9).astype(np.int64) @ [1, 3, 9] + 13
    code = (at * 64 + octant) * 2 + (seams["sign"][line] > 0)
    order = np.lexsort((dist, code))
    first = order[np.r_[True, np.diff(code[order]) > 0]]
    at, line, side, dist, along = (a[first] for a in (at, line, side, dist, along))
    foot = seams["lo"][line] + along[:, None] * (seams["hi"] - seams["lo"])[line]
    sign = seams["sign"][line]

    # Depth at the foot point: that of the two faces there, joints run round the corner.
    zero = dist < .02
    own = np.zeros((len(seams["lo"]), 2), object)
    joint_at = np.zeros(len(at))
    other_at = np.zeros(len(at))
    o = np.lexsort((along[zero], line[zero] * 2 + side[zero]))
    zi = np.flatnonzero(zero)[o]
    zc = line[zi] * 2 + side[zi]
    lo_, hi_ = np.searchsorted(zc, np.arange(2 * len(own))), np.searchsorted(zc, np.arange(2 * len(own)), "right")
    code2 = line * 2 + side
    order = np.argsort(code2, kind="stable")
    cuts = np.searchsorted(code2[order], np.arange(2 * len(own) + 1))
    for c in range(2 * len(own)):
        i = order[cuts[c]:cuts[c + 1]]
        for target, src in ((joint_at, c), (other_at, c ^ 1)):
            z = zi[lo_[src]:hi_[src]]
            if len(z) and len(i):
                target[i] = np.interp(along[i], along[z], depth[at[z]])
    w3 = foot + ORIGIN
    floor_z = np.minimum(seams["lo"], seams["hi"])[line, 2]
    upright = np.abs(d1[line, 2]) > .7
    low = np.where(upright, step(w3[:, 2] - ORIGIN[2] - floor_z, 120, 10), .35)
    value = shards(w3, 19., 61)
    big = shards(w3, 47., 71, 14.)
    lost = step(.55 * value + .45 * big + .11 * low, .40, .76)
    radius = 3 + 4 * noise(w3, 12, 16) + 25 * lost
    radius = np.where(sign > 0, np.clip(radius, 2.5, 31), 0)
    edge = np.maximum(joint_at, other_at)
    keep = np.where(sign > 0, edge, joint_at)
    phi = np.clip(1 - dist / np.maximum(radius, .1), 0, 1) * np.pi / 4
    arc = radius * (1 - np.cos(phi)) * (sign > 0)
    # Broken stone is not a smooth arc: facets inside the lost part.
    facet = shards(world[at], 9., 81)
    arc *= 1 + .8 * (facet - .5) * step(phi, 0, .35)
    arc = np.minimum(arc, 11)
    into = np.zeros(len(p))
    np.maximum.at(into, at, (keep - depth[at]) * step(dist, 11, 0) * (sign > 0) + arc)
    crease = 2.6 * step(dist, 3.6 * (.6 + .8 * rough[at]), 0) * (sign < 0)
    np.maximum.at(into, at, crease)
    depth += into

    # 3. limits: floors, overlays, doors, thin walls, edges that stay
    floor = flat[:, 2] > .68
    close = np.zeros(len(p))
    np.maximum.at(close, at, step(dist, 10, 2) * (sign > 0))
    depth = np.where(floor, np.clip(depth - .5, -.35, .45 + 2.2 * close), np.clip(depth, -.4, 13.5))
    # Units to the nearest thing that stays; no slope beside it is steeper than 40 degrees.
    hold = segments_near(p, *fixed, 18.)
    for lo, hi in zones():
        i = grid.box(lo - 20, hi + 20)
        gap = norm(np.maximum(0, np.maximum(lo - p[i], p[i] - hi)))
        hold[i] = np.minimum(hold[i], np.maximum(0, gap - 2))
    # Webs hang on the wall: it may not leave them in the air.
    for point in webs:
        i = grid.box(point - 14, point + 14)
        hold[i] = np.minimum(hold[i], 1.5 + norm(p[i] - point))
    depth = np.sign(depth) * np.minimum(abs(depth), .85 * hold)
    leash = .8 * hold
    hold = np.clip(hold / 6.5, 0, 1)
    room = thickness(p, flat, 30.)
    depth = np.minimum(depth, np.maximum(.3, room * .5 - 1.2))
    said("depth", *np.percentile(depth, [1, 25, 50, 75, 95, 99, 100]).round(2))

    # 4. movement: all planes at a point at once, then the slide beside corners
    aim = (bow * flat).sum(1) * step(hold, 0, 1) - depth
    # Copies on one plane agree on one depth.
    plane = np.unique(np.column_stack((ids, np.rint(flat * 6))).astype(np.int64), axis=0, return_inverse=True)[1].ravel()
    aim = (np.bincount(plane, aim) / np.bincount(plane))[plane]
    one = np.unique(plane, return_index=True)[1]
    A = np.zeros((size, 6))
    for c, (i, j) in enumerate(((0, 0), (0, 1), (0, 2), (1, 1), (1, 2), (2, 2))):
        A[:, c] = np.bincount(ids[one], flat[one, i] * flat[one, j], minlength=size)
    b = gather(ids[one], flat[one] * aim[one, None], size)
    A = A[:, [0, 1, 2, 1, 3, 4, 2, 4, 5]].reshape(-1, 3, 3) + .03 * np.eye(3)
    move = np.linalg.solve(A, b[..., None])[..., 0]
    top = np.zeros(size)
    np.maximum.at(top, ids, abs(aim))
    move *= np.minimum(1, 1.9 * top / np.maximum(norm(move), 1e-6))[:, None]
    # Depth of the neighbour face at the foot of each pair.
    other = np.zeros(len(at))
    for c in range(2 * len(own)):
        i = order[cuts[c]:cuts[c + 1]]
        z = zi[lo_[c ^ 1]:hi_[c ^ 1]]
        if len(z) and len(i):
            other[i] = np.interp(along[i], along[z], aim[at[z]])
    na = np.where(side[:, None] == 0, seams["na"][line], seams["nb"][line])
    nb = np.where(side[:, None] == 0, seams["nb"][line], seams["na"][line])
    dot = (na * nb).sum(1)[:, None]
    way = (nb - dot * na) / np.maximum(1 - dot * dot, .3)
    fall = step(dist, REACH, 0)
    slide = gather(at, way * (other * fall)[:, None], len(p))
    on_line = np.zeros(size, bool)
    on_line[ids[at[zero]]] = True
    free = ~on_line[ids]
    slide *= (free * step(hold, 0, 1))[:, None]
    slide = (gather(ids, slide, size) / np.bincount(ids)[:, None])[ids]
    delta = move[ids] + slide
    delta *= np.minimum(1, leash / np.maximum(norm(delta), 1e-6))[:, None]
    q = p + delta
    # Fold guard: where a face turns over, points take the mean way of their
    # neighbours. What moves together cannot fold, and the chip stays a chip.
    old = face_normals(p, f)
    least = .10 * (old * old).sum(1)
    fi = ids[f]
    still = np.zeros(size, bool)
    still[ids[segments_near(p, *fixed, 1.) < .02]] = True
    D = gather(ids, delta, size) / np.bincount(ids)[:, None]
    P = gather(ids, p, size) / np.bincount(ids)[:, None]
    ask = np.arange(len(f))
    for turn in range(150):
        t3 = fi[ask]
        bad = ask[(np.cross((P + D)[t3[:, 1]] - (P + D)[t3[:, 0]], (P + D)[t3[:, 2]] - (P + D)[t3[:, 0]])
                   * old[ask]).sum(1) < least[ask]]
        if not len(bad):
            break
        mark = np.zeros(size, bool)
        mark[fi[bad]] = True
        if turn % 3 == 0 or turn > 115:
            mark[fi[mark[fi].any(1)]] = True
        ask = np.flatnonzero(mark[fi].any(1))
        t3 = fi[ask]
        if turn < 40 or turn < 100 and turn % 2:
            total = gather(t3.ravel(), np.repeat(D[t3].sum(1), 3, 0), size)
            count = np.bincount(t3.ravel(), minlength=size) * 3
            go = mark & ~still
            D[go] = .25 * D[go] + .75 * total[go] / count[go, None]
        else:
            D[mark] *= .8 if turn < 110 else 0.
        ask = np.flatnonzero(mark[fi].any(1))
    delta = D[ids]
    q = p + delta
    said("folds", len(bad), "after", turn, "| moved", *np.percentile(norm(delta), [50, 90, 99, 100]).round(2))

    # 5. normals, colour and pictures
    f0 = f
    area = face_normals(q, f)
    normal = unit(gather(ids[f].ravel(), np.repeat(area, 3, 0), size))[ids]
    # Dirt collects in inner corners and at the foot of walls; edges are worn pale.
    inner = np.zeros(len(p))
    np.maximum.at(inner, at[sign < 0], np.exp(-dist[sign < 0] / 13.))
    grime = inner * (.45 + .55 * noise(world, 17, 18))
    wear = np.zeros(len(p))
    np.maximum.at(wear, at, step(phi, 0, .5) * (sign > 0))
    tone = .80 * (1 - .78 * grime) * (1 - dark) * (1 + .20 * wear * (.4 + .6 * rough))
    tone = (np.bincount(ids, tone) / np.bincount(ids))[ids]
    uv = slide_uv(p, q, uv, delta, flat, f)
    q, normal, uv, tone, f, extra = steep_uv(q, normal, uv, tone, f, flat, uv_scale(p, v[:, 3:5], f))
    v = v[extra]
    said("steep rows", len(q) - len(p))
    return dict(old=p, base=f0, count=len(p), p=q, n=normal, uv=uv, colour=v[:, 5:9], tone=np.clip(tone, .05, 1), f=f, t=t, flat=flat)


def uv_scale(p, uv, f):
    """Source units per picture repeat, for every face."""
    area = norm(face_normals(p, f))
    a, b = uv[f[:, 1]] - uv[f[:, 0]], uv[f[:, 2]] - uv[f[:, 0]]
    return np.sqrt(area / np.maximum(abs(a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0]), 1e-9))


def slide_uv(p, q, uv, delta, flat, f):
    """The picture stays where it was in the world when a point slides on its plane."""
    e1, e2 = p[f[:, 1]] - p[f[:, 0]], p[f[:, 2]] - p[f[:, 0]]
    d1, d2 = uv[f[:, 1]] - uv[f[:, 0]], uv[f[:, 2]] - uv[f[:, 0]]
    n = np.cross(e1, e2)
    nn = np.maximum((n * n).sum(1), 1e-9)[:, None]
    # Gradient of u and v on the face.
    g1, g2 = np.cross(e2, n) / nn, np.cross(n, e1) / nn
    grad = d1[:, :, None] * g1[:, None] + d2[:, :, None] * g2[:, None]
    weight = np.sqrt(nn[:, 0])
    total = np.zeros((len(p), 2, 3))
    for c in range(3):
        for i in range(2):
            total[:, i] += gather(f[:, c], grad[:, i] * weight[:, None], len(p))
    total /= np.maximum(np.bincount(f.ravel(), np.repeat(weight, 3), minlength=len(p)), 1e-9)[:, None, None]
    flatwise = delta - (delta * flat).sum(1)[:, None] * flat
    return uv + (total * flatwise[:, None]).sum(2)


def steep_uv(q, n, uv, tone, f, flat, scale):
    """Broken sides stand across the picture: they take it along another axis."""
    now = unit(gather(f.ravel(), np.repeat(face_normals(q, f), 3, 0), len(q)))
    side = (now[f].mean(1) * flat[f[:, 0]]).sum(1) < .52
    m = face_normals(q, f[side])
    axis = np.argmax(abs(m), 1)
    corner = f[side]
    a = np.array([1, 0, 0])[axis]
    b = np.array([2, 2, 1])[axis]
    k = np.round(scale[side] / 8) * 8
    key = corner.astype(np.int64) * 3 + axis[:, None]
    used, first, inv = np.unique(key.ravel(), return_index=True, return_inverse=True)
    row = used // 3
    new = np.column_stack((q[row, np.repeat(a, 3)[first]], q[row, np.repeat(b, 3)[first]]))
    new = (new + ORIGIN[0]) / np.maximum(np.repeat(k, 3)[first], 32)[:, None]
    f = f.copy()
    f[side] = len(q) + inv.reshape(-1, 3)
    extra = np.r_[np.arange(len(q)), row]
    return q[extra], n[extra], np.vstack((uv, new)), tone[extra], f, extra


def web_ends(v, f):
    """Points of the web models within 3 units of a wall."""
    details = Glb(Path("L00Materials/Details.glb"))
    props = json.loads(Path("L00Materials/props.json").read_text())
    out = []
    shapes = {}
    webs = {name for path, name in props["paths"].items() if "webmodel" in path}
    for mesh in details.doc["meshes"]:
        if mesh["name"] in webs:
            shapes[mesh["name"]] = np.vstack([source(details.array(part["attributes"]["POSITION"]))
                                              for part in mesh["primitives"]])
    for name, at, turn in props["inst"]:
        if name in shapes:
            out.append(shapes[name] @ turn_matrix(turn) + at - ORIGIN)
    if not out:
        return np.zeros((0, 3))
    out = np.unique(np.round(np.vstack(out) / 4) * 4, axis=0)
    tri = v[f, :3]
    n = unit(face_normals(v[:, :3], f))
    lo, hi = tri.min(1) - 3, tri.max(1) + 3
    near = np.zeros(len(out), bool)
    for i, p in enumerate(out):
        c = np.flatnonzero(((p >= lo) & (p <= hi)).all(1))
        near[i] = (abs(((p - tri[c, 0]) * n[c]).sum(1)) < 3).any()
    print("web points", len(out), "on walls", int(near.sum()), flush=True)
    return out[near]


def clip(poly, bary, count, inside):
    """Sutherland-Hodgman for many polygons at once; inside is linear, one number per corner."""
    n, size = poly.shape[:2]
    out, new = np.zeros((n, size + 1, 3)), np.zeros(n, int)
    row = np.arange(n)
    for i in range(size):
        live = i < count
        j = np.where(i + 1 < count, i + 1, 0)
        a, b = inside[:, i], inside[row, j]
        keep = live & (a >= 0)
        out[row[keep], new[keep]] = bary[keep, i]
        new += keep
        cut = live & ((a >= 0) != (b >= 0))
        t = (a / np.where(a == b, 1, a - b))[:, None]
        out[row[cut], new[cut]] = (bary[:, i] + t * (bary[row, j] - bary[:, i]))[cut]
        new += cut
    return out, new


def decals(made, still, path):
    """Blood and dirt follow the new surface: wall triangles cut by those of the overlay."""
    glb = Glb(Path("L00Extras/Extras.glb"))
    # still: faces that do not move, so an overlay across both kinds is whole.
    n = made["count"]
    p = still.reshape(-1, 3)
    f = np.vstack((made["base"], np.arange(len(p)).reshape(-1, 3) + n))
    face = np.repeat(unit(np.cross(still[:, 1] - still[:, 0], still[:, 2] - still[:, 0])), 3, 0)
    old, new = np.vstack((made["old"], p)), np.vstack((made["p"][:n], p))
    normal, flat_ = np.vstack((made["n"][:n], face)), np.vstack((made["flat"], face))
    ours = len(made["base"])
    tri = old[f]
    centre = tri.mean(1)
    # Large faces that stay are looked up one by one, the rest in a grid.
    big = np.flatnonzero(norm(tri - centre[:, None]).max(1) > 30)
    low, high = tri[big].min(1), tri[big].max(1)
    reach = 30.
    grid = Near(centre, 16.)
    flat = flat_[f[:, 0]]
    out = new_file()
    total = kept = 0
    names = []
    for mesh in glb.doc["meshes"]:
        if not mesh["name"].startswith("Decal_"):
            continue
        parts, moved = [], 0
        for part in mesh["primitives"]:
            a = part["attributes"]
            P = source(glb.array(a["POSITION"])).astype(float)
            N = source(glb.array(a["NORMAL"])) * UNIT
            U = glb.array(a["TEXCOORD_0"]).astype(float)
            C = glb.array(a["COLOR_0"]).astype(float) if "COLOR_0" in a else np.ones((len(P), 4))
            stay, rows = [], []
            for t in glb.array(part["indices"]).reshape(-1, 3).astype(int):
                x = P[t]
                m = unit(np.cross(x[1] - x[0], x[2] - x[0]))
                if m @ N[t].sum(0) < 0:
                    m, t = -m, t[[0, 2, 1]]
                    x = P[t]
                lo, hi = x.min(0), x.max(0)
                i = grid.box(lo - reach, hi + reach)
                i = np.union1d(i, big[((low <= hi + 1) & (high >= lo - 1)).all(1)]).astype(int)
                i = i[(abs((centre[i] - x[0]) @ m) < 1.2) & (abs(flat[i] @ m) > .97)]
                full, own = 0, []
                if len(i):
                    # Barycentric coordinates of the wall corners in the overlay.
                    d00, d01, d11 = (x[1]-x[0]) @ (x[1]-x[0]), (x[1]-x[0]) @ (x[2]-x[0]), (x[2]-x[0]) @ (x[2]-x[0])
                    w = tri[i] - x[0]
                    p1, p2 = w @ (x[1] - x[0]), w @ (x[2] - x[0])
                    det = d00 * d11 - d01 * d01
                    if det < 1e-6:
                        continue
                    b1, b2 = (d11 * p1 - d01 * p2) / det, (d00 * p2 - d01 * p1) / det
                    side = np.stack([1 - b1 - b2, b1, b2], -1)
                    ok = (side.max(1) > 1e-6).all(1)
                    i, side = i[ok], side[ok]
                    bary = np.tile(np.eye(3), (len(i), 1, 1))
                    count = np.full(len(i), 3)
                    for k in range(3):
                        value = np.einsum("nij,nj->ni", bary, side[:, :, k])
                        bary, count = clip(bary, bary, count, value)
                    world = np.einsum("nij,njk->nik", bary, tri[i])
                    for k in range(1, bary.shape[1] - 1):
                        ok = count > k + 1
                        area = norm(np.cross(world[ok, k] - world[ok, 0], world[ok, k + 1] - world[ok, 0]))
                        full += area.sum()
                        sel = np.flatnonzero(ok)[area > 1e-4]
                        b = bary[sel][:, [0, k, k + 1]]
                        q = np.einsum("nij,njk->nik", b, new[f[i[sel]]])
                        nn = unit(np.einsum("nij,njk->nik", b, normal[f[i[sel]]]))
                        s = np.einsum("nij,njk->nik", b, side[sel])
                        own.append((q + .4 * nn, nn, s @ U[t], s @ C[t]))
                if full > 0 and (i < ours).any() and full > .6 * norm(np.cross(x[1] - x[0], x[2] - x[0])):
                    rows += own
                    moved += 1
                    continue
                stay.append(t)
            parts.append((part, P, N, U, C, stay, rows))
        if not moved:
            continue
        new_mesh(out, mesh["name"])
        names.append(mesh["name"])
        for part, P, N, U, C, stay, rows in parts:
            p = [np.concatenate([r[k].reshape(-1, r[k].shape[-1]) for r in rows]) for k in range(4)] if rows else None
            whole = np.array(stay, int).reshape(-1)
            q, n, u, c = P[whole], N[whole], U[whole], C[whole]
            if p:
                q, n, u, c = (np.vstack(z) for z in ((q, p[0]), (n, p[1]), (u, p[2]), (c, p[3])))
            if not len(q):
                continue
            title = glb.doc["materials"][part["material"]]["name"]
            _, first, inv = np.unique(np.round(np.column_stack((q * 64, u * 4096))).astype(np.int64), axis=0,
                                      return_index=True, return_inverse=True)
            out.j["materials"].append(dict(name=title, doubleSided=True))
            add_part(out, q[first], n[first], u[first], c[first], inv.reshape(-1, 3), len(out.j["materials"]) - 1)
            total += len(q) // 3
        kept += moved
    out.save(path)
    print("overlays", names, kept, "triangles follow the wall, now", total, flush=True)
    return names


def stones(rng, count=14):
    """Broken bits of wall: a ball cut by random planes, 80 faces each."""
    g = (1 + 5 ** .5) / 2
    ball = unit(np.array([[-1, g, 0], [1, g, 0], [-1, -g, 0], [1, -g, 0], [0, -1, g], [0, 1, g], [0, -1, -g],
                          [0, 1, -g], [g, 0, -1], [g, 0, 1], [-g, 0, -1], [-g, 0, 1]], float))
    face = np.array([[0, 11, 5], [0, 5, 1], [0, 1, 7], [0, 7, 10], [0, 10, 11], [1, 5, 9], [5, 11, 4], [11, 10, 2],
                     [10, 7, 6], [7, 1, 8], [3, 9, 4], [3, 4, 2], [3, 2, 6], [3, 6, 8], [3, 8, 9], [4, 9, 5],
                     [2, 4, 11], [6, 2, 10], [8, 6, 7], [9, 8, 1]])
    tri = ball[face]
    a, b, c = tri.transpose(1, 0, 2)
    d, e, h = unit(a + b), unit(b + c), unit(c + a)
    tri = np.concatenate([np.stack(q, 1) for q in ((a, d, h), (d, b, e), (h, e, c), (d, e, h))])
    out = []
    for _ in range(count):
        n = unit(rng.normal(size=(9, 3)))
        far = rng.uniform(.45, .95, 9)
        way_ = (far / np.maximum(tri @ n.T, 1e-3)).min(-1)
        out.append(tri * np.minimum(way_, 1)[..., None] * rng.uniform([.8, .55, .4], [1.2, .9, .7]))
    return out


def rubble(v, f, t, frozen, route, seed=7):
    """Small stones on the floor along the walls: faces, normals, picture, tone, tag of the wall."""
    rng = np.random.default_rng(seed)
    n = unit(face_normals(v[:, :3], f))
    ground = np.flatnonzero(n[:, 2] > .7)
    tri = v[f[ground], :3]
    low, high = tri[..., :2].min(1), tri[..., :2].max(1)
    wall = np.flatnonzero((abs(n[:, 2]) < .3) & ~frozen)
    shapes = stones(rng)
    boxes = zones()
    made, tags = [], []
    for k in wall:
        p = v[f[k], :3]
        for a, b, c in ((0, 1, 2), (1, 2, 0), (2, 0, 1)):
            e = p[b] - p[a]
            length = norm(e)
            if length < 6 or abs(e[2]) > .35 * length or p[c, 2] < max(p[a, 2], p[b, 2]):
                continue
            count = rng.poisson(length / 8)
            u = rng.random((count, 1))
            out = np.minimum(rng.exponential(4., (count, 1)) + .6, 16)
            q = p[a] + u * e + n[k] * out * [1, 1, 0]
            keep = noise(q + ORIGIN, 58, 91) > .47
            q, out = q[keep], out[keep, 0]
            if not len(q) or away_scale(q[:1], route)[0] > 2:
                continue
            for x, away in zip(q, out):
                i = np.flatnonzero(((low <= x[:2]) & (high >= x[:2])).all(1))
                best = None
                for j in i:
                    (x0, y0, z0), (x1, y1, z1), (x2, y2, z2) = tri[j]
                    det = (y1 - y2) * (x0 - x2) + (x2 - x1) * (y0 - y2)
                    if abs(det) < 1e-9:
                        continue
                    r0 = ((y1 - y2) * (x[0] - x2) + (x2 - x1) * (x[1] - y2)) / det
                    r1 = ((y2 - y0) * (x[0] - x2) + (x0 - x2) * (x[1] - y2)) / det
                    if min(r0, r1, 1 - r0 - r1) < 0:
                        continue
                    z = r0 * z0 + r1 * z1 + (1 - r0 - r1) * z2
                    if abs(z - x[2]) < 14 and (best is None or z > best):
                        best = z
                if best is None or any(((x > lo - 6) & (x < hi + 6)).all() for lo, hi in boxes):
                    continue
                size = min(3.4, .5 + rng.exponential(.75)) * (1 if away < 7 else .6)
                yaw = rng.uniform(0, 2 * np.pi)
                c0, s0 = np.cos(yaw), np.sin(yaw)
                s = shapes[rng.integers(len(shapes))] * size @ np.array([[c0, s0, 0], [-s0, c0, 0], [0, 0, 1]])
                made.append(s + [x[0], x[1], best + size * rng.uniform(.0, .22)])
                tags.append(t[k])
    if not made:
        return None
    q = np.concatenate(made)
    m = unit(np.cross(q[:, 1] - q[:, 0], q[:, 2] - q[:, 0]))
    axis = np.argmax(abs(m), 1)
    a, b = np.array([1, 0, 0])[axis], np.array([2, 2, 1])[axis]
    row = np.arange(len(q))[:, None]
    uv = np.stack([q[row, np.arange(3), a[:, None]], q[row, np.arange(3), b[:, None]]], -1) / 300.
    tone = np.repeat(rng.uniform(.5, .8, len(made)), len(shapes[0]))
    print("rubble", len(made), "stones", flush=True)
    return dict(q=q, n=np.repeat(m[:, None], 3, 1), uv=uv, tone=tone, t=np.repeat(tags, len(shapes[0])))


def way(names):
    """Where the player walks: path nodes, starts, things to pick up, enemies."""
    import re
    from mesh import lump
    out = []
    for text in re.findall(r"\{[^{}]*\}", lump(0).decode("latin1")):
        e = dict(re.findall(r'"([^"]+)"\s*"([^"]*)"', text))
        if e.get("classname", "").startswith(("info_node", "info_player", "item_", "weapon_", "npc_", "prop_physics")):
            out.append([float(x) for x in e["origin"].split()])
    return np.array(out) - ORIGIN


def away_scale(p, route):
    """1 near the way, up to 5 far from it."""
    cell = 64.
    key = np.floor(p / cell).astype(np.int64)
    used, inv = np.unique(key, axis=0, return_inverse=True)
    c = (used + .5) * cell
    d = np.full(len(c), 1e9)
    for q in route:
        d = np.minimum(d, ((c - q) ** 2).sum(1))
    return np.clip((np.sqrt(d) - 80) / 220, 1, 6)[inv.ravel()]


def thickness(p, n, reach):
    """Way through the wall to a face looking the other way, in steps of 5 units."""
    cell = 9.
    axis = np.argmax(np.abs(n), 1)
    look = axis * 2 + (n[np.arange(len(n)), axis] > 0)
    key = Near.key(np.floor(p / cell).astype(np.int64)) * 6 + look
    have = np.unique(key)
    out = np.full(len(p), 99.)
    for d in np.arange(reach, 0, -4.5):
        k = Near.key(np.floor((p - n * d) / cell).astype(np.int64)) * 6 + (look ^ 1)
        i = np.minimum(np.searchsorted(have, k), len(have) - 1)
        out[have[i] == k] = d
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("sectors", nargs="*", help="Sector000 Sector003 ...; none: all of L00Refine")
    parser.add_argument("--fine", type=float, default=3.8, help="shortest split edge, Source units")
    parser.add_argument("--near", help="JSON list of views: full detail only there")
    args = parser.parse_args()
    global POOL
    POOL = ProcessPoolExecutor(8)
    from l00_refine import bsp_normals
    OUT.mkdir(exist_ok=True)
    world = Glb(SRC)
    names = args.sectors or [n.replace("L00Stone", "Sector000")
                             for n in json.loads(Path("L00Refine/selection.json").read_text())]
    v, f, t, where = load(world, bsp_normals(), names)
    v, f, t = tjoints(v, f, t)
    material = [world.doc["meshes"][a]["primitives"][b]["material"] for a, b in where]
    title = [m["name"][2:] for m in world.doc["materials"]]
    mats = np.array(material)
    keep = np.array([any(k in title[m] for k in KEEP) for m in material])
    frozen = keep[t]
    seams, fixed = creases(v, f, frozen)
    look = {m: picture(world, title[m]) for m in sorted(set(mats[~keep]) | {title.index("generic_l00_l00_stone_base")})}
    for m, q in look.items():
        print(title[m], q["key"], "blocks" if "du" in q else "", flush=True)
    route = np.array(json.loads(Path(args.near).read_text()))[:, :3] - ORIGIN if args.near else way(names)
    made = build(v, f[~frozen], t[~frozen], look, mats, seams, fixed, args.fine, route, web_ends(v, f))
    bits = rubble(v, f, t, frozen, route)
    total = 0
    for mi in sorted({a for a, _ in where}):
        mesh = world.doc["meshes"][mi]
        name = "L00Stone" if mesh["name"] == "Sector000" else mesh["name"]
        out = new_file()
        new_mesh(out, name)
        mine = np.isin(bits["t"], [k for k, (a, _) in enumerate(where) if a == mi]) if bits else None
        for k, (a, b) in enumerate(where):
            if a != mi:
                continue
            out.j["materials"].append(dict(name="M_" + title[mats[k]], doubleSided=True))
            slot = len(out.j["materials"]) - 1
            blend = "blend" in title[mats[k]]
            if keep[k]:
                part = mesh["primitives"][b]
                attr = {c: out.array(world.array(i)) for c, i in part["attributes"].items()
                        if c in ("POSITION", "NORMAL", "TEXCOORD_0", "COLOR_0")}
                out.j["meshes"][-1]["primitives"].append(dict(
                    attributes=attr, indices=out.array(world.array(part["indices"]).ravel(), True), material=slot))
                total += world.array(part["indices"]).size // 3
                continue
            use = made["f"][made["t"] == k]
            colour = made["colour"] if blend else np.column_stack([made["tone"]] * 3 + [np.ones(len(made["tone"]))])
            pack = [made["p"], made["n"], made["uv"], colour]
            if bits and mine is not None and title[mats[k]].endswith("l00_stone_base"):
                size = mine.sum() * 3
                tone = np.repeat(bits["tone"][mine], 3)
                more = [bits["q"][mine].reshape(-1, 3), bits["n"][mine].reshape(-1, 3), bits["uv"][mine].reshape(-1, 2),
                        np.column_stack([tone] * 3 + [np.ones(size)])]
                use = np.vstack((use, np.arange(size).reshape(-1, 3) + len(pack[0])))
                pack = [np.vstack(x) for x in zip(pack, more)]
                mine = None
            add_part(out, *pack, use, slot)
            total += len(use)
        out.save(OUT / (name + ".glb"))
    lay = decals(made, v[f[frozen], :3], OUT / "Decals.glb")
    chosen = ["L00Stone" if n == "Sector000" else n for n in names]
    (OUT / "spec.json").write_text(json.dumps(dict(sectors=chosen, decals=lay)))
    print("l00-walls exported", len(chosen), "sectors", total, "triangles", flush=True)


if __name__ == "__main__":
    main()
