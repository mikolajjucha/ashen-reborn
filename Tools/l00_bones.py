"""L00Bones: real depth for the bone floors, piles and walls of L00.

Run from Private/ after ./ashen l00-materials. Reads L00Materials/*.glb and
the sandbox copy of the game, never changes a game file. Writes L00Bones/:
  Meshes.glb     displaced bone surfaces: one mesh per sector, and bone models
  Loose.glb      single bones and skulls of the game, smoothed
  masks/*.png    R height, G occlusion, B roughness, A bone share
  spec.json      material list, loose.json  instances of the single bones
"""
import argparse
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
from glb import File
from l00_look_mats import blur, height, image, read_glb, step

SRC = Path("L00Materials")
# Second pass (RB_BONES_FINE=0 in the game returns to the first, /Game/L00Bones):
# finer pictures, lower relief, small bone pieces and bones bedded in the ground.
OUT = Path("L00Bones2")
UNIT = .0254
ORIGIN = np.array([1408., 320., -416.])
# Terrain blends whose second texture is bones on soil. Both pictures share one
# layout; the one on dark soil separates bone from ground far better.
TERRAIN = ("generic_l00_blend_l00_brightpavebones", "generic_l00_blend_l00_soilbones")
KEY = "generic_l00_blend_l00_soilbones_B"
PILE = "M_generic_l00_l00_bones"
# Bone models: outward and inward depth in Source units, finest edge.
MODELS = {"models/props/archi/cr/l08_bonescatacomb02.mdl": (1.6, 1.8, 1.1),
          "models/props/archi/cr/l08_bonescatacomb06.mdl": (1.5, 1.4, 1.4),
          "models/props/archi/cr/l08_bonescatacomb07.mdl": (1.5, 1.4, 1.4)}


def norm(v):
    return np.linalg.norm(v, axis=-1)


def unit(v):
    return v / np.maximum(norm(v)[..., None], 1e-12)


def source(p):
    p = np.asarray(p, float) / UNIT
    return np.stack([p[..., 0], -p[..., 2], p[..., 1]], -1)


def metres(p):
    return np.asarray(p, float)[..., [0, 2, 1]] * [1, 1, -1] * UNIT


class Glb:
    def __init__(self, path):
        self.doc, self.bin = read_glb(path)

    def array(self, i):
        a = self.doc["accessors"][i]
        v = self.doc["bufferViews"][a["bufferView"]]
        kind = {5126: "<f4", 5125: "<u4", 5123: "<u2"}[a["componentType"]]
        width = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}[a["type"]]
        start = v.get("byteOffset", 0) + a.get("byteOffset", 0)
        return np.frombuffer(self.bin, kind, a["count"] * width, start).reshape(-1, width)

    def picture(self, name, which):
        m = next(m for m in self.doc["materials"] if m["name"] == name)
        t = m["normalTexture"] if which == "N" else m["pbrMetallicRoughness"]["baseColorTexture"]
        return image(self.doc, self.bin, t["index"]).convert("RGB")


# ---- heights -------------------------------------------------------------

def distance(inside, reach):
    """Euclidean distance to the outside, exact up to reach, periodic."""
    big = float(reach * reach)
    d = np.where(inside, big, 0.).astype("f")
    for axis in (1, 0):
        out = d.copy()
        for k in range(1, reach + 1):
            for s in (-k, k):
                np.minimum(out, np.roll(d, s, axis) + k * k, out=out)
        d = np.minimum(out, big)
    return np.sqrt(d)


def grow(a, r):
    out = a.copy()
    for axis in (0, 1):
        ref = out.copy()
        for k in range(1, r + 1):
            for s in (-k, k):
                np.maximum(out, np.roll(ref, s, axis), out=out)
    return out


def terrain_height(diffuse, normal):
    """Rounded bones from their outline, not from brightness.

    A bone is where the picture is warm or pale over an area, so moss, grit
    and lit soil stay flat. Its profile follows the distance to the outline.
    """
    rgb = np.asarray(diffuse, float) / 255
    lum = rgb @ [.299, .587, .114]
    warm = rgb[..., 0] - rgb[..., 2]
    score = 1.0 * blur(lum, 2.2) + 2.2 * np.clip(blur(warm, 2.2), -.02, .2)
    base = blur(score, 90)
    share = score - .55 * base
    inside = share > .215
    # Opening with a disc: grit and thin highlights are not bones.
    r = 6
    core = distance(inside, r + 2) >= r - .5
    inside &= distance(~core, r + 3) <= r + 1.5
    d = distance(inside, 48) / 8   # 8 texels are one Source unit
    # The distance has creases along its axes. Wide shapes get a wider blur.
    wide = np.clip(blur(d, 7) - 1., 0, 1)
    dome = blur(np.clip(d, 0, 6) ** .58, .8) * (1 - wide) + blur(np.clip(d, 0, 6) ** .58, 3) * wide * (d > 0)
    # Embossing of the game's own normal map: sockets, joints, broken ends.
    z = height(np.asarray(normal, float) / 255)
    z = blur(z, 1.2) - blur(z, 14)
    z = np.tanh(z / (2.2 * z.std()))
    h = .66 * dome + .38 * z * (d > 0) + .16 * z * (d == 0)
    h = blur(h, .7)
    return h.astype("f"), blur(inside.astype(float), 1.5)


