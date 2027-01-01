#!/usr/bin/env python3
"""New solid shapes for the rocks of the game, carved inside the old ones (N1).

  python3 Tools/new_rocks.py                 every model of the rule in Tools/new_rocks.json
  python3 Tools/new_rocks.py --only boulder_l12,big01   names containing any of these
  python3 Tools/new_rocks.py --list          what the rule matches, with counts
  options: --force (also finished ones), --jobs N

CPU only; reads Private/Shared*, Private/<map>/props.json and <Tag>Details.glb.
Writes Private/NewRocks/<asset>.glb (read by new_rocks_import.py), table.json (old
mesh -> new mesh, read by AshenNewRocks.h) and report.json. The collision stays
that of Source, so a model is refused when its new surface is farther from the
old one than LIMIT (WALK where a player can stand on it).
"""
from __future__ import annotations

import argparse
import collections
import concurrent.futures
import hashlib
import json
import os
import re
import struct
import sys
import time
import zlib
from pathlib import Path

for _key in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS"):     # one process per model instead
    os.environ.setdefault(_key, "2")
import numpy as np  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
PRIVATE = ROOT / "Private"
OUT = PRIVATE / "NewRocks"
RULES = Path(__file__).with_name("new_rocks.json")
LIMIT, WALK = 5., 3.        # cm from the old surface
GOAL = .94                  # of the limit, for the triangles between checked points
ROUND = .3                  # cm the old faces may be rounded before the carving
VERSION = 1


# --- input --------------------------------------------------------------

def read(path):
    return json.loads(Path(path).read_text())


def maps():
    """(map folder, tag) in the order of Bridge/maps.h."""
    text = (ROOT / "Bridge/maps.h").read_text()
    return [(n, t) for n, t in re.findall(r'^\s*ASHEN_MAP\("([^"]+)",\s*"([^"]+)"', text, re.M)]


def find_models(rules):
    """Game path -> count, maps and the meshes it is drawn with."""
    take, leave = re.compile(rules["take"]), re.compile(rules["leave"])
    shared = read(PRIVATE / "SharedMeta/manifest.json").get("models", {})
    known = read(PRIVATE / "SharedMeta/models.json")["assets"]
    found = {}
    for name, tag in maps():
        file = PRIVATE / name / "props.json"
        if not file.is_file():
            file = PRIVATE / (tag + "Materials/props.json")
        if not file.is_file():
            continue
        doc = read(file)
        count = collections.Counter(i[0] for i in doc["inst"])
        for path, node in doc["paths"].items():
            if not take.search(path) or leave.search(path) or not count[node]:
                continue
            row = found.setdefault(path, dict(count=0, maps={}, old=[], source=None))
            row["count"] += count[node]
            row["maps"][name] = count[node]
            glb = next((g for g in (PRIVATE / (tag + "Materials") / (tag + "Details.glb"),
                                    PRIVATE / name / "assets/Details.glb") if g.is_file()), None)
            row["old"] += ["/Game/Lab/%sDetails/%sDetails/StaticMeshes/%s" % (tag, tag, node),
                           "/Game/%sMaterials/%sDetails/%sDetails/StaticMeshes/%s" % (tag, tag, tag, node)]
            if name == maps()[0][0]:
                row["old"] += ["/Game/Lab/Details/Details/StaticMeshes/" + node,
                               "/Game/L00Materials/Details/Details/StaticMeshes/" + node]
            if glb and not row["source"]:
                row["source"] = (str(glb), node)
    for path, row in found.items():
        asset = shared.get(path)
        asset = asset if isinstance(asset, str) else "SM_" + re.sub(r"[^a-z0-9]+", "_", path[7:-4])
        row["asset"] = asset
        if asset in known:
            row["source"] = (str(PRIVATE / known[asset]["glb"]), asset)
            row["old"] += ["/Game/SharedProps/" + asset, "/Game/SharedProps/" + asset + "_smooth"]
    return {p: r for p, r in found.items() if r["source"]}


