"""Crowns for the trees of the game: sprays of leaves and the limbs that carry
them, grown from the original branches. CPU only, used by Tools/trees.py.

Model space is that of the .mdl (Source units, z up). A crown is a table of
instances: mesh, place, axis, up, size, and how deep in the crown it sits.
"""
from __future__ import annotations

import zlib

import numpy as np

SPRAYS = 3   # shapes of a spray per species; mesh 3 is the limb
LIMB = 3
V0, V1 = .16, .84  # part of an atlas cell that holds leaves


def unit(v):
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-9)


# --- meshes (unit length along +x) -------------------------------------------

def cell_uv(cell, u, v):
    return (np.array([cell[0] + np.clip(u, .004, .996), cell[1] + v]) * [.25, .5]).tolist()


def tube(pts, r0, r1, sides, bark=(3, 1), repeat=1.):
    """Closed at the tip, open at the base. Returns (positions, uvs, faces)."""
    pts = np.asarray(pts, float)
    P, T, F = [], [], []
    n = len(pts)
    ref = np.array([.13, .31, 1.])
    for i, p in enumerate(pts):
        d = unit(pts[min(i + 1, n - 1)] - pts[max(i - 1, 0)])
        a = unit(np.cross(ref, d))
        b = np.cross(d, a)
        r = r0 + (r1 - r0) * i / (n - 1)
        for k in range(sides + 1):
            t = 2 * np.pi * k / sides
            P.append(p + r * (np.cos(t) * a + np.sin(t) * b))
            T.append(cell_uv(bark, .1 + .25 * k / sides, .03 + .94 * (i / (n - 1) * repeat % 1.0001)))
    w = sides + 1
    for i in range(n - 1):
        for k in range(sides):
            q = i * w + k
            F += [[q, q + 1, q + w + 1], [q, q + w + 1, q + w]]
    return P, T, F


def card(at, along, up, length, width, cell, droop, flip=False, segments=2):
    """A strip that starts at `at`, runs along `along` and hangs a little."""
    along, up = unit(np.asarray(along, float)), np.asarray(up, float)
    side = unit(np.cross(up, along))
    up = np.cross(along, side)
    P, T, F = [], [], []
    for i in range(segments + 1):
        t = i / segments
        c = np.asarray(at) + along * length * t - up * droop * length * t * t
        # Folded along the middle like a shallow roof: never a flat sheet.
        for s in (-1, 1):
            P.append(c + side * s * width / 2)
            v = V0 + (V1 - V0) * (s * (1 if not flip else -1) * .5 + .5)
            T.append(cell_uv(cell, t, v))
    for i in range(segments):
        q = 2 * i
        F += [[q, q + 1, q + 3], [q, q + 3, q + 2]]
    return P, T, F


def join(parts):
    P, T, F = [], [], []
    for p, t, f in parts:
        n = len(P)
        P += list(p)
        T += list(t)
        F += [[a + n for a in tri] for tri in f]
    return np.array(P, np.float32), np.array(T, np.float32), np.array(F, np.int32)


