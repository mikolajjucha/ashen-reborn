"""Full crowns for the trees and bushes of every map (RB_TREES).

  python3 Tools/trees.py assets          atlases and meshes -> Private/Trees
  python3 Tools/trees.py maps [L01_A]    trees set on the ground (feet.json) and
                                         crowns cut to the walls -> Private/Trees/<Tag>.bin
  python3 Tools/trees.py feet            trees the last "maps" left in the air
  python3 Tools/trees.py list            what is used where

Needs RB_HOST (read only), Private/<Map>/props.json, Private/<Tag>Materials and
for `assets` the CC0 sets in Private/Trees/cc0 (Tools/trees_fetch.sh). Rules:
Unreal/Config/LightLib/trees.json. Trunks and branches of the game stay: Source
counts the collisions. Import: Tools/trees.sh.

<Tag>.bin: "TR02", int32 groups, then per group: int32 mesh (species*4+shape,
shape 3 is a limb, +100 for the shoots at a foot), int32 far (cm, 0 never),
int32 count, count * 16 float32: place 3, quaternion 4, scale 3 (UE, cm), crown
centre 3, depth, tone, how far the tree was let down.
<Tag>.json: meshes whose old leaves are hidden (hide) and keep the collar of the
trunk (foot), trees to let down (sink), and the numbers.
"""
from __future__ import annotations

import json
import os
import re
import struct
import sys
import time
import zlib
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("RB_MAP", "l01_a")
import trees_atlas  # noqa: E402
import trees_crown as crown  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
PRIVATE = ROOT / "Private"
OUT = PRIVATE / "Trees"
RULES = json.loads((ROOT / "Unreal/Config/LightLib/trees.json").read_text())
SPECIES = list(RULES["species"])
ORIGIN = np.array([1408., 320., -416.])
VEGETATION = re.compile("nature/|bouleau|climbplant", re.I)
LODS = 3


def rule_for(path):
    if re.search(RULES["dead"], path):
        return None
    for pattern, rule in RULES["models"]:
        if re.search(pattern, path):
            return rule
    return None


# --- models -----------------------------------------------------------------

class Models:
    def __init__(self):
        import shared_lib
        self.lib, self.mesh = shared_lib, shared_lib.mesh
        self.cache, self.crowns, self.pictures = {}, {}, {}

    def parts(self, path):
        if path not in self.cache:
            _, _, a, parts, dirs = self.lib.model.data(path)
            self.cache[path] = (a[:, 4:7].astype(float), a[:, 10:12].astype(float), parts, dirs)
        return self.cache[path]

    def triangles(self, path):
        p, _, parts, _ = self.parts(path)
        return np.concatenate([p[f] for _, f in parts])

    def picture(self, name, dirs):
        """Alpha of a texture, or None."""
        for d in dirs:
            key = (d.replace("\\", "/").strip("/") + "/" + name).lower()
            if key in self.pictures:
                return self.pictures[key]
            raw = self.mesh._material_file(key + ".vmt")
            if raw is None:
                continue
            text = raw.decode("latin1") if isinstance(raw, bytes) else raw
            base = re.search(r'(?i)"?\$basetexture"?\s+"?([^"\s]+)', text)
            vtf = base and self.mesh._material_file(base[1].replace("\\", "/").lower().removesuffix(".vtf") + ".vtf")
            if vtf:
                image = self.lib.codec.decode(vtf)
                self.pictures[key] = np.asarray(image.getchannel("A")) > 110
                return self.pictures[key]
        return None

    def crown(self, path):
        if path in self.crowns:
            return self.crowns[path]
        rule = rule_for(path)
        p, uv, parts, dirs = self.parts(path)
        wood, leaves, cards = [], [], []
        for name, f in parts:
            if not re.search(RULES["leaves"], name):
                wood.append(p[f])
                continue
            bark = uv[f][..., 0].mean(1) % 1 < rule.get("wood_u", -1)
            wood.append(p[f[bark]])
            leaves.append(p[f[~bark]])
            cards.append((uv[f[~bark]], self.picture(name, dirs)))
        empty = np.zeros((0, 3, 3))
        wood, leaves = np.concatenate(wood + [empty]), np.concatenate(leaves + [empty])

        def inked(tris, step, rng):
            q, i = crown.sample(tris, step, rng)
            # Barycentric weights back from the point; then look at the picture.
            a, b, c = tris[i, 0], tris[i, 1], tris[i, 2]
            n = np.cross(b - a, c - a)
            nn = np.maximum((n * n).sum(1), 1e-12)
            w1 = (np.cross(q - a, c - a) * n).sum(1) / nn
            w2 = (np.cross(b - a, q - a) * n).sum(1) / nn
            keep = np.ones(len(q), bool)
            first = 0
            for t, alpha in cards:
                m = (i >= first) & (i < first + len(t))
                if alpha is not None and m.any():
                    k = i[m] - first
                    at = t[k, 0] + (t[k, 1] - t[k, 0]) * w1[m, None] + (t[k, 2] - t[k, 0]) * w2[m, None]
                    h, w = alpha.shape
                    keep[m] = alpha[(at[:, 1] % 1 * h).astype(int) % h, (at[:, 0] % 1 * w).astype(int) % w]
                first += len(t)
            return q[keep], i[keep]

        if np.ptp(p[:, 2]) < 130:  # toy trees of a painted distance
            rule = dict(rule, clear=0)
        self.crowns[path] = (*crown.grow(wood, leaves, rule, path, inked), rule)
        return self.crowns[path]