def packed_height(normal, sigma):
    """Surface made only of bones: integrate the game's normal map."""
    z = height(np.asarray(normal, float) / 255)
    z = blur(z, .4) - blur(z, sigma)
    z /= z.std()
    return np.tanh(z / 1.7).astype("f")


def detail(name, diffuse, normal, scale, grit):
    """The same picture at scale x: grain of the game's soil, shaded gaps.

    Colours stay: brightness is only multiplied around one.
    """
    def larger(im):
        pad = 8
        a = np.asarray(im.convert("RGB"))
        a = np.pad(a, ((pad, pad), (pad, pad), (0, 0)), mode="wrap")
        big = Image.fromarray(a).resize((a.shape[1] * scale, a.shape[0] * scale), Image.LANCZOS)
        p = pad * scale
        return np.asarray(big, float)[p:-p, p:-p] / 255

    d = larger(diffuse)
    H, W = d.shape[:2]
    d += .15 * (d - np.dstack([blur(d[..., c], .8 * scale) for c in range(3)]))
    lum = d @ [.299, .587, .114]
    local = (lum - blur(lum, 4. * scale)) / max(lum.std(), 1e-3)
    fine = np.asarray(grit.convert("L"), float) / 255
    # The soil repeats several times over one bone picture: real grain up close.
    fine = np.tile(fine, (H // fine.shape[0] + 1, W // fine.shape[1] + 1))[:H, :W]
    fine = (fine - blur(fine, 3)) / max(fine.std(), 1e-3)
    d *= (np.clip(1 + .085 * local, .74, 1.1) * np.clip(1 + .055 * fine, .88, 1.12))[..., None]
    Image.fromarray(np.uint8(np.clip(d, 0, 1) * 255 + .5)).save(OUT / "tex" / (name + "_D.png"))
    n = larger(normal) * 2 - 1
    relief = blur(lum, .7 * scale) * 2.2 + blur(fine, .6) * .12
    gy, gx = np.gradient(relief)
    n[..., 0] = n[..., 0] * 1.25 - gx * 2.4
    n[..., 1] = n[..., 1] * 1.25 - gy * 2.4
    n /= np.maximum(np.linalg.norm(n, axis=-1, keepdims=True), 1e-6)
    Image.fromarray(np.uint8(np.clip(n * .5 + .5, 0, 1) * 255 + .5)).save(OUT / "tex" / (name + "_N.png"))


def write_mask(name, h, low, high, share, texel):
    """Occlusion compares a point with its surroundings at three sizes."""
    occ = np.zeros(h.shape)
    for s in (.5, 1.2, 3.0):
        occ += np.clip((blur(h, s / texel) - h) / (.45 * s + .25), 0, 1)
    occ = np.clip(1 - .62 * occ, 0, 1)
    rough = np.clip(.95 - .05 * share + .05 * (1 - occ), 0, 1)
    out = np.stack([np.clip((h - low) / (high - low), 0, 1), occ, rough, np.clip(share, 0, 1)], -1)
    Image.fromarray(np.uint8(out * 255 + .5), "RGBA").save(OUT / "masks" / (name + "_H.png"))


def sample(h, uv):
    u, v = (np.asarray(uv, float) * h.shape[::-1] - .5).T
    x, y = np.floor(u).astype(int), np.floor(v).astype(int)
    a, b = (u - x), (v - y)
    H, W = h.shape
    at = lambda i, j: h[(y + j) % H, (x + i) % W]
    return (1 - b) * ((1 - a) * at(0, 0) + a * at(1, 0)) + b * ((1 - a) * at(0, 1) + a * at(1, 1))


def blend(weight, bone):
    """Same average as Source's plain mix, but bones stay whole near the edge."""
    return np.clip(weight + 1.6 * (bone - .3) * weight * (1 - weight) * 2, 0, 1)


# Share of the first relief height of the bone models.
RELIEF = .7


# ---- meshes --------------------------------------------------------------

def weld(p):
    _, ids = np.unique(np.round(p * 256).astype(np.int64), axis=0, return_inverse=True)
    return ids.ravel()


def edge_keys(ids, faces):
    a, b = ids[faces], ids[np.roll(faces, -1, 1)]
    return np.minimum(a, b) * (int(ids.max()) + 1) + np.maximum(a, b)


def split(v, group, faces, tags, want):
    """Halve every edge that want() selects. Both sides decide alike."""
    for _ in range(12):
        ids = weld(v[:, :3])
        key = edge_keys(ids, faces)
        uniq, first, inv = np.unique(key, return_index=True, return_inverse=True)
        inv = inv.ravel()
        a, b = faces, np.roll(faces, -1, 1)
        pick = want(v, group, a.ravel(), b.ravel())
        chosen = np.zeros(len(uniq), bool)
        np.logical_or.at(chosen, inv, pick)
        mask = chosen[inv].reshape(-1, 3)
        if not mask.any():
            return v, group, faces, tags
        # One new vertex per pair of corners, so UV seams stay split.
        n = len(v)
        lo, hi = np.minimum(a, b)[mask], np.maximum(a, b)[mask]
        pair, back = np.unique(lo.astype(np.int64) * n + hi, return_inverse=True)
        i, j = pair // n, pair % n
        mid = np.zeros_like(faces)
        mid[mask] = n + back.ravel()
        v = np.vstack((v, (v[i] + v[j]) * .5))
        group = np.concatenate((group, group[i]))
        count = mask.sum(1)
        out, out_tags = [faces[count == 0]], [tags[count == 0]]
        for k in (1, 2, 3):
            idx = np.flatnonzero(count == k)
            if not len(idx):
                continue
            start = mask[idx].argmax(1) if k == 1 else (mask[idx].argmin(1) + 1) % 3
            rot = (start[:, None] + np.arange(3)) % 3
            x, y, z = faces[idx[:, None], rot].T
            d, e, f = mid[idx[:, None], rot].T
            if k == 1:
                rows = [(x, d, z), (d, y, z)]
            elif k == 2:
                use = norm(v[x, :3] - v[e, :3]) < norm(v[d, :3] - v[z, :3])
                rows = [(d, y, e), (x, d, np.where(use, e, z)), (np.where(use, x, d), e, z)]
            else:
                rows = [(x, d, f), (d, y, e), (f, e, z), (d, e, f)]
            out += [np.column_stack(r) for r in rows]
            out_tags += [tags[idx]] * len(rows)
        faces, tags = np.vstack(out), np.concatenate(out_tags)
    return v, group, faces, tags


def smooth_normals(p, ids, faces):
    n = np.zeros((ids.max() + 1, 3))
    area = np.cross(p[faces[:, 1]] - p[faces[:, 0]], p[faces[:, 2]] - p[faces[:, 0]])
    for c in range(3):
        np.add.at(n, ids[faces[:, c]], area)
    return unit(n)[ids]


def segments_near(points, a, b, reach):
    """Distance of points to a set of segments, clipped at reach."""
    out = np.full(len(points), float(reach))
    cell = max(reach, 8.)
    size = np.array([1 << 40, 1 << 20, 1])
    keys = (np.floor(points / cell).astype(np.int64) + (1 << 18)) @ size
    order = np.argsort(keys, kind="stable")
    cells, start = np.unique(keys[order], return_index=True)
    grid = dict(zip(cells.tolist(), zip(start.tolist(), np.append(start[1:], len(keys)).tolist())))
    for s, e in zip(a, b):
        lo = np.floor((np.minimum(s, e) - reach) / cell).astype(int) + (1 << 18)
        hi = np.floor((np.maximum(s, e) + reach) / cell).astype(int) + (1 << 18)
        spans = [grid[k] for k in ((x << 40) + (y << 20) + z for x in range(lo[0], hi[0] + 1)
                                   for y in range(lo[1], hi[1] + 1) for z in range(lo[2], hi[2] + 1)) if k in grid]
        if not spans:
            continue
        ids = np.concatenate([order[x:y] for x, y in spans])
        d = e - s
        t = np.clip((points[ids] - s) @ d / max(d @ d, 1e-9), 0, 1)
        out[ids] = np.minimum(out[ids], norm(points[ids] - s - t[:, None] * d))
    return out


def tjoints(v, group, faces, tags):
    """Split edges at vertices of a neighbouring terrain grid."""
    while True:
        cloud = np.unique(np.round(v[:, :3] * 256) / 256, axis=0)
        ids = weld(v[:, :3])
        key = edge_keys(ids, faces)
        uniq, inv, cnt = np.unique(key, return_inverse=True, return_counts=True)
        lone = cnt[inv.ravel()].reshape(-1, 3) == 1
        done, extra, extra_tags, drop = 0, [], [], []
        verts, groups = [], []
        for f in np.flatnonzero(lone.any(1)):
            for k in np.flatnonzero(lone[f]):
                i, j, l = faces[f, k], faces[f, (k + 1) % 3], faces[f, (k + 2) % 3]
                s, e = v[i, :3], v[j, :3]
                d = e - s
                near = cloud[((cloud > np.minimum(s, e) - .05) & (cloud < np.maximum(s, e) + .05)).all(1)]
                t = (near - s) @ d / max(d @ d, 1e-9)
                ok = (t > .002) & (t < .998) & (norm(near - s - t[:, None] * d) < .03)
                ok &= (norm(near - s) > .1) & (norm(near - e) > .1)
                if not ok.any():
                    continue
                m = np.argmin(np.where(ok, abs(t - .5), 9))
                row = v[i] + t[m] * (v[j] - v[i])
                row[:3] = near[m]
                h = len(v) + len(verts)
                verts.append(row)
                groups.append(group[i])
                extra += [(i, h, l), (h, j, l)]
                extra_tags += [tags[f]] * 2
                drop.append(f)
                done += 1
                break
        if not done:
            return v, group, faces, tags
        keep = np.ones(len(faces), bool)
        keep[drop] = False
        v = np.vstack((v, verts))
        group = np.concatenate((group, groups))
        faces = np.vstack((faces[keep], extra))
        tags = np.concatenate((tags[keep], extra_tags))


def boundary(v, faces):
    ids = weld(v[:, :3])
    key = edge_keys(ids, faces).ravel()
    _, first, cnt = np.unique(key, return_index=True, return_counts=True)
    e = first[cnt == 1]
    a, b = faces.ravel(), np.roll(faces, -1, 1).ravel()
    return v[a[e], :3], v[b[e], :3]


def coarse_fade(d, width):
    t = np.clip(d / width, 0, 1)
    return t * t * (3 - 2 * t)


def floors(world):
    """All bone floors as one surface: no seam between sectors or grids.

    Columns: position, uv, colour. Tags number the (mesh, primitive) pairs.
    """
    V, G, F, T, where = [], [], [], [], []
    count = 0
    for mi, mesh in enumerate(world.doc["meshes"]):
        for pi, part in enumerate(mesh["primitives"]):
            name = world.doc["materials"][part["material"]]["name"][2:]
            if name not in TERRAIN and "M_" + name != PILE:
                continue
            a = part["attributes"]
            v = np.column_stack((source(world.array(a["POSITION"])), world.array(a["TEXCOORD_0"]),
                                 world.array(a["COLOR_0"]))).astype(float)
            v[:, :3] = np.round(v[:, :3] * 256) / 256
            f = world.array(part["indices"]).reshape(-1, 3).astype(np.int64)
            V.append(v)
            G.append(np.full(len(v), 1 if "M_" + name == PILE else 0))
            F.append(f + count)
            T.append(np.full(len(f), len(where)))
            where.append((mi, pi))
            count += len(v)
    v, g, f, t = np.vstack(V), np.concatenate(G), np.vstack(F), np.concatenate(T)
    v, g, f, t = tjoints(v, g, f, t)
    area = norm(np.cross(v[f[:, 1], :3] - v[f[:, 0], :3], v[f[:, 2], :3] - v[f[:, 0], :3]))
    f, t = f[area > 1e-4], t[area > 1e-4]
    return (v, f, g, t), boundary(v, f), where


def terrain(base, edge, heights, fine, contact):
    """Displace the floors; contact holds the segments of the loose bones."""
    v, f, g, t = base
    # How much the height changes around a texel, for every edge length.
    rough = {}
    for key, h in enumerate(heights):
        levels = []
        for r in (4, 8, 16, 32, 64):
            r = max(1, int(r * h.shape[0] / 2048)) if key == 0 else max(1, r // 3)
            levels.append(grow(h, r) + grow(-h, r))
        rough[key] = levels

    def want(v, g, a, b):
        length = norm(v[a, :3] - v[b, :3])
        pick = length > 24
        rest = np.flatnonzero(~pick & (length > fine))
        a, b, length = a[rest], b[rest], length[rest]
        mid = (v[a, :5] + v[b, :5]) * .5
        level = np.clip(np.ceil(np.log2(length)), 0, 4).astype(int)
        change = np.zeros(len(a))
        for key, levels in rough.items():
            for l in range(5):
                s = np.flatnonzero((g[a] == key) & (level == l))
                size = np.array(levels[l].shape[::-1])
                x, y = (np.floor(mid[s, 3:5] * size).astype(int) % size).T
                change[s] = levels[l][y, x]
        weight = np.where(g[a] == 1, 1, np.maximum(v[a, 8], v[b, 8]))
        fold = change * weight > np.where(length < 3, .85, .42)
        # The dark rim under a loose bone needs vertices as well.
        flat = np.flatnonzero(~fold & (length > 2.6))
        near = segments_near(mid[flat, :3], *contact, 16.) < 3.5 + length[flat] * .5
        fold[flat[near]] = True
        pick[rest[fold]] = True
        return pick

    v, g, f, t = split(v, g, f, t, want)
    ids = weld(v[:, :3])
    n = smooth_normals(v[:, :3], ids, f)
    h = np.where(g == 0, sample(heights[0], v[:, 3:5]), sample(heights[1], v[:, 3:5]))
    w = np.where(g == 0, blend(v[:, 8], sample(heights[2], v[:, 3:5])), 1)
    fade = coarse_fade(segments_near(v[:, :3], *edge, 6.), 5.)
    lift = np.where(n[:, 2] < -.2, .5, 1.) * h * w * fade
    lift = np.clip(lift, -1.0, 2.6)
    # One height per point, whatever UV or sector its copies come from.
    lift = (np.bincount(ids, lift) / np.bincount(ids))[ids]
    p = v[:, :3] + n * lift[:, None]
    normals = smooth_normals(p, ids, f)
    rim = np.clip(segments_near(p, *contact, 6.) / 5., 0, 1)
    v[:, 5] = .38 + .62 * rim ** .8
    print("terrain", len(f), "triangles, lift", lift.min().round(2), lift.max().round(2), flush=True)
    return dict(p=p, n=normals, v=v, f=f, t=t)


def add_part(out, p, n, uv, color, faces, material):
    good, inv = np.unique(faces.ravel(), return_inverse=True)
    attr = dict(POSITION=out.array(metres(p[good])), NORMAL=out.array(metres(n[good]) / UNIT),
                TEXCOORD_0=out.array(uv[good]))
    if color is not None:
        attr["COLOR_0"] = out.array(color[good])
    out.j["meshes"][-1]["primitives"].append(
        dict(attributes=attr, indices=out.array(inv.ravel(), True), material=material))


def new_file():
    f = File()
    f.j.update(meshes=[], nodes=[])
    f.j["scenes"][0]["nodes"] = []
    return f


def new_mesh(f, name):
    i = len(f.j["meshes"])
    f.j["meshes"].append(dict(name=name, primitives=[]))
    f.j["nodes"].append(dict(name=name, mesh=i))
    f.j["scenes"][0]["nodes"].append(i)


def slot(out, seen, name):
    if name not in seen:
        seen[name] = len(out.j["materials"])
        out.j["materials"].append(dict(name=name, doubleSided=True))
    return seen[name]


def model_surface(glb, mesh, h, limits):
    """A closed bone model: fine edges, relief along the smooth normal."""
    high, low, fine = limits
    part, = mesh["primitives"]
    a = part["attributes"]
    v = np.column_stack((source(glb.array(a["POSITION"])), glb.array(a["TEXCOORD_0"]))).astype(float)
    f = glb.array(part["indices"]).reshape(-1, 3).astype(np.int64)
    edge = boundary(v, f)
    v, _, f, _ = split(v, np.zeros(len(v), int), f, np.zeros(len(f), int),
                       lambda v, g, a, b: norm(v[a, :3] - v[b, :3]) > fine)
    ids = weld(v[:, :3])
    n = smooth_normals(v[:, :3], ids, f)
    r = sample(h, v[:, 3:5])
    # Ribs and skulls modelled by the game are separate islands. They already
    # have a shape: round their folds and leave the relief to the ground.
    island = np.arange(ids.max() + 1)
    while True:
        least = np.minimum.reduce([island[ids[f[:, c]]] for c in range(3)])
        new = island.copy()
        for c in range(3):
            np.minimum.at(new, ids[f[:, c]], least)
        if (new == island).all():
            break
        island = new[new]
    size = np.bincount(island[ids[f[:, 0]]], minlength=len(island))
    ground = (size == size.max())[island][ids]
    lift = np.where(ground, 1, .12) * np.where(r > 0, high, low) * r * coarse_fade(segments_near(v[:, :3], *edge, 5.), 3.) * RELIEF
    lift = (np.bincount(ids, lift) / np.bincount(ids))[ids]
    # Round the hard folds of the low-poly skulls a little as well.
    p = v[:, :3] + n * lift[:, None]
    count = np.maximum(1, np.bincount(ids[f].ravel(), minlength=ids.max() + 1))
    fixed = segments_near(v[:, :3], *edge, 5.) < .01
    for _ in range(5):
        centre = p[f].mean(1)
        mean = np.column_stack([np.bincount(ids[f].ravel(), np.repeat(c, 3), minlength=len(count)) for c in centre.T])
        mean = (mean / count[:, None])[ids]
        p = np.where((fixed | ground)[:, None], p, p + .6 * (mean - p))
    return p, smooth_normals(p, ids, f), v[:, 3:5], f


# ---- loose bones ---------------------------------------------------------

LOOSE = dict(Skull="crane", Femur="femurd", Tibia="tibiad", Radius="radiusd", Humerus="humerusd",
             PieceA="piece01", PieceB="piece02")


def loose_meshes(out):
    from actors import original
    from mesh import bake
    from model import data
    shapes = {}
    made = {}
    for name, stem in LOOSE.items():
        _, _, a, parts, dirs = data("models/props/debris/skeleton/cr_skel_%s.mdl" % stem)
        label, faces = parts[0]
        if label not in made:
            made[label] = bake(out, "Bones_" + label, *original(label, dirs), n=1024, exact=True)
        v = np.column_stack((a[:, 4:7], a[:, 10:12])).astype(float)
        keep, inv = np.unique(faces.ravel(), return_inverse=True)
        v, f = v[keep], inv.reshape(-1, 3)
        # Two rounds of edge halving with a pull towards the curved surface.
        for _ in range(2):
            ids = weld(v[:, :3])
            n = smooth_normals(v[:, :3], ids, f)
            old = len(v)
            pairs = {}
            v, _, f, _ = split_once(v, n, f, pairs)
        ids = weld(v[:, :3])
        n = smooth_normals(v[:, :3], ids, f)
        centre = (v[:, :3].min(0) + v[:, :3].max(0)) / 2
        v[:, :3] -= centre
        new_mesh(out, "Bone_" + name)
        add_part(out, v[:, :3], n, v[:, 3:5], None, f, made[label])
        shapes[name] = v[:, :3].max(0) - v[:, :3].min(0)
        print("loose", name, len(f), shapes[name].round(1), flush=True)
    return shapes


def split_once(v, n, faces, _):
    """Halve all edges; midpoints move onto the curve given by the normals."""
    a, b = faces, np.roll(faces, -1, 1)
    size = len(v)
    lo, hi = np.minimum(a, b).ravel(), np.maximum(a, b).ravel()
    pair, back = np.unique(lo.astype(np.int64) * size + hi, return_inverse=True)
    i, j = pair // size, pair % size
    mid = (v[i] + v[j]) * .5
    d = v[j, :3] - v[i, :3]
    bow = ((d * n[i]).sum(1)[:, None] * n[i] - (d * n[j]).sum(1)[:, None] * n[j]) * -.125
    soft = np.clip((n[i] * n[j]).sum(1), 0, 1)[:, None]
    mid[:, :3] += bow * soft
    m = size + back.reshape(-1, 3)
    x, y, z = faces.T
    d, e, f = m.T
    faces = np.vstack([np.column_stack(r) for r in ((x, d, f), (d, y, e), (f, e, z), (d, e, f))])
    return np.vstack((v, mid)), None, faces, None


def entity_boxes():
    """Things the player uses or that move: keep loose bones away from them."""
    boxes = []
    for row in json.loads(Path("L00Entities/entities.json").read_text())["slots"]:
        lo, hi, p = (np.array(row[k], float) for k in ("mins", "maxs", "pos"))
        corners = np.array([[x, y, z] for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])])
        corners = corners @ turn_matrix(row["angles"])
        lo, hi = corners.min(0), corners.max(0)
        boxes.append((p + lo - 10, p + hi + 10))
    from mesh import lump
    import re
    for text in re.findall(r"\{[^{}]*\}", lump(0).decode("latin1")):
        e = dict(re.findall(r'"([^"]+)"\s*"([^"]*)"', text))
        kind = e.get("classname", "")
        if not kind.startswith(("item_", "weapon_", "npc_", "info_player", "prop_", "func_button", "info_npc")):
            continue
        try:
            p = np.array([float(x) for x in e["origin"].split()])
        except (KeyError, ValueError):
            continue
        r = 26. if kind.startswith(("item_", "weapon_", "prop_")) else 20.
        boxes.append((p - [r, r, 40], p + [r, r, 24]))
    return boxes


def rotation(normal, yaw, pitch, roll):
    """Rows: the bone's own axes in the world, lying on the surface."""
    side = unit(np.cross(normal, [np.sin(yaw), np.cos(yaw), .01]))
    ahead = np.cross(side, normal)
    c, s = np.cos(pitch), np.sin(pitch)
    x, z = ahead * c + normal * s, normal * c - ahead * s
    c, s = np.cos(roll), np.sin(roll)
    return np.stack([x, side * c + z * s, z * c - side * s])


def scatter(base, edge, placed, shapes, density, heights, seed=20261231):
    """Skulls and bones: dense on piles and beside walls, sparse on the way."""
    rng = np.random.default_rng(seed)
    boxes = entity_boxes()
    lo, hi = np.array([b[0] for b in boxes]), np.array([b[1] for b in boxes])
    rows = []

    def drop(P, N, W, near, pile, small=False):
        for p, n, w, d in zip(P, N, W, near):
            if ((p > lo) & (p < hi)).all(1).any():
                continue
            slope = n[2] < .93
            quiet = pile or slope or d < 40
            if not small and not quiet and rng.random() > .38:
                continue
            kinds = ("Skull", "Femur", "Tibia", "Radius", "Humerus", "PieceA", "PieceB")
            odds = (.24, .16, .16, .16, .12, .08, .08) if quiet else (0, .10, .14, .26, .14, .18, .18)
            if small:
                odds = (.03, .12, .12, .16, .09, .24, .24)
            name = rng.choice(kinds, p=odds)
            scale = rng.uniform(.34, .6) if small else rng.uniform(.86, 1.08)
            size = shapes[name] * scale
            if name == "Skull":
                R = rotation(n, rng.uniform(0, 2 * np.pi), rng.normal(0, .5), rng.normal(0, .8))
                # Sunk to the cheek bones: a cap above the ground, never a ball.
                rest = size[2] * rng.uniform(-.16, .02)
            else:
                tilt = rng.normal(0, .05 if quiet else .02)
                R = rotation(n, rng.uniform(0, 2 * np.pi), tilt, rng.uniform(0, 2 * np.pi))
                thick = min(size[1], size[2])
                rest = thick * (rng.uniform(-.1, .2) if quiet and not small else rng.uniform(-.2, .06))
            rows.append((name, p + n * rest, R, scale))

    v, f, g, _ = base
    tri = v[f, :3]
    c = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    area = norm(c) / 2
    normal = unit(c)
    up = normal[:, 2] > .3
    prob = np.where(up, area, 0)
    k = rng.poisson(prob.sum() / density)
    pick = rng.choice(len(f), k, p=prob / prob.sum())
    a, b = rng.random((2, k, 1))
    flip = (a + b > 1)
    a, b = np.where(flip, 1 - a, a), np.where(flip, 1 - b, b)
    q = v[f[pick]]
    q = q[:, 0] + a * (q[:, 1] - q[:, 0]) + b * (q[:, 2] - q[:, 0])
    weight = np.where(g[f[pick, 0]] == 1, 1, q[:, 8])
    d = segments_near(q[:, :3], *edge, 48.)
    ok = (rng.random(k) < weight ** 1.5) & (d > 5)

    def raised(q, group, weight, d):
        """The same lift as terrain(), so nothing floats or drowns."""
        ground, pile_h, share = heights
        h = np.where(group == 0, sample(ground, q[:, 3:5]), sample(pile_h, q[:, 3:5]))
        w = np.where(group == 0, blend(q[:, 8], sample(share, q[:, 3:5])), 1)
        return np.clip(h * w * coarse_fade(d, 5.), -1.0, 2.6)

    lift = raised(q, g[f[pick, 0]], weight, d)
    drop((q[:, :3] + normal[pick] * lift[:, None])[ok] + ORIGIN, normal[pick][ok], weight[ok], d[ok], False)
    # Small pieces, only where the picture itself shows bones.
    k2 = rng.poisson(prob.sum() / 180.)
    pick2 = rng.choice(len(f), k2, p=prob / prob.sum())
    a, b = rng.random((2, k2, 1))
    flip = a + b > 1
    a, b = np.where(flip, 1 - a, a), np.where(flip, 1 - b, b)
    s = v[f[pick2]]
    s = s[:, 0] + a * (s[:, 1] - s[:, 0]) + b * (s[:, 2] - s[:, 0])
    w2 = np.where(g[f[pick2, 0]] == 1, 1, s[:, 8])
    d2 = segments_near(s[:, :3], *edge, 48.)
    there = np.where(g[f[pick2, 0]] == 1, 1, blend(s[:, 8], sample(heights[2], s[:, 3:5])))
    ok2 = (there > .55) & (d2 > 3) & (rng.random(k2) < w2)
    lift2 = raised(s, g[f[pick2, 0]], w2, d2)
    drop((s[:, :3] + normal[pick2] * lift2[:, None])[ok2] + ORIGIN, normal[pick2][ok2], w2[ok2], d2[ok2], False, True)
    floor = len(rows)
    for (mv, mf), at, turn, (nv, relief, limits) in placed:
        p = mv[:, :3] @ turn + at
        tri = p[mf]
        c = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
        up = np.where(unit(c)[:, 2] > .55, norm(c) / 2, 0)
        k = rng.poisson(up.sum() / (density * .24))
        pick = rng.choice(len(mf), k, p=up / up.sum())
        a, b = rng.random((2, k, 1))
        flip = a + b > 1
        a, b = np.where(flip, 1 - a, a), np.where(flip, 1 - b, b)
        q = tri[pick]
        q = q[:, 0] + a * (q[:, 1] - q[:, 0]) + b * (q[:, 2] - q[:, 0])
        r = sample(relief, nv[pick].mean(1))
        q = q + unit(c)[pick] * (np.where(r > 0, limits[0], limits[1]) * r * RELIEF)[:, None]
        drop(q, unit(unit(c)[pick] + [0, 0, 1.]), np.ones(k), np.zeros(k), True)
        for chips in (rng.poisson(up.sum() / 80.),):
            pick = rng.choice(len(mf), chips, p=up / up.sum())
            a, b = rng.random((2, chips, 1))
            flip = a + b > 1
            a, b = np.where(flip, 1 - a, a), np.where(flip, 1 - b, b)
            q = tri[pick]
            q = q[:, 0] + a * (q[:, 1] - q[:, 0]) + b * (q[:, 2] - q[:, 0])
            r = sample(relief, nv[pick].mean(1))
            q = q + unit(c)[pick] * (np.where(r > 0, limits[0], limits[1]) * r * RELIEF)[:, None]
            drop(q, unit(unit(c)[pick] + [0, 0, 1.]), np.ones(chips), np.zeros(chips), True, True)
    print("instances", floor, "on floors,", len(rows) - floor, "on piles", flush=True)
    return rows


def turn_matrix(angles):
    """Source QAngle as rows for row vectors."""
    p, y, r = np.radians(angles)
    sp, cp, sy, cy, sr, cr = np.sin(p), np.cos(p), np.sin(y), np.cos(y), np.sin(r), np.cos(r)
    return np.array([[cp * cy, cp * sy, -sp],
                     [sr * sp * cy - cr * sy, sr * sp * sy + cr * cy, sr * cp],
                     [cr * sp * cy + sr * sy, cr * sp * sy - sr * cy, cr * cp]])


def save_instances(rows):
    """Unreal: centimetres, Y mirrored. Matrix rows are the bone's axes."""
    flip = np.array([1., -1., 1.])
    table = {}
    for name, p, R, scale in rows:
        q = (p - ORIGIN) * flip * 2.54
        M = R * flip * flip[:, None]
        table.setdefault("Bone_" + name, []).append(
            [round(float(x), 3) for x in q] + [round(float(x), 5) for x in M.ravel()] + [round(float(scale), 3)])
    (OUT / "loose.json").write_text(json.dumps(table))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--fine", type=float, default=1.8, help="shortest split edge on floors, Source units")
    parser.add_argument("--density", type=float, default=520., help="square units per loose bone")
    parser.add_argument("--heights", action="store_true", help="only the masks")
    args = parser.parse_args()
    (OUT / "masks").mkdir(parents=True, exist_ok=True)
    (OUT / "tex").mkdir(exist_ok=True)
    world, second, details = (Glb(SRC / (n + ".glb")) for n in ("L00Stone", "L00Blend", "Details"))
    props = json.loads((SRC / "props.json").read_text())
    ground, share = terrain_height(second.picture("M_" + KEY, "D"), second.picture("M_" + KEY, "N"))
    pile = packed_height(world.picture(PILE, "N"), 20)
    write_mask("Terrain", ground, 0, 3.2, share, 1 / 8)
    write_mask("Pile", pile * 1.4, -1.4, 1.4, np.ones(pile.shape), 93 / 512)
    from mesh import vmt_pair
    grit = vmt_pair("generic/l08/l08_soil")[0]
    for name in TERRAIN:
        key = "M_" + name + "_B"
        side = second.picture(key, "D")
        detail(name, side, second.picture(key, "N"), 2048 // side.width * (2 if side.width <= 1024 else 1), grit)
    detail(PILE[2:], world.picture(PILE, "D"), world.picture(PILE, "N"), 4, grit)
    spec = dict(terrain=[n for n in TERRAIN], pile=PILE[2:], models=[])
    relief = {}
    for path in MODELS:
        mesh = next(m for m in details.doc["meshes"] if m["name"] == props["paths"][path])
        name = details.doc["materials"][mesh["primitives"][0]["material"]]["name"]
        if name not in relief:
            nm = details.picture(name, "N")
            relief[name] = packed_height(nm, nm.width / 20)
            write_mask(name[2:], relief[name] * 1.6, -1.6, 1.6, np.ones(relief[name].shape), 124 / nm.width)
            spec["models"].append(name[2:])
            x = details.picture(name, "D")
            detail(name[2:], x, nm, 2, grit)
    if args.heights:
        return
    base, edge, where = floors(world)
    loose = new_file()
    shapes = loose_meshes(loose)
    loose.save(OUT / "Loose.glb")
    surfaces = {}
    for path in MODELS:
        mesh = next(m for m in details.doc["meshes"] if m["name"] == props["paths"][path])
        a = mesh["primitives"][0]
        face = details.array(a["indices"]).reshape(-1, 3).astype(np.int64)
        label = details.doc["materials"][a["material"]]["name"]
        surfaces[path] = (source(details.array(a["attributes"]["POSITION"])), face,
                          (details.array(a["attributes"]["TEXCOORD_0"]).astype(float)[face], relief[label], MODELS[path]))
    names = {props["paths"][p]: p for p in MODELS if not p.endswith("02.mdl")}
    placed = [(surfaces[names[k]][:2], np.array(p), turn_matrix(r), surfaces[names[k]][2]) for k, p, r in props["inst"] if k in names]
    rows = scatter(base, edge, placed, shapes, args.density, (ground, 1.4 * pile * .75, share))
    save_instances(rows)
    contact = np.array([[p - R[0] * reach, p + R[0] * reach] for name, p, R, scale in rows if scale > .7
                        for reach in [max(0., shapes[name].max() * scale * .5 - 1.2) * (name != "PieceA")]])
    contact = (contact - ORIGIN).transpose(1, 0, 2)

    # The floors and each model are independent, so they run side by side.
    with ProcessPoolExecutor(4) as pool:
        ground_job = pool.submit(terrain, base, edge, (ground, 1.4 * pile * .75, share), args.fine, contact)
        jobs = []
        for path, limits in MODELS.items():
            mesh = next(m for m in details.doc["meshes"] if m["name"] == props["paths"][path])
            name = details.doc["materials"][mesh["primitives"][0]["material"]]["name"]
            jobs.append((mesh["name"], name, pool.submit(model_surface, details, mesh, relief[name], limits)))
        made = ground_job.result()
        models = [(key, name, job.result()) for key, name, job in jobs]
    out, seen = new_file(), {}
    touched = sorted({mi for mi, _ in where})
    for mi in touched:
        mesh = world.doc["meshes"][mi]
        new_mesh(out, "L00Stone" if mesh["name"] == "Sector000" else mesh["name"])
        for pi, part in enumerate(mesh["primitives"]):
            if (mi, pi) in where:
                use = made["f"][made["t"] == where.index((mi, pi))]
                name = world.doc["materials"][part["material"]]["name"]
                add_part(out, made["p"], made["n"], made["v"][:, 3:5], made["v"][:, 5:9], use, slot(out, seen, name))
    for key, name, (p, n, uv, f) in models:
        new_mesh(out, key)
        add_part(out, p, n, uv, None, f, slot(out, seen, name))
        print(key, len(f), "triangles", flush=True)
    out.save(OUT / "Meshes.glb")
    spec["meshes"] = [m["name"] for m in out.j["meshes"]]
    (OUT / "spec.json").write_text(json.dumps(spec, indent=1))
    print("l00-bones exported", len(spec["meshes"]), "meshes", flush=True)


if __name__ == "__main__":
    main()