def spray_mesh(shape, lod, seed=0):
    """A spray of unit length: near, middle and far version."""
    rng = np.random.default_rng([shape, 7, seed])
    TW = [(0, 0), (1, 0), (0, 1), (1, 1)]
    BO = [(2, 0), (2, 1), (3, 0)]
    t = np.linspace(0, 1, 5)
    bend = rng.uniform(-.1, .1)
    axis = np.c_[t * .8, bend * np.sin(t * 2.5), .06 * np.sin(t * 3) - .1 * t * t]
    at = lambda s: np.array([np.interp(s, t, axis[:, i]) for i in range(3)])
    if lod == 0:
        parts = [tube(axis, .011, .004, 3)]
        n = 10
        for i in range(n):
            s = .1 + .88 * (i + rng.uniform(0, .5)) / n
            roll = i * 2.4 + rng.uniform(-.4, .4)
            out = np.array([0, np.cos(roll), np.sin(roll) * .75])
            open_ = rng.uniform(.5, .95) * (1 - .45 * s)
            d = np.array([1, 0, 0]) * np.cos(open_) + out * np.sin(open_)
            up = unit(np.array([0, 0, 1.]) + rng.normal(0, .35, 3))
            L = rng.uniform(.38, .48) * (1 - .15 * s)
            parts.append(card(at(s), d, up, L, L * .68, TW[(i + shape) % 4], rng.uniform(.05, .3), bool(i & 1)))
        return join(parts)
    if lod == 1:
        parts = []
        for i, (roll, tilt) in enumerate(((.2, .05), (1.25, .2), (-1.0, -.2))):
            up = np.array([0, np.sin(roll), np.cos(roll)])
            d = unit(np.array([1, tilt, .05 * (1 - i)]))
            parts.append(card([0, 0, 0], d, up, 1.02, .62, BO[(i + shape) % 3], .12, bool(i & 1)))
        return join(parts)
    parts = []
    for i, roll in enumerate((.45, -1.1)):
        up = np.array([0, np.sin(roll), np.cos(roll)])
        parts.append(card([0, 0, 0], [1, 0, 0], up, 1.06, .74, BO[(i + shape) % 3], .1, bool(i), 1))
    return join(parts)


def limb_mesh(lod):
    """Length 1, radius 1 at the base (scaled apart from the length)."""
    n, sides = ((6, 5), (4, 3), (2, 3))[lod]
    t = np.linspace(0, 1, n)
    P, T, F = tube(np.c_[t, np.zeros(n), np.zeros(n)], 1., .4, sides)
    P = np.array(P)
    # y and z are in radii: a bow of a few radii, back on the line at the tip.
    P[:, 2] += 3.5 * np.sin(np.pi * P[:, 0]) + 1.2 * np.sin(2 * np.pi * P[:, 0])
    P[:, 1] += 1.5 * np.sin(2 * np.pi * P[:, 0])
    return P.astype(np.float32), np.array(T, np.float32), np.array(F, np.int32)


# --- the original tree ---------------------------------------------------------

def components(faces, pos):
    """Label of the connected piece per vertex (vertices at one place are one)."""
    _, same = np.unique(np.round(pos, 2), axis=0, return_inverse=True)
    same = same.reshape(-1)
    n = same.max() + 1
    root = np.arange(n)
    f = same[faces]
    e = np.concatenate([f[:, [0, 1]], f[:, [1, 2]]])
    while True:
        low = np.minimum(root[e[:, 0]], root[e[:, 1]])
        new = root.copy()
        np.minimum.at(new, e[:, 0], low)
        np.minimum.at(new, e[:, 1], low)
        new = new[new]
        if (new == root).all():
            return root[same]
        root = new


def sample(tris, step, rng, most=60000):
    """Points spread evenly over triangles; returns points and triangle index."""
    a, b, c = tris[:, 0], tris[:, 1], tris[:, 2]
    area = np.linalg.norm(np.cross(b - a, c - a), axis=1) / 2
    want = area / step ** 2
    n = np.floor(want + rng.random(len(want))).astype(int)
    if n.sum() > most:
        n = np.floor(want * most / n.sum() + rng.random(len(want))).astype(int)
    i = np.repeat(np.arange(len(tris)), n)
    u, v = rng.random((2, len(i)))
    flip = u + v > 1
    u[flip], v[flip] = 1 - u[flip], 1 - v[flip]
    return a[i] + (b[i] - a[i]) * u[:, None] + (c[i] - a[i]) * v[:, None], i


def skeleton(wood, step, rng):
    """Points on the wood with the way the branch runs and its thickness."""
    e = np.stack([wood[:, 1] - wood[:, 0], wood[:, 2] - wood[:, 1], wood[:, 0] - wood[:, 2]], 1)
    ln = np.linalg.norm(e, axis=2)
    k = ln.argmax(1)
    along = unit(e[np.arange(len(e)), k])
    area = np.linalg.norm(np.cross(e[:, 0], e[:, 1]), axis=1)
    thick = area / np.maximum(ln.max(1), 1e-6)  # height over the longest edge
    p, i = sample(wood, step, rng)
    return p, along[i], thick[i]