# --- the map around a tree ------------------------------------------------------

def angles(pitch, yaw, roll):
    """Source AngleMatrix: columns forward, left, up."""
    p, y, r = np.radians([pitch, yaw, roll])
    sp, cp, sy, cy, sr, cr = np.sin(p), np.cos(p), np.sin(y), np.cos(y), np.sin(r), np.cos(r)
    return np.array([[cp * cy, sr * sp * cy - cr * sy, cr * sp * cy + sr * sy],
                     [cp * sy, sr * sp * sy + cr * cy, cr * sp * sy - sr * cy],
                     [-sp, sr * cp, cr * cp]])


def glb_triangles(path):
    """All triangles of a world .glb in Source units (mesh.gl undone)."""
    raw = path.read_bytes()
    size = struct.unpack_from("<I", raw, 12)[0]
    doc, start = json.loads(raw[20:20 + size]), 28 + size

    def array(index, kind, width):
        a = doc["accessors"][index]
        v = doc["bufferViews"][a["bufferView"]]
        return np.frombuffer(raw, kind, a["count"] * width, start + v.get("byteOffset", 0) + a.get("byteOffset", 0))

    out = []
    for m in doc["meshes"]:
        for part in m["primitives"]:
            p = array(part["attributes"]["POSITION"], "<f4", 3).reshape(-1, 3)
            f = array(part["indices"], "<u4", 1).reshape(-1, 3)
            out.append(p[f])
    t = np.concatenate(out).astype(float)
    return np.stack([t[..., 0], -t[..., 2], t[..., 1]], -1) / .0254 + ORIGIN


class Solids:
    def __init__(self, tag, props, inverse, models):
        files = [f for f in sorted((PRIVATE / (tag + "Materials")).glob("*.glb")) if "Details" not in f.name]
        tris = [glb_triangles(f) for f in files]
        for name, place, turn in props["inst"]:
            path = inverse[name]
            if VEGETATION.search(path):
                continue
            try:
                t = models.triangles(path)
            except Exception as error:
                print("  nieczytelny", path, repr(error)[:60])
                continue
            tris.append(t @ angles(*turn).T + place)
        self.t = np.concatenate(tris)
        self.lo, self.hi = self.t.min(1), self.t.max(1)

    def near(self, lo, hi):
        m = ((self.lo <= hi) & (self.hi >= lo)).all(1)
        return self.t[m]