class Glb:
    def __init__(self, path):
        raw = Path(path).read_bytes()
        size = struct.unpack_from("<I", raw, 12)[0]
        self.doc = json.loads(raw[20:20 + size])
        self.bin = raw[28 + size:]

    def array(self, i):
        a = self.doc["accessors"][i]
        v = self.doc["bufferViews"][a["bufferView"]]
        kind = {5126: "<f4", 5125: "<u4", 5123: "<u2"}[a["componentType"]]
        wide = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}[a["type"]]
        start = v.get("byteOffset", 0) + a.get("byteOffset", 0)
        out = np.frombuffer(self.bin, kind, a["count"] * wide, start)
        return out.reshape(-1, wide) if wide > 1 else out

    def mesh(self, name):
        """(points in cm, uv, faces, slot of a face, slot names)"""
        m = next(m for m in self.doc["meshes"] if m["name"] == name)
        points, uvs, faces, slots, names, base = [], [], [], [], [], 0
        for i, p in enumerate(m["primitives"]):
            points.append(self.array(p["attributes"]["POSITION"]).astype(float) * 100)
            uvs.append(self.array(p["attributes"]["TEXCOORD_0"]).astype(float))
            f = self.array(p["indices"]).reshape(-1, 3).astype(int) + base
            faces.append(f)
            slots.append(np.full(len(f), i))
            names.append(self.doc["materials"][p["material"]]["name"])
            base += len(points[-1])
        return np.concatenate(points), np.concatenate(uvs), np.concatenate(faces), np.concatenate(slots), names


# --- small mesh tools ---------------------------------------------------

def unit(v):
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-9)


def smooth(t):
    t = np.clip(t, 0, 1)
    return t * t * (3 - 2 * t)


def add_up(ids, values, count):
    if values.ndim == 1:
        return np.bincount(ids, values, count)
    return np.stack([np.bincount(ids, values[:, k], count) for k in range(values.shape[1])], 1)


def weld(points):
    _, ids = np.unique(np.round(points, 2), axis=0, return_inverse=True)
    return ids.ravel()


def normals_of(points, tri):
    a, b, c = points[tri].transpose(1, 0, 2)
    n = np.cross(b - a, c - a)
    return unit(add_up(tri.T.ravel(), np.tile(n, (3, 1)), len(points)))


class Rings:
    """Averages over the neighbours of a vertex."""
    def __init__(self, tri, count):
        e = np.concatenate([tri[:, [0, 1]], tri[:, [1, 2]], tri[:, [2, 0]]])
        e = np.unique(np.sort(e, axis=1), axis=0)
        self.a, self.b = np.concatenate([e, e[:, ::-1]]).T
        order = np.argsort(self.a, kind="stable")
        self.a, self.b = self.a[order], self.b[order]
        self.near, self.start = self.b, np.flatnonzero(np.r_[True, self.a[1:] != self.a[:-1]])
        self.count = count
        self.many = np.maximum(np.bincount(self.a, minlength=count), 1)

    def mean(self, v, times=1, keep=.3):
        for _ in range(times):
            s = add_up(self.a, v[self.b], self.count)
            v = keep * v + (1 - keep) * (s / (self.many if v.ndim == 1 else self.many[:, None]))
        return v


def divide(points, uv, wid, faces, slots, length, rounds=9):
    """Split the edges longer than length(middle) until none is left. The choice
    looks at the welded ends only, so both sides of a UV seam stay together."""
    for _ in range(rounds):
        e = np.concatenate([faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]]])
        middle = (points[e[:, 0]] + points[e[:, 1]]) / 2
        long = np.linalg.norm(points[e[:, 0]] - points[e[:, 1]], axis=1)
        cut = long > length.least
        cut[cut] = long[cut] > length(middle[cut])
        if not cut.any():
            break
        key = np.sort(e, axis=1)
        pairs, first, back = np.unique(key[cut], axis=0, return_index=True, return_inverse=True)
        number = np.full(len(e), -1)
        number[cut] = len(points) + back.ravel()
        # The same welded edge gives the same new welded point.
        ends = np.sort(wid[pairs], axis=1)
        _, same = np.unique(ends, axis=0, return_inverse=True)
        wid = np.concatenate([wid, wid.max() + 1 + same.ravel()])
        points = np.concatenate([points, points[pairs].mean(1)])
        uv = np.concatenate([uv, uv[pairs].mean(1)])
        m = number.reshape(3, -1).T        # middle of edges 01, 12, 20
        out, who = [], []
        for turn in range(3):
            i, j, k = turn, (turn + 1) % 3, (turn + 2) % 3
            a, b, c, mab, mbc, mca = faces[:, i], faces[:, j], faces[:, k], m[:, i], m[:, j], m[:, k]
            one = (mab >= 0) & (mbc < 0) & (mca < 0)
            for t in ((a, mab, c), (mab, b, c)):
                out.append(np.stack(t, 1)[one]); who.append(np.flatnonzero(one))
            two = (mab >= 0) & (mbc >= 0) & (mca < 0)
            for t in ((mab, b, mbc), (a, mab, mbc), (a, mbc, c)):
                out.append(np.stack(t, 1)[two]); who.append(np.flatnonzero(two))
        none, all3 = (m < 0).all(1), (m >= 0).all(1)
        out.append(faces[none]); who.append(np.flatnonzero(none))
        a, b, c, x, y, z = *faces.T, *m.T
        for t in ((a, x, z), (x, b, y), (z, y, c), (x, y, z)):
            out.append(np.stack(t, 1)[all3]); who.append(np.flatnonzero(all3))
        faces, slots = np.concatenate(out), slots[np.concatenate(who)]
    return points, uv, wid, faces, slots