def thin(points, d, rng, order=None):
    """Poisson disk: keep points at least d apart."""
    order = rng.permutation(len(points)) if order is None else order
    d = np.broadcast_to(d, len(points))
    cell = float(np.max(d)) if len(points) else 1.
    grid, keep = {}, []
    for i in order:
        p = points[i]
        key = tuple(np.floor(p / cell).astype(int))
        ok = True
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for dz in (-1, 0, 1):
                    for j in grid.get((key[0] + dx, key[1] + dy, key[2] + dz), ()):
                        q = points[j] - p
                        if q @ q < d[i] ** 2:
                            ok = False
                            break
                    if not ok:
                        break
                if not ok:
                    break
            if not ok:
                break
        if ok:
            grid.setdefault(key, []).append(i)
            keep.append(i)
    return np.array(keep, int)


def noise(p, size, rng):
    """Smooth lumps of about `size`, 0..1."""
    v = np.zeros(len(p))
    for _ in range(6):
        k = unit(rng.normal(size=3)) * 2 * np.pi / (size * rng.uniform(.7, 1.4))
        v += np.sin(p @ k + rng.uniform(0, 7))
    return .5 + v / 6.


def envelope(points, grow, top, rng, count):
    """Random points in the round crown that wraps the thin wood of one tree."""
    z0, z1 = np.percentile(points[:, 2], [3, 100])
    z = np.linspace(z0, z1, 12)
    w = (z1 - z0) / 7
    mid, rad = [], []
    for h in z:
        k = np.exp(-((points[:, 2] - h) / w) ** 2)
        m = (points[:, :2] * k[:, None]).sum(0) / k.sum()
        near = np.abs(points[:, 2] - h) < w
        r = np.linalg.norm(points[near, :2] - m, axis=1)
        mid.append(m)
        rad.append(np.percentile(r, 88) if len(r) > 4 else 0.)
    mid, rad = np.array(mid), np.array(rad)
    rad = np.maximum(rad, .55 * rad.max() * np.sqrt(np.clip(1.02 - ((z - z0) / (z1 - z0)) ** 2, 0, 1)))
    rad = np.convolve(np.pad(rad, 1, "edge"), [.25, .5, .25], "valid") * grow
    h = rng.uniform(z0, z1 + top, count)
    t = np.minimum(h, z1)
    r = np.interp(t, z, rad) * np.sqrt(np.clip(1 - np.clip((h - z1) / max(top, 1e-6), 0, 1) ** 2, 0, 1))
    keep = rng.random(count) < (r / max(r.max(), 1e-6)) ** 2
    h, r, t = h[keep], r[keep], t[keep]
    a = rng.uniform(0, 2 * np.pi, len(h))
    q = np.sqrt(rng.random(len(h)))
    c = np.c_[np.interp(t, z, mid[:, 0]), np.interp(t, z, mid[:, 1])]
    return np.c_[c[:, 0] + r * q * np.cos(a), c[:, 1] + r * q * np.sin(a), h], q