def crossing(a, b, tris, chunk=400000):
    """For paired segments a-b and triangles: does each pair meet?"""
    hit = np.zeros(len(a), bool)
    for s in range(0, len(a), chunk):
        k = np.s_[s:s + chunk]
        p, d, t = a[k], b[k] - a[k], tris[k]
        e1, e2 = t[:, 1] - t[:, 0], t[:, 2] - t[:, 0]
        h = np.cross(d, e2)
        det = (e1 * h).sum(1)
        ok = np.abs(det) > 1e-9
        inv = 1 / np.where(ok, det, 1)
        q = p - t[:, 0]
        u = (q * h).sum(1) * inv
        r = np.cross(q, e1)
        v = (d * r).sum(1) * inv
        w = (e2 * r).sum(1) * inv
        hit[k] = ok & (u >= 0) & (v >= 0) & (u + v <= 1) & (w >= 0) & (w <= 1)
    return hit


class Grid:
    """Triangles by the cells of a coarse grid they touch."""

    def __init__(self, tris, cell=64.):
        self.t, self.cell = tris, cell
        self.lo, self.hi = tris.min(1), tris.max(1)
        self.base = self.lo.min(0) if len(tris) else np.zeros(3)
        a = ((self.lo - self.base) // cell).astype(int)
        b = ((self.hi - self.base) // cell).astype(int)
        self.size = b.max(0) + 2 if len(tris) else np.ones(3, int)
        n = (b - a + 1).prod(1) if len(tris) else np.zeros(0, int)
        which = np.repeat(np.arange(len(tris)), n)
        k = np.arange(len(which)) - np.repeat(np.cumsum(n) - n, n)
        d = (b - a + 1)[which] if len(which) else np.zeros((0, 3), int)
        c = a[which] + np.stack([k % d[:, 0], k // d[:, 0] % d[:, 1], k // (d[:, 0] * d[:, 1])], 1) if len(which) else d
        key = self.key(c)
        order = np.argsort(key, kind="stable")
        self.keys, self.which = key[order], which[order]

    def key(self, c):
        return c[:, 0] + self.size[0] * (c[:, 1] + self.size[1] * c[:, 2])

    def pairs(self, lo, hi):
        """(box, triangle) whose bounds overlap, each once."""
        a = np.maximum((lo - self.base) // self.cell, 0).astype(int)
        b = np.minimum((hi - self.base) // self.cell, self.size - 1).astype(int)
        d = np.maximum(b - a + 1, 0)
        n = d.prod(1)
        box = np.repeat(np.arange(len(lo)), n)
        if not len(box):
            return box, box
        k = np.arange(len(box)) - np.repeat(np.cumsum(n) - n, n)
        d = d[box]
        c = a[box] + np.stack([k % d[:, 0], k // d[:, 0] % d[:, 1], k // (d[:, 0] * d[:, 1])], 1)
        key = self.key(c)
        s, e = np.searchsorted(self.keys, key), np.searchsorted(self.keys, key, "right")
        m = e - s
        box = np.repeat(box, m)
        tri = self.which[np.arange(len(box)) - np.repeat(np.cumsum(m) - m, m) + np.repeat(s, m)]
        ok = ((lo[box] <= self.hi[tri]) & (hi[box] >= self.lo[tri])).all(1)
        both = np.unique(box[ok] * len(self.t) + tri[ok])
        return both // len(self.t), both % len(self.t)


def blocked(a, b, grid):
    """a, b: [things, segments, 3]. Which things touch a triangle of the grid."""
    out = np.zeros(len(a), bool)
    if not len(grid.t) or not len(a):
        return out
    lo, hi = np.minimum(a, b), np.maximum(a, b)
    thing, tri = grid.pairs(lo.min(1), hi.max(1))
    m = a.shape[1]
    for s in range(0, len(thing), 4000):
        t, j = thing[s:s + 4000], tri[s:s + 4000]
        near = ((lo[t] <= grid.hi[j][:, None]) & (hi[t] >= grid.lo[j][:, None])).all(2)
        i, k = np.nonzero(near)
        if len(i):
            h = crossing(a[t[i], k], b[t[i], k], grid.t[j[i]])
            out[t[i[h]]] = True
    return out


def pierced(cards, grid):
    """cards: [things, faces, 3, 3]. Which things an edge of the map runs through."""
    out = np.zeros(len(cards), bool)
    if not len(grid.t) or not len(cards):
        return out
    flat = cards.reshape(len(cards), -1, 3)
    thing, tri = grid.pairs(flat.min(1), flat.max(1))
    n = cards.shape[1]
    for s in range(0, len(thing), 4000):
        t, w = thing[s:s + 4000], grid.t[tri[s:s + 4000]]
        for i in range(3):
            h = crossing(np.repeat(w[:, i], n, 0), np.repeat(w[:, (i + 1) % 3], n, 0), cards[t].reshape(-1, 3, 3))
            out[t[h.reshape(-1, n).any(1)]] = True
    return out


def faces(shape):
    return np.concatenate([p[f] for p, _, f in (crown.spray_mesh(shape, lod) for lod in (0, 1))]).astype(float)


def outline(shape):
    """Edges and diagonals of the near and the middle mesh of a spray."""
    found = []
    for lod in (0, 1):
        p, _, f = crown.spray_mesh(shape, lod)
        e = np.unique(np.sort(np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]]), axis=1), axis=0)
        found.append(p[e])
    return np.concatenate(found).astype(float)


# A hair larger than drawn, so rounding to float32 cannot bring a card into a wall.
OUTLINES = [outline(i) * 1.02 for i in range(crown.SPRAYS)]
FACES = [faces(i) * 1.02 for i in range(crown.SPRAYS)]


def cut(R, stems, rule, solids):
    """World rows without what would stand in a wall, behind one or too low."""
    if not len(R):
        return R, dict(wall=0, hidden=0, low=0)
    reach = R[:, 2:5] + R[:, 5:8] * R[:, 11:12]
    pad = R[:, 11].max()
    lo = np.minimum(R[:, 2:5], reach).min(0) - pad
    hi = np.maximum(R[:, 2:5], reach).max(0) + pad
    lo[2] = min(lo[2], min(f[2] for f, _ in stems)) - rule["clear"] - 20
    for f, h in stems:
        lo, hi = np.minimum(lo, np.minimum(f, h)), np.maximum(hi, np.maximum(f, h))
    near = Grid(solids.near(lo, hi))
    n = len(R)
    spray = R[:, 0] != crown.LIMB
    wall = np.zeros(n, bool)
    # 1. cards and limbs against every face
    for shape in range(crown.SPRAYS):
        m = R[:, 0] == shape
        # UE mirrors y, so the side of the mesh is x cross z here.
        axes = np.stack([R[m, 5:8], np.cross(R[m, 5:8], R[m, 8:11]), R[m, 8:11]], 1)
        place = lambda v: np.einsum("sek,nkj->nsej", v, axes) * R[m, 11][:, None, None, None] + R[m, 2:5][:, None, None]
        e = place(OUTLINES[shape])
        wall[m] = blocked(e[:, :, 0], e[:, :, 1], near) | pierced(place(FACES[shape]), near)
    wall[~spray] = blocked(R[~spray, None, 2:5], reach[~spray, None], near)
    low, hidden = np.zeros(n, bool), np.zeros(n, bool)
    if rule["clear"]:
        # 2. nothing between the stem and the leaves
        tree = R[:, 1].astype(int)
        foot, head = np.array([s[0] for s in stems])[tree], np.array([s[1] for s in stems])[tree]
        mid = R[:, 2:5] + R[:, 5:8] * R[:, 11:12] * .5
        t = np.clip((mid[:, 2] - foot[:, 2]) / np.maximum(head[:, 2] - foot[:, 2], 1e-6), .05, 1)
        stem = foot + (head - foot) * t[:, None]
        if "stem" not in rule:  # a crooked trunk: look from the middle of the crown
            stem = np.broadcast_to(np.median(R[:, 2:5], 0), mid.shape)
        hidden = blocked(stem[:, None], mid[:, None], near) & ~wall
        # 3. headroom over the ground the tree stands on
        ground = Grid(near.t[near.t[..., 2].max(1) < foot[:, 2].max() + 100])
        pts = np.stack([R[:, 2:5], mid, reach], 1)
        drop = np.array([0, 0, rule["clear"]]) + np.outer(R[:, 11] * .22, [0, 0, 1])
        low = blocked(pts, pts - drop[:, None], ground) & spray & ~wall & ~hidden
    return crown.prune(R, wall | hidden | low), dict(wall=int(wall.sum()), hidden=int(hidden.sum()), low=int(low.sum()))


# --- standing on the ground -----------------------------------------------------

REACH, LIFT, MOST, DEEPER = 150., 60., 40., 2.  # Source units


def drop(points, grid, lift=LIFT):
    """Height of every point over the nearest surface under or above it; nan: none near."""
    gap = np.full(len(points), np.nan)
    at, tri = grid.pairs(points - [.01, .01, REACH], points + [.01, .01, lift])
    t = grid.t[tri]
    a, b, c = t[:, 0], t[:, 1], t[:, 2]
    u, v, w = b - a, c - a, points[at] - a
    area = u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0]
    n = np.cross(u, v)
    flat = np.abs(n[:, 2]) > .25 * np.linalg.norm(n, axis=1)  # no walls
    with np.errstate(all="ignore"):
        s = (w[:, 0] * v[:, 1] - w[:, 1] * v[:, 0]) / area
        r = (u[:, 0] * w[:, 1] - u[:, 1] * w[:, 0]) / area
        ok = (np.abs(area) > 1e-6) & flat & (s >= 0) & (r >= 0) & (s + r <= 1)
    high = points[at[ok], 2] - (a[ok, 2] + s[ok] * u[ok, 2] + r[ok] * v[ok, 2])
    near = (high > -lift) & (high < REACH)
    for i, h in zip(at[ok][near], high[near]):
        if not abs(h) >= abs(gap[i]):
            gap[i] = h
    return gap


def feet(models, path, place, M, stems, rule, solids):
    """How far to let a tree down, its feet on the ground, and what is wrong."""
    p, uv, parts, _ = models.parts(path)
    # Wood only: the painted collar of a birch goes into the ground.
    bark = [f for name, f in parts if not re.search(RULES["leaves"], name)] or [np.zeros((0, 3), int)]
    bark = np.concatenate(bark)
    wooden = len(bark) > 0
    if not wooden:  # painted on cards: the whole bush
        bark = np.concatenate([f for _, f in parts])
    tris = p[bark] @ M.T + place
    flat = tris.reshape(-1, 3)
    grid = Grid(solids.near(flat.min(0) - [0, 0, REACH], flat.max(0) + [0, 0, LIFT]))
    if not len(grid.t):
        return 0., [], "nic pod drzewem"
    found, gaps = [], []
    for foot, _ in (stems if wooden else [(flat[flat[:, 2].argmin()], None)]):
        d = flat[:, :2] - foot[:2]
        mine = flat[(np.hypot(*d.T) < 45) | (not wooden)]
        mine = mine[mine[:, 2] < mine[:, 2].min() + 25] if len(mine) else mine
        if not len(mine):
            continue
        # The lowest point to every side.
        mid = mine[:, :2].mean(0)
        side = ((np.arctan2(*(mine[:, :2] - mid).T) + np.pi) / (2 * np.pi) * 8).astype(int) % 8
        ring = np.array([mine[side == k][mine[side == k][:, 2].argmin()] for k in np.unique(side)])
        gap = drop(ring, grid)
        seen = np.isfinite(gap)
        if not seen.any():
            continue
        gaps.append(float(gap[seen].max() if wooden else np.median(gap[seen])))
        ground = float((ring[seen, 2] - gap[seen]).min())
        found.append((np.array([*mid, ground]), float(np.percentile(np.hypot(*(mine[:, :2] - mid).T), 60))))
    if not gaps:
        low = tris[tris[..., 2].min(1) < flat[:, 2].min() + 60]
        held = blocked(low[:, [0, 1, 2]], low[:, [1, 2, 0]], grid).any()
        # Or its foot is simply deep in the ground.
        held = held or np.isfinite(drop(low.reshape(-1, 3), grid, REACH)).any()
        return 0., [], "" if held else "brak podłoża do %d cm" % (REACH * 2.54)
    worst = max(gaps)
    sink = max(worst + DEEPER, 0.) if worst > .5 else 0.
    # A tall tree may go deeper: nobody misses a fifth of its trunk.
    most = max(MOST, .2 * np.ptp(flat[:, 2])) if wooden else MOST
    if sink > most:  # half way down it would still hang: left where the game has it
        return 0., [], "szczelina %.0f cm, wolno opuścić o %.0f cm" % (worst * 2.54, most * 2.54)
    return sink, found, ""


def shoots(found, sink, rule, rng):
    """Small leafy shoots around every foot: they hide the seam with the ground."""
    rows = []
    for at, radius in found:
        for k in range(int(rng.integers(5, 8))):
            a = rng.uniform(0, 2 * np.pi)
            out = np.array([np.cos(a), np.sin(a), 0.])
            axis = crown.unit(out * rng.uniform(.5, 1.1) + [0, 0, 1.])
            base = at + out * min(radius, 14.) * rng.uniform(.5, 1.) - [0, 0, 1.5]
            rows.append([rng.integers(0, crown.SPRAYS), 0, *base, *axis, *crown.square(rng.normal(size=3), axis),
                         rng.uniform(7, 15), 0, rng.uniform(.25, .6), -1])
    return np.array(rows, float).reshape(-1, 15)


# --- to UE --------------------------------------------------------------------

def ue(p):
    return (np.asarray(p) - ORIGIN) * [2.54, -2.54, 2.54]


def quaternions(x, z):
    """Rotation whose axes are x and z (rows), already in UE space."""
    y = np.cross(z, x)
    m = np.stack([x, y, z], 2)  # columns
    t = m[:, 0, 0] + m[:, 1, 1] + m[:, 2, 2]
    q = np.zeros((len(x), 4))
    # The largest of the four, so nothing is divided by zero.
    c = np.stack([m[:, 0, 0] - m[:, 1, 1] - m[:, 2, 2], m[:, 1, 1] - m[:, 0, 0] - m[:, 2, 2],
                  m[:, 2, 2] - m[:, 0, 0] - m[:, 1, 1], t], 1)
    k = c.argmax(1)
    s = np.sqrt(1 + c[np.arange(len(k)), k]) * 2
    a = lambda i, j: m[:, i, j]
    table = [
        [s / 4, (a(0, 1) + a(1, 0)) / s, (a(0, 2) + a(2, 0)) / s, (a(2, 1) - a(1, 2)) / s],
        [(a(0, 1) + a(1, 0)) / s, s / 4, (a(1, 2) + a(2, 1)) / s, (a(0, 2) - a(2, 0)) / s],
        [(a(0, 2) + a(2, 0)) / s, (a(1, 2) + a(2, 1)) / s, s / 4, (a(1, 0) - a(0, 1)) / s],
        [(a(2, 1) - a(1, 2)) / s, (a(0, 2) - a(2, 0)) / s, (a(1, 0) - a(0, 1)) / s, s / 4]]
    for i in range(4):
        m_ = k == i
        for j in range(4):
            q[m_, j] = table[i][j][m_]
    return q


def map_rows(tag, name, models):
    props = json.loads((PRIVATE / name / "props.json").read_text())
    inverse = {v: k for k, v in props["paths"].items()}
    shared = props.get("shared", {})
    picked = [(inverse[n], n, np.array(p, float), a) for n, p, a in props["inst"]
              if rule_for(inverse[n]) and not re.search(RULES.get("skip", "$^"), "%s %s" % (name, inverse[n]))]
    if not picked:
        return None
    models.lib.use_map(name.lower())
    solids = Solids(tag, props, inverse, models)
    groups, hide, total = {}, set(), dict(wall=0, hidden=0, low=0, grown=0)
    kinds, collars, sinks, report = {}, set(), [], []
    for number, (path, label, place, turn) in enumerate(picked):
        R, stems, rule = models.crown(path)
        if not len(R):
            continue
        M = angles(*turn)
        W = R.copy()
        W[:, 2:5] = R[:, 2:5] @ M.T + place
        W[:, 5:8], W[:, 8:11] = R[:, 5:8] @ M.T, R[:, 8:11] @ M.T
        S = [(f @ M.T + place, h @ M.T + place) for f, h in stems]
        sink, found, wrong = feet(models, path, place, M, S, rule, solids)
        report.append(dict(model=path.split("/")[-1][:-4], at=np.round(place, 1).tolist(), sink_cm=round(sink * 2.54, 1),
                           stems=len(found), wrong=wrong))
        if sink:
            W[:, 4] -= sink
            S = [(f - [0, 0, sink], h - [0, 0, sink]) for f, h in S]
            sinks.append([label, shared.get(label, label), *np.round(ue(place[None])[0], 2).tolist(), round(sink * 2.54, 2)])
        total["grown"] += len(W)
        W, lost = cut(W, S, rule, solids)
        for k, v in lost.items():
            total[k] += v
        kinds.setdefault(path.split("/")[-1][:-4], []).append(len(W))
        if rule["hide"]:
            hide.update({label, shared.get(label, label)})
            if "foot_u" in rule:
                collars.update({label, shared.get(label, label)})
        if not len(W):
            continue
        rng = np.random.default_rng(zlib.crc32(b"%d" % number))
        species = SPECIES.index(rule["species"])
        tree = W[:, 1].astype(int)
        centre = np.zeros((len(W), 3))
        tone = np.zeros(len(W))
        for t in np.unique(tree):
            m = tree == t
            p = W[m, 2:5]
            centre[m] = [*p[:, :2].mean(0), np.percentile(p[:, 2], 25)]
            tone[m] = rng.uniform(-.5, .5)
        tone = np.clip(tone + rng.normal(0, .25, len(W)), -1, 1)
        flip = [1, -1, 1]
        q = quaternions(W[:, 5:8] * flip, W[:, 8:11] * flip)
        limb = W[:, 0] == crown.LIMB
        # The meshes are 1 m long; the limb is 1 cm thick.
        scale = np.repeat(W[:, 11:12] * .0254, 3, 1)
        scale[limb, 1:] = (W[limb, 12] * 2.54)[:, None]
        rows = np.c_[ue(W[:, 2:5]), q, scale, ue(centre), W[:, 13], tone, np.full(len(W), sink * 2.54)].astype("<f4")
        for shape in range(4):
            m = W[:, 0] == shape
            if m.any():
                groups.setdefault((species * 4 + shape, int(rule.get("far", 0) * 100)), []).append(rows[m])
        if rule.get("stem") and found:
            B = shoots(found, sink, rule, rng)
            kind = np.where(rng.random(len(B)) < .6, SPECIES.index("olive"), species) * 4 + B[:, 0].astype(int)
            q = quaternions(B[:, 5:8] * flip, B[:, 8:11] * flip)
            rows = np.c_[ue(B[:, 2:5]), q, np.repeat(B[:, 11:12] * .0254, 3, 1), ue(B[:, 2:5] - [0, 0, 10]), B[:, 13],
                         rng.uniform(-.6, .4, len(B)), np.zeros(len(B))].astype("<f4")
            for k in np.unique(kind):
                groups.setdefault((100 + int(k), 4500), []).append(rows[kind == k])
    blob = [b"TR02", struct.pack("<i", len(groups))]
    triangles = [0] * LODS
    for (kind, far), rows in sorted(groups.items()):
        rows = np.concatenate(rows)
        blob.append(struct.pack("<iii", kind, far, len(rows)) + rows.tobytes())
        for lod in range(LODS):
            f = crown.limb_mesh(lod)[2] if kind % 4 == 3 else crown.spray_mesh(kind % 4, lod)[2]
            triangles[lod] += len(f) * len(rows)
    blob = b"".join(blob)
    info = dict(map=name, trees=len(picked), hide=sorted(hide), instances=sum(len(r) for g in groups.values() for r in g),
                triangles=triangles, bytes=len(blob), cut=total,
                models={k: [len(v), int(np.mean(v))] for k, v in sorted(kinds.items())},
                foot=sorted(collars), sink=sinks)
    return blob, info, report


def maps(wanted):
    import maps as names
    models = Models()
    OUT.mkdir(parents=True, exist_ok=True)
    log = OUT / "feet.json"
    standing = json.loads(log.read_text()) if log.exists() else {}
    for name, tag in names.TAGS.items():
        name = name.upper()
        if wanted and name not in wanted or not (PRIVATE / name / "props.json").exists():
            continue
        start = time.time()
        made = map_rows(tag, name, models)
        if not made:
            for end in (".bin", ".json"):
                (OUT / (tag + end)).unlink(missing_ok=True)
            continue
        (OUT / (tag + ".bin")).write_bytes(made[0])
        (OUT / (tag + ".json")).write_text(json.dumps(made[1], indent=1) + "\n")
        standing[name] = made[2]
        log.write_text(json.dumps(standing, ensure_ascii=False, indent=0) + "\n")
        print("%-6s opuszczone=%d najwięcej=%.0f cm nieosadzone=%d" % (
            name, len(made[1]["sink"]), max([r["sink_cm"] for r in made[2]]), sum(bool(r["wrong"]) for r in made[2])))
        i = made[1]
        print("%-6s drzewa=%d instancje=%d trójkąty=%s ścięte=%s %.1fs" %
              (name, i["trees"], i["instances"], i["triangles"], i["cut"], time.time() - start), flush=True)


# --- assets -------------------------------------------------------------------

def write_glb(path, name, p, uv, faces):
    """One mesh in metres; UE gets back +x forward, +z up, y to the right."""
    import glb
    f = glb.File()
    f.j["meshes"][0]["name"] = name
    m = f.material(name, None)
    # The importer turns (x, y, z) of glTF into UE (x, z, y).
    f.part(p[:, [0, 2, 1]], uv, faces, m)
    f.save(path)


def assets():
    src = OUT / "src"
    src.mkdir(parents=True, exist_ok=True)
    for i, (name, spec) in enumerate(RULES["species"].items()):
        colour, normal = trees_atlas.atlas(spec, OUT / "cc0", 100 + i)
        colour.save(src / ("T_%s_D.png" % name), compress_level=4)
        normal.save(src / ("T_%s_N.png" % name), compress_level=4)
        print(name, colour.size, flush=True)
    for lod in range(LODS):
        for shape in range(crown.SPRAYS):
            write_glb(src / ("Spray%d_%d.glb" % (shape, lod)), "Spray%d_%d" % (shape, lod), *crown.spray_mesh(shape, lod))
        p, uv, f = crown.limb_mesh(lod)
        p = p * [1, .01, .01]
        write_glb(src / ("Limb_%d.glb" % lod), "Limb_%d" % lod, p, uv, f)


def listing():
    used = {}
    for file in sorted(PRIVATE.glob("L*/props.json")):
        if "Materials" in str(file):
            continue
        d = json.loads(file.read_text())
        inverse = {v: k for k, v in d["paths"].items()}
        for name, _, _ in d["inst"]:
            path = inverse[name]
            if VEGETATION.search(path):
                used.setdefault(path, {}).setdefault(file.parent.name, 0)
                used[path][file.parent.name] += 1
    for path, where in sorted(used.items(), key=lambda r: -sum(r[1].values())):
        rule = rule_for(path)
        what = rule["species"] if rule else "martwe" if re.search(RULES["dead"], path) else "bez zmian"
        print("%4d szt. %2d map  %-9s %s" % (sum(where.values()), len(where), what, path))


def standing():
    """What the last "maps" found under the trees: one line per tree left in the air."""
    count = lowered = bad = 0
    for name, rows in json.loads((OUT / "feet.json").read_text()).items():
        for r in rows:
            count, lowered, bad = count + 1, lowered + (r["sink_cm"] > 0), bad + bool(r["wrong"])
            if r["wrong"]:
                print("%-6s %-20s %-26s %s" % (name, r["model"], "%g %g %g" % tuple(r["at"]), r["wrong"]))
    print("drzewa=%d opuszczone=%d nieosadzone=%d" % (count, lowered, bad))


if __name__ == "__main__":
    step = sys.argv[1] if len(sys.argv) > 1 else ""
    if step == "assets":
        assets()
    elif step == "maps":
        maps([a.upper() for a in sys.argv[2:]])
    elif step == "list":
        listing()
    elif step == "feet":
        standing()
    else:
        raise SystemExit(__doc__)