def pieces(corners, most=40.):
    """Long triangles halved, so that few of them are candidates: (pieces, whose)."""
    who = np.arange(len(corners))
    while True:
        side = np.linalg.norm(corners - np.roll(corners, -1, axis=1), axis=2)
        long = np.flatnonzero(side.max(1) > most)
        if not len(long) or len(corners) > 6000:
            return corners, who
        k = side[long].argmax(1)
        a, b, c = (corners[long, (k + i) % 3] for i in range(3))
        m = (a + b) / 2
        corners = np.concatenate([np.delete(corners, long, 0), np.stack([a, m, c], 1), np.stack([m, b, c], 1)])
        who = np.concatenate([np.delete(who, long), who[long], who[long]])


def closest(points, corners, chunk=400000):
    """Nearest point of a triangle soup for each point: (distance, where, triangle)."""
    corners, whose = pieces(corners)
    a, b, c = corners.transpose(1, 0, 2)
    ab, ac, bc = b - a, c - a, c - b
    n = np.cross(ab, ac)
    nn = np.maximum((n * n).sum(1), 1e-9)
    mid = corners.mean(1)
    radius = np.linalg.norm(corners - mid[:, None], axis=2).max(1)
    shift = mid.mean(0)
    mf, rf = (mid - shift).astype("f4"), radius.astype("f4")
    mm = (mf * mf).sum(1)[None]
    best, where, who = np.full(len(points), np.inf), np.zeros_like(points), np.zeros(len(points), int)
    step = max(1, chunk // len(corners))
    for s in range(0, len(points), step):
        p = points[s:s + step]
        f = (p - shift).astype("f4")
        far = np.sqrt(np.maximum((f * f).sum(1)[:, None] + mm - 2 * f @ mf.T, 0))
        near = (far + rf).min(1)
        i, t = np.nonzero(far - rf <= near[:, None] + .02)      # .02: single precision
        q = p[i]
        ap = q - a[t]
        # Inside the face, or else the best of its three edges.
        h = (ap * n[t]).sum(1) / nn[t]
        foot = q - h[:, None] * n[t]
        v = (np.cross(ab[t], foot - a[t]) * n[t]).sum(1) / nn[t]
        w = (np.cross(foot - a[t], ac[t]) * n[t]).sum(1) / nn[t]
        inside = (v >= 0) & (w >= 0) & (v + w <= 1)
        result = foot.copy()
        d = np.where(inside, ((q - foot) ** 2).sum(1), np.inf)
        for o, e in ((a, ab), (a, ac), (b, bc)):
            u = np.clip(((q - o[t]) * e[t]).sum(1) / np.maximum((e[t] ** 2).sum(1), 1e-9), 0, 1)
            r = o[t] + u[:, None] * e[t]
            dr = ((q - r) ** 2).sum(1)
            less = ~inside & (dr < d)
            d[less], result[less] = dr[less], r[less]
        order = np.lexsort((d, i))
        _, head = np.unique(i[order], return_index=True)
        pick = order[head]
        best[s + i[pick]], where[s + i[pick]], who[s + i[pick]] = np.sqrt(d[pick]), result[pick], t[pick]
    return best, where, whose[who]


def thickness(points, normals, corners, limit=60., chunk=3000000):
    """Distance to the other side of the body, straight inwards."""
    a, e, f = corners[:, 0], corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0]
    n = np.cross(e, f)
    out = np.full(len(points), limit)
    step = max(1, chunk // len(corners))
    for s in range(0, len(points), step):
        p, d = points[s:s + step], -normals[s:s + step]
        with np.errstate(divide="ignore", invalid="ignore"):
            det = d @ n.T
            t = ((a * n).sum(1)[None] - p @ n.T) / det
            hit = p[:, None] + d[:, None] * t[..., None] - a[None]
            size = (n * n).sum(1)
            v = (np.cross(hit, f[None]) * n[None]).sum(2) / size
            w = (np.cross(e[None], hit) * n[None]).sum(2) / size
            ok = (det > 1e-9 * 0) & (t > .5) & (v >= 0) & (w >= 0) & (v + w <= 1)
        out[s:s + step] = np.minimum(out[s:s + step], np.where(ok, t, limit).min(1))
    return out


# --- noise --------------------------------------------------------------

class Noise:
    def __init__(self, seed):
        r = np.random.default_rng(seed)
        self.perm = r.permutation(256)
        self.grad = unit(r.normal(size=(256, 3)))
        self.shift = r.uniform(0, 200, 3)

    def __call__(self, p):
        p = p + self.shift
        i = np.floor(p).astype(int)
        f = p - i
        w = f * f * f * (f * (f * 6 - 15) + 10)
        total = 0.
        for c in range(8):
            o = np.array([c & 1, c >> 1 & 1, c >> 2])
            k = (i + o) & 255
            g = self.grad[self.perm[(self.perm[(self.perm[k[:, 0]] + k[:, 1]) & 255] + k[:, 2]) & 255]]
            total = total + (g * (f - o)).sum(1) * np.where(o, w, 1 - w).prod(1)
        return total * 1.6

    def more(self, p, octaves=3):
        return sum(self(p * 2.03 ** k + 17.1 * k) * .5 ** k for k in range(octaves))


# --- carving ------------------------------------------------------------

def spread(points, count, rng, weight=None):
    """Evenly spread vertices, the heavy ones first."""
    pick = [int(rng.integers(len(points)))]
    d = np.linalg.norm(points - points[pick[0]], axis=1)
    weight = np.ones(len(points)) if weight is None else weight
    while len(pick) < count:
        pick.append(int((d * weight).argmax()))
        d = np.minimum(d, np.linalg.norm(points - points[pick[-1]], axis=1))
    return np.array(pick)


def flakes(p, t, rings, cap, span, rng, turn):
    """Cut a body like a stone breaks: flat faces that meet in sharp ridges,
    then shells struck off the ridges. No cut goes deeper than `cap`.
    Returns (points, tone of the face each point lies on)."""
    x, tone = p.copy(), np.zeros(len(p))
    total = np.linalg.norm(np.cross(p[t[:, 1]] - p[t[:, 0]], p[t[:, 2]] - p[t[:, 0]]), axis=1).sum() / 2
    n = normals_of(x, t)
    for i in spread(p, int(np.clip(total / (.42 * span ** 2), 16, 110)), rng):
        far = np.linalg.norm(p - p[i], axis=1)
        k = unit(unit(n[far < .45 * span].mean(0)) + turn * rng.uniform(.3, 1) * unit(rng.normal(size=3)))
        up = x @ k
        deep = cap[i] * rng.uniform(.55, 1)
        # Higher where the body goes on beyond the face: a cut ends by itself.
        level = max(up[far < span].max() - deep, up[(far >= span) & (far < 1.25 * span)].max(initial=-1e9))
        hit = (far < span) & (up > level)
        x[hit] -= (up[hit] - level)[:, None] * k
        tone[hit] = rng.uniform(-1, 1)
    for part, count, most in ((.6, .8, .75), (.34, 1.3, .3)):
        n = normals_of(x, t)
        wide = rings.mean(n, 10)
        ridge = np.clip(1 - np.linalg.norm(wide, axis=1), 0, .2)
        wide = unit(wide)
        for i in spread(x, int(np.clip(total / span ** 2 * count / part, 12, 420)), rng, .01 + ridge / max(ridge.max(), 1e-6)):
            if ridge[i] < .12 * ridge.max():
                continue        # a shell in the middle of a face looks like a drilled hole
            deep = most * cap[i] * rng.uniform(.3, 1)
            ball = (part * span * rng.uniform(.5, 1)) ** 2 / (8 * deep)
            k = unit(wide[i] + .16 * unit(rng.normal(size=3)))
            d = x - (x[i] + k * (ball - deep))
            far = np.linalg.norm(d, axis=1)
            hit = far < ball
            x[hit] += d[hit] * (ball / np.maximum(far[hit], 1e-6) - 1)[:, None]
            tone[hit] = tone[hit] * .4 + rng.uniform(-.6, .6)
    return x, tone


def cracks(size, centre, count, rng, noise):
    """Broken planes through the body: f(points) -> distance, width, depth 0-1."""
    out = []
    for i in range(count):
        m = unit(rng.normal(size=3) * 1 / np.maximum(size, 1))
        q = centre + rng.uniform(-.28, .28, 3) * size
        slide = rng.uniform(0, 90, 3)
        wide = np.clip(.016 * size.max(), 1.3, 6.) * rng.uniform(.8, 1.3)

        def one(p, m=m, q=q, slide=slide, wide=wide, i=i):
            bend = 7 * np.abs(noise(p / 34 + slide)) + 2.2 * np.abs(noise(p / 9 + slide)) + .4 * noise(p / 3 + slide)
            runs = smooth(.55 + 2.3 * noise(p / (.45 * size.mean()) + slide + 31))
            return (p - q) @ m + bend, wide * (.55 + .45 * runs), runs
        out.append(one)
    return out


def carve(points, uv, faces, slots, style, seed):
    """The new surface: (points, uv, welded ids, faces, slots, colours, normals)."""
    from shared_lib import smooth_mesh
    rng, noise = np.random.default_rng(seed), Noise(seed + 1)
    area = np.linalg.norm(np.cross(points[faces[:, 1]] - points[faces[:, 0]],
                                   points[faces[:, 2]] - points[faces[:, 0]]), axis=1) / 2
    faces, slots = faces[area > 1e-3], slots[area > 1e-3]
    old = points[faces]
    low, high = points.min(0), points.max(0)
    size, centre = high - low, (low + high) / 2
    total = area.sum()
    fine = np.clip(np.sqrt(total * 2.31 / style["triangles"]), 1.1, 6.)
    # Long narrow faces would become slivers if they were divided evenly.
    sides = np.linalg.norm(points[faces] - points[np.roll(faces, 1, axis=1)], axis=2)
    level = int(np.clip(np.percentile(sides, 20) / (1.9 * fine), 1, 4 if len(faces) < 1500 else 2))
    new, _, src, bary, tri = smooth_mesh(points, faces, style["crease"], level)
    flat_at = np.einsum("nk,nkj->nj", bary, points[faces[src]])
    bulge = np.linalg.norm(new - flat_at, axis=1, keepdims=True)
    new = flat_at + (new - flat_at) * np.minimum(1, ROUND / np.maximum(bulge, 1e-9))
    uv = np.einsum("nk,nkj->nj", bary, uv[faces[src]])
    slot = slots[src[tri[:, 0]]]
    rifts = cracks(size, centre, style["cracks"], rng, noise)

    def length(p):
        want = np.full(len(p), fine * 1.85)
        for f in rifts:
            s, w, runs = f(p)
            want = np.where((np.abs(s) < 1.2 * w + .25 * fine) & (runs > .05), np.minimum(want, max(.6, .6 * fine)), want)
        return want

    length.least = max(.6, .6 * fine) if rifts else 0.
    wid = weld(new)
    new, uv, wid, tri, slot = divide(new, uv, wid, tri, slot, length)
    _, first, wid = np.unique(wid, return_index=True, return_inverse=True)
    wid = wid.ravel()
    p = new[first]
    t = wid[tri]
    good = (t[:, 0] != t[:, 1]) & (t[:, 1] != t[:, 2]) & (t[:, 2] != t[:, 0])
    tri, t, slot = tri[good], t[good], slot[good]
    rings = Rings(t, len(p))
    n = normals_of(p, t)
    n = unit(rings.mean(n, 6))
    body = np.linalg.norm(points[faces].reshape(-1, 3).max(0) - points[faces].reshape(-1, 3).min(0))
    amp = min(LIMIT, style["depth"] * np.sort(size)[0])
    # Thin tips and blades get less.
    thick = thickness(p, n, old)
    local = np.clip(thick * .3, .25, amp) / amp
    local = rings.mean(local, 12)
    a = amp * local
    grain = noise.more(p / 7.5, 4)
    h = np.zeros(len(p))
    shade = np.zeros(len(p))
    cap = np.minimum(a, np.where(n[:, 1] > .6, WALK, LIMIT) * .86)
    span = np.clip(style["facet"] * np.sqrt(np.sort(size)[1] * amp), 9, 90)
    broken, tone = flakes(p, t, rings, cap, span, rng, style["turn"])
    shade += tone * .6
    # Layers that broke off one over another.
    if style["layers"]:
        m = unit(np.array([.12, 1., .08]) + .25 * rng.normal(size=3))
        s = (p @ m) / (style["layers"] * size.min()) + .1 * noise(p / 60 + 5)
        k = np.floor(s)
        f = s - k
        hang = np.sin(k * 12.9898) * .5
        h += a * .18 * (hang * smooth(f / .1) + np.sin((k - 1) * 12.9898) * .5 * (1 - smooth(f / .1))) * (1 - np.abs(n @ m)) ** .5
    dark, beside = np.zeros(len(p)), np.zeros(len(p))
    for f in rifts:
        s, w, runs = f(p)
        cut = np.clip(1 - np.abs(s) / (w * 1.25), 0, 1) ** .8 * runs
        h -= cut * np.minimum(a * .85, 3.6)
        h -= (s > 0) * .13 * a * runs * np.exp(-np.abs(s) / 11)
        dark = np.maximum(dark, cut)
        beside = np.maximum(beside, runs * np.exp(-(s / (2.6 * w)) ** 2))
    # The skin of the stone.
    h += np.minimum(a, 3) * (.03 * grain + .035 * noise.more(p / 2.1, 2))
    pits = np.clip(noise(p / 3.1 + 77) - .33, 0, 1)
    h -= np.minimum(a, 3) * .12 * pits * smooth(.4 + 2 * noise(p / 24 + 3))
    # A little wear, or every ridge would be a knife.
    moved = rings.mean(broken, 1, .75)
    moved = moved + unit(rings.mean(normals_of(moved, t), 2)) * h[:, None]
    moved = fit(moved, p, t, rings, old, style["walk"])
    # Colours: R hollow, G worn edge, B tone of the break.
    out = normals_of(moved, t)
    rise = ((moved - p) * n).sum(1)
    wide = rise - rings.mean(rise, int(np.clip((9 / fine) ** 2, 12, 60)))
    close = rise - rings.mean(rise, int(np.clip((4 / fine) ** 2, 3, 14)))
    hollow = np.clip(-wide / (.28 * amp), 0, 1) * .65 + np.clip(-close / (.1 * amp), 0, 1) * .5
    # Along a crack the rim stays dull, or the crack itself would look light.
    worn = (np.clip(wide / (.3 * amp), 0, 1) * .5 + np.clip(close / (.07 * amp), 0, 1) * .6) * (1 - .9 * beside)
    hollow = np.maximum(hollow, .45 * beside)
    colour = np.stack([np.clip(np.maximum(hollow, dark), 0, 1), np.clip(worn, 0, 1),
                       np.clip(.5 + .35 * shade + .2 * grain, 0, 1), np.ones(len(p))], 1)
    return moved, uv, wid, tri, slot, colour, out, old, dict(fine=fine, amp=amp)


def standable(old):
    return unit(np.cross(old[:, 1] - old[:, 0], old[:, 2] - old[:, 0]))[:, 1] > .7


def old_spots(old, count=1000):
    """The old corners and points spread over the old faces."""
    rng = np.random.default_rng(5)
    size = np.linalg.norm(np.cross(old[:, 1] - old[:, 0], old[:, 2] - old[:, 0]), axis=1)
    pick = rng.choice(len(old), count, p=size / size.sum())
    r, s = np.sqrt(rng.random((count, 1))), rng.random((count, 1))
    return np.concatenate([np.unique(np.round(old.reshape(-1, 3), 3), axis=0),
                           old[pick, 0] * (1 - r) + old[pick, 1] * r * (1 - s) + old[pick, 2] * r * s])


def nearest(spots, points):
    """Distance from each spot to the nearest of many points, and who that is."""
    a, b = spots.astype("f4"), points.astype("f4")
    far = (a * a).sum(1)[:, None] + (b * b).sum(1)[None] - 2 * a @ b.T
    who = far.argmin(1)
    return np.linalg.norm(spots - points[who], axis=1), who


def fit(moved, base, t, rings, old, walk):
    """Take back part of the carving where it goes farther than the collision allows."""
    step, keep = moved - base, np.ones(len(base))
    flat = standable(old) if walk else np.zeros(len(old), bool)
    spots = old_spots(old)
    d, top = np.zeros(len(base)), np.full(len(base), LIMIT * GOAL)
    again = np.ones(len(base), bool)
    for turn in range(7):
        now = base + step * keep[:, None]
        d[again] = closest(now[again], old)[0]
        if flat.any():
            dw = closest(now[again], old[flat])[0]
            top[again] = np.where(dw < d[again] + .5, WALK, LIMIT) * GOAL
        need = np.where(d > top, top / np.maximum(d, 1e-6) * .97, 1.)
        # Old corners that were cut too deep: give back what stands around them.
        low, _ = nearest(spots, now)
        for q, off in zip(spots[low > LIMIT * GOAL], low[low > LIMIT * GOAL]):
            near = np.linalg.norm(now - q, axis=1) < off + 5
            need[near] = np.minimum(need[near], .94 * LIMIT * GOAL / off)
        if (need > .999).all():
            break
        # No steps in the surface: the neighbours give back a little too.
        wide = need.copy()
        for _ in range(8):
            wide = np.minimum(wide, 1 - (1 - np.minimum.reduceat(wide[rings.near], rings.start)) * .8)
        factor = np.minimum(need, rings.mean(wide, 2))
        again = factor < .9999
        keep *= factor
    # The corners and the middle of every triangle, as check() will see them.
    left = np.arange(len(t))
    for _ in range(12):
        now = base + step * keep[:, None]
        ends, back = np.unique(t[left], return_inverse=True)
        spots = np.concatenate([now[ends], now[t[left]].mean(1)])
        d = closest(spots, old)[0]
        over = d > LIMIT * .98
        high = np.flatnonzero((d > WALK * .98) & ~over)
        if flat.any() and len(high):
            # An edge between a top and a side is as near to both: a top then.
            over[high] = closest(spots[high], old[flat])[0] < d[high] + .01
        bad = over[back.reshape(-1, 3)].any(1) | over[len(ends):]
        if not bad.any():
            break
        move = np.unique(t[left[bad]])
        keep[move] *= .88
        touched = np.zeros(len(base), bool)
        touched[move] = True
        left = np.flatnonzero(touched[t].any(1))
    return base + step * keep[:, None]


def check(moved, t, old, walk_rule):
    """Largest distance between the two surfaces, both ways, on a dense sample."""
    corners = moved[t]
    samples = np.concatenate([moved, corners.mean(1)])
    d, _, which = closest(samples, old)
    flat = standable(old)[which] & bool(walk_rule)
    back, _ = nearest(old_spots(old), moved)
    return dict(max=float(d.max()), p95=float(np.percentile(d, 95)), mean=float(d.mean()),
                walk_max=float(d[flat].max()) if flat.any() else 0., back_max=float(back.max()),
                back_p95=float(np.percentile(back, 95)))


def write(path, name, moved, uv, wid, tri, slot, colour, normal, names):
    import actors
    from shared_lib import write_glb
    f = actors.init()
    f.j["asset"]["generator"] = "Ashen Reborn new rocks (local)"
    actors.new(f, name)
    for i, label in enumerate(names):
        part = tri[slot == i]
        if not len(part):
            continue
        used, back = np.unique(part.ravel(), return_inverse=True)
        f.j["materials"].append(dict(name=label, doubleSided=False, pbrMetallicRoughness=dict(
            baseColorFactor=[.5, .5, .5, 1], metallicFactor=0, roughnessFactor=.9)))
        f.j["meshes"][-1]["primitives"].append(dict(attributes=dict(
            POSITION=f.array(moved[wid[used]] / 100), NORMAL=f.array(normal[wid[used]]),
            TEXCOORD_0=f.array(uv[used]), COLOR_0=f.array(colour[wid[used]])),
            indices=f.array(back.ravel(), True), material=len(f.j["materials"]) - 1))
    write_glb(f, path)


def style_of(path, rules):
    style = dict(rules["styles"]["default"])
    for row in rules["styles"]["by_name"]:
        if re.search(row["name"], path):
            style.update({k: v for k, v in row.items() if k != "name"})
    return style


def make(path, row, rules):
    start = time.time()
    style = style_of(path, rules)
    glb, node = row["source"]
    points, uv, faces, slots, names = Glb(glb).mesh(node)
    seed = zlib.crc32(path.encode())
    moved, uv, wid, tri, slot, colour, normal, old, more = carve(points, uv, faces, slots, style, seed)
    t = wid[tri]
    edges = np.sort(np.concatenate([t[:, [0, 1]], t[:, [1, 2]], t[:, [2, 0]]]), axis=1)
    _, use = np.unique(edges, axis=0, return_counts=True)
    off = check(moved, t, old, style["walk"])
    name = "NR_" + row["asset"][3:].replace("props_", "", 1)
    good = off["max"] <= LIMIT and off["back_max"] <= LIMIT and off["walk_max"] <= WALK
    result = dict(model=path, mesh=name, asset=row["asset"], ok=bool(good), count=row["count"], maps=len(row["maps"]),
                  triangles_before=int(len(faces)), triangles=int(len(tri)), vertices=int(len(moved)), slots=names,
                  size_cm=[round(float(x), 1) for x in points.max(0) - points.min(0)],
                  edge_cm=round(float(more["fine"]), 2), depth_cm=round(float(more["amp"]), 2),
                  open_edges=int((use == 1).sum()), off_cm={k: round(v, 2) for k, v in off.items()},
                  old=sorted(set(row["old"])), seconds=round(time.time() - start, 1))
    target = OUT / (name + ".glb")
    if good:
        write(target, name, moved, uv, wid, tri, slot, colour, normal, names)
        result["glb_mb"] = round(target.stat().st_size / 1e6, 1)
    elif target.is_file():
        target.unlink()
    result["seconds"] = round(time.time() - start, 1)
    return result


def signature(path, row, rules):
    data = json.dumps([VERSION, path, style_of(path, rules), row["source"][1]], sort_keys=True).encode()
    return hashlib.sha1(data + Path(__file__).read_bytes()).hexdigest()


def main():
    ask = argparse.ArgumentParser()
    ask.add_argument("--only", default="")
    ask.add_argument("--list", action="store_true")
    ask.add_argument("--force", action="store_true")
    ask.add_argument("--jobs", type=int, default=4)
    args = ask.parse_args()
    rules = read(RULES)
    found = find_models(rules)
    order = sorted(found, key=lambda p: (-found[p]["count"], p))
    if args.list:
        for p in order:
            print(found[p]["count"], len(found[p]["maps"]), p)
        print("modeli=%d sztuk=%d" % (len(order), sum(r["count"] for r in found.values())))
        return 0
    words = [w for w in args.only.split(",") if w]
    chosen = [p for p in order if (any(w in p for w in words) if words else True)]
    OUT.mkdir(parents=True, exist_ok=True)
    report = read(OUT / "report.json") if (OUT / "report.json").is_file() else {}
    # A model the rule no longer takes leaves the table and the data.
    report = {p: r for p, r in report.items() if p in found}
    for file in OUT.glob("NR_*.glb"):
        if file.stem not in {r["mesh"] for r in report.values()}:
            file.unlink()
    todo = []
    for p in chosen:
        sign = signature(p, found[p], rules)
        have = report.get(p)
        if not args.force and have and have.get("signature") == sign and (not have["ok"] or (OUT / (have["mesh"] + ".glb")).is_file()):
            continue
        todo.append((p, sign))
    with concurrent.futures.ProcessPoolExecutor(max(1, args.jobs)) as pool:
        jobs = {pool.submit(make, p, found[p], rules): (p, s) for p, s in todo}
        for job in concurrent.futures.as_completed(jobs):
            p, sign = jobs[job]
            try:
                report[p] = dict(job.result(), signature=sign)
                r = report[p]
                print("%-4s %-34s %6d -> %7d tr  odchyłka max %.2f p95 %.2f chód %.2f wstecz %.2f cm  %s MB %.0f s" % (
                    "OK" if r["ok"] else "ODRZ", r["mesh"][-34:], r["triangles_before"], r["triangles"], r["off_cm"]["max"],
                    r["off_cm"]["p95"], r["off_cm"]["walk_max"], r["off_cm"]["back_max"], r.get("glb_mb", "-"), r["seconds"]), flush=True)
                write_table(report)     # an interrupted run goes on from here
            except Exception as error:
                print("BŁĄD", p, type(error).__name__, error, flush=True)
    bad = [p for p in chosen if not report.get(p, {}).get("ok")]
    write_table(report)
    print("gotowe=%d pominięte=%d odrzucone=%d" % (len(chosen) - len(bad), len(chosen) - len(todo), len(bad)), flush=True)
    return 1 if bad else 0


def write_table(report):
    part = OUT / "report.json.part"
    part.write_text(json.dumps(report, ensure_ascii=False, indent=1))
    os.replace(part, OUT / "report.json")
    swap = {old: r["mesh"] for r in report.values() if r["ok"] for old in r["old"]}
    part = OUT / "table.json.part"
    part.write_text(json.dumps(dict(format=1, meshes=swap), indent=1, sort_keys=True))
    os.replace(part, OUT / "table.json")


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    os.environ.setdefault("RB_MAP", "l01_a")
    for key, value in re.findall(r'^(?:export )?(RB_\w+)="?([^"\n]*)"?', (ROOT / ".local.sh").read_text(), re.M):
        os.environ.setdefault(key, value)
    sys.exit(main())