def grow(wood, leaves, rule, name, inked=None):
    """The crown of one model. wood, leaves: triangles [n, 3, 3].

    inked(tris, step, rng) samples the cards only where their picture has leaves.
    Returns rows: mesh, tree, place 3, axis 3, up 3, length, radius, depth, parent; and the (foot, head) of every tree.
    """
    rng = np.random.default_rng(zlib.crc32(name.encode()))
    if not len(wood):
        # Painted on cards: a few stems from the foot into the crown carry it.
        p = leaves.mean(1)
        foot = np.array([0., 0., min(0., p[:, 2].min() * .3)])
        if rule.get("above", 0.) > .4:  # the trunk is there, only the crown is missing
            p = p[p[:, 2] > leaves[..., 2].min() + np.ptp(leaves[..., 2]) * rule["above"]]
            foot = np.array([*np.median(p[:, :2], 0), p[:, 2].min()])
        wood = np.array([[foot + [-.5, 0, 0], foot + [.5, 0, 0], foot + (p[i] - foot) * .5]
                         for i in rng.permutation(len(p))[:12]])
        slimmest = 1e9
    else:
        slimmest = rule["slim"]
    flat = wood.reshape(-1, 3)
    everything = np.concatenate([flat, leaves.reshape(-1, 3)])
    height = np.ptp(everything[:, 2])

    def spray_of(h):
        return min(rule["spray"] * h ** .5, .12 * h) * rule.get("scale", 1.)

    bones, _, thick = skeleton(wood, max(spray_of(height) * .12, 1.), rng)
    # Several trees in one model stand apart at their feet.
    lab = components(np.arange(len(flat)).reshape(-1, 3), flat)
    stems = []
    for k in np.unique(lab):
        q = flat[lab == k]
        if rule.get("stem") and np.ptp(q[:, 2]) > rule["stem"] and \
                q[:, 2].min() < everything[:, 2].min() + 90:  # a long branch starts higher
            foot = q[q[:, 2] < q[:, 2].min() + .1 * np.ptp(q[:, 2])].mean(0)
            head = q[q[:, 2] > q[:, 2].max() - .1 * np.ptp(q[:, 2])].mean(0)
            stems.append((foot, head))
    if not stems:
        stems = [(flat[flat[:, 2].argmin()], flat[flat[:, 2].argmax()])]

    def owner(p):
        best, who = np.full(len(p), 9e9), np.zeros(len(p), int)
        for i, (f, h) in enumerate(stems):
            t = np.clip((p[:, 2] - f[2]) / max(h[2] - f[2], 1e-6), 0, 1)
            d = np.linalg.norm(p[:, :2] - f[:2] - (h - f)[:2] * t[:, None], axis=1) + \
                4 * np.maximum(p[:, 2] - h[2] - 20, 0)
            who = np.where(d < best, i, who)
            best = np.minimum(best, d)
        return who

    rows, tree_of = [], owner(bones)
    for tree in range(len(stems)):
        size = spray_of(height if len(stems) == 1 else stems[tree][1][2] - stems[tree][0][2])
        mine = (tree_of == tree) & (thick < slimmest * size)
        B = bones[mine]
        if not len(B):
            continue
        goals, edge = [], []
        if rule.get("envelope"):
            crown = B[B[:, 2] > np.percentile(B[:, 2], rule.get("crown_from", 20))]
            if len(leaves):
                c = leaves.mean(1)
                crown = np.concatenate([crown, c[owner(c) == tree]])
            g, q = envelope(crown, rule.get("grow", 1.1), rule.get("top", .5) * size, rng, 9000)
            hole = noise(g, size * rule.get("lump", 2.6), rng)
            keep = hole + .25 * q > rule.get("holes", .38)
            goals.append(g[keep])
            edge.append(q[keep])
        if rule.get("cards") and len(leaves):
            g, i = (sample(leaves, size * .1, rng) if inked is None else inked(leaves, size * .1, rng))
            own = (owner(g) == tree) & (g[:, 2] > everything[:, 2].min() + height * rule.get("above", 0.))
            g = g[own] + rng.normal(0, size * rule["cards"], (own.sum(), 3))
            goals.append(g)
            edge.append(np.ones(len(g)))
        goals, edge = np.concatenate(goals), np.concatenate(edge)
        keep = thin(goals, size * rule["gap"], rng, np.argsort(-edge + rng.normal(0, .35, len(edge))))
        goals = goals[keep]
        if len(goals) < 3:
            continue
        mid = np.array([*np.median(goals[:, :2], 0), np.percentile(goals[:, 2], 30)])
        # Nearest first, so limbs carry on from limbs.
        S_, SP_ = B.astype(float), np.full(len(B), -1)
        dist = np.array([np.sqrt(((S_ - g) ** 2).sum(1).min()) for g in goals])
        for j in np.argsort(dist):
            g = goals[j]
            v = g - S_
            L = np.linalg.norm(v, axis=1)
            d = v / np.maximum(L, 1e-6)[:, None]
            # A limb leaves its branch forward and upward, seldom back.
            out = unit(S_ - mid + [0, 0, size * .2])
            bad = .55 * np.clip(-(d * out).sum(1), 0, 1) + .35 * np.clip(-d[:, 2], 0, 1)
            k = int((L * (1 + bad)).argmin())
            base, L, d, parent = S_[k], L[k], d[k], SP_[k]
            droop = np.array([0, 0, -rule.get("droop", .15)])
            if L > size * .55:
                # limb to just under the goal
                end = base + d * (L - size * .3)
                length = np.linalg.norm(end - base)
                radius = rule.get("limb", .012) * (length + .6 * size)
                rows.append([LIMB, tree, *base, *d, *square(rng.normal(size=3), d), length, radius, 0, parent])
                parent = len(rows) - 1
                m = max(2, int(length / (size * .12)))
                t = np.linspace(.3, 1, m)[:, None]
                S_ = np.concatenate([S_, base + (end - base) * t])
                SP_ = np.concatenate([SP_, np.full(m, parent)])
                extra = int(length / (size * rule.get("along", .45)))
                for e in range(extra):
                    s = (e + 1 + rng.uniform(-.3, .3)) / (extra + 1)
                    side = unit(np.cross(d, rng.normal(size=3)))
                    dd = unit((d * .75 + side + droop + [0, 0, .1]) * [1, 1, rule.get("level", 1.)])
                    put(rows, rng, rule, tree, base + (end - base) * s, dd, size * rng.uniform(.6, .85), parent, mid)
                base = end
            aim = unit(g - base + 1e-6) * .7 + unit(g - mid) * .6 + droop + rng.normal(0, .18, 3)
            aim = unit(aim * [1, 1, rule.get("level", 1.)])  # tiers of a flat crown stay apart
            put(rows, rng, rule, tree, base, aim, size * rng.uniform(.8, 1.15), parent, mid)
    if not rows:
        return np.zeros((0, 15)), stems
    R = np.array(rows, float)
    # How deep a spray sits: 1 in the middle, 0 at the rim.
    s = R[:, 0] != LIMB
    for tree in np.unique(R[:, 1]):
        m = R[:, 1] == tree
        p = R[m, 2:5] + R[m, 5:8] * R[m, 11:12] * .6
        q = p[s[m]]
        if not len(q):
            continue
        c = q.mean(0)
        half = np.maximum(np.percentile(np.abs(q - c), 95, axis=0), 1e-3)
        R[m, 13] = np.clip(1 - np.linalg.norm((p - c) / half, axis=1) / 1.25, 0, 1)
    return R, stems


def prune(R, bad):
    """Drop rows and all that grows on them; parents are re-numbered."""
    bad = bad.copy()
    par = R[:, 14].astype(int)
    for i in range(len(R)):  # a parent always comes before its children
        if par[i] >= 0 and bad[par[i]]:
            bad[i] = True
    new = np.cumsum(~bad) - 1
    R = R[~bad].copy()
    p = R[:, 14].astype(int)
    R[:, 14] = np.where(p >= 0, new[np.maximum(p, 0)], -1)
    return R


def square(up, d):
    return unit(up - d * (up @ d))


def put(rows, rng, rule, tree, base, d, length, parent, mid):
    up = square(np.array([0, 0, 1.]) + rng.normal(0, .3, 3), d)
    rows.append([int(rng.integers(SPRAYS)), tree, *base, *d, *up, length, 0., 0., parent])


def expand(R, lod, bark_tint=1.):
    """Triangles of a crown for a preview: positions, uvs, depth per triangle."""
    M = [spray_mesh(i, lod) for i in range(SPRAYS)] + [limb_mesh(lod)]
    P, T, K = [], [], []
    for r in R:
        p, t, f = M[int(r[0])]
        x, z = r[5:8], r[8:11]
        y = np.cross(z, x)
        s = np.array([r[11], r[12], r[12]]) if int(r[0]) == LIMB else np.full(3, r[11])
        q = r[2:5] + (p * s) @ np.stack([x, y, z])
        P.append(q[f])
        T.append(t[f])
        K.append(np.full(len(f), r[13]))
    return np.concatenate(P), np.concatenate(T), np.concatenate(K)
