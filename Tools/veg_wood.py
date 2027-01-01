#!/usr/bin/env python3
"""Krzewy, młode brzozy, byliny, paprocie, kamyki i gałązki: Private/Veg/{wood.png,wood.json,meshes/*}.

Drugi atlas 2048x2048 tego samego materiału (M_Veg, parametr Atlas). Części Poly Haven CC0
(Tools/veg_fetch.py); kamień ma kształt zmierzony na skanie, a gałązki, pnie i liście brzozy
rysuje ten skrypt. Kolor względny jak w Tools/veg_meshes.py: barwę daje "paint" z veg.json.
Użycie: python3 -I Tools/veg_wood.py
"""
import json, math, sys
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
import veg_meshes as V

SRC, OUT = V.SRC, V.OUT


def read(name):
    """Parts of a glTF with the turn of their node: {node: (p, n, uv, f)}, cm, Z up, foot at 0."""
    d = SRC / name
    j = json.loads((d / f"{name}.gltf").read_text())
    blob = (d / f"{name}.bin").read_bytes()
    kinds, wide = {5123: "<u2", 5125: "<u4", 5126: "<f4"}, {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}

    def get(i):
        a = j["accessors"][i]
        v = j["bufferViews"][a["bufferView"]]
        n = wide[a["type"]]
        return np.frombuffer(blob, kinds[a["componentType"]], a["count"] * n, v.get("byteOffset", 0) + a.get("byteOffset", 0)).reshape(-1, n)
    out = {}
    for node in j["nodes"]:
        prim = j["meshes"][node["mesh"]]["primitives"][0]
        t = prim["attributes"]
        x, y, z, w = node.get("rotation", (0, 0, 0, 1))
        turn = np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                         [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                         [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])
        p = (get(t["POSITION"]) @ turn.T)[:, [0, 2, 1]] * [100, -100, 100]
        n = (get(t["NORMAL"]) @ turn.T)[:, [0, 2, 1]] * [1, -1, 1]
        out[node["name"]] = (p, n, get(t["TEXCOORD_0"]).astype(float), get(prim["indices"]).reshape(-1, 3).astype(int))
    return out


def pieces(p, f):
    """Number of the connected piece (leaf, stem) of every face."""
    _, weld = np.unique(np.round(p * 50).astype(int), axis=0, return_inverse=True)
    g = weld.reshape(-1)[f]
    label = np.arange(g.max() + 1)
    while True:
        low = label[g].min(1)
        new = label.copy()
        for i in range(3):
            np.minimum.at(new, g[:, i], low)
        new = new[new]
        if (new == label).all():
            return label[g[:, 0]]
        label = new


def plant(part, rect, height, keep=1., seed=3, stem=60):
    """keep < 1 drops whole leaves for a farther level and widens the rest; stems stay."""
    p, n, uv, f = part
    foot = np.percentile(p[:, 2], .5)
    p = (p - [0, 0, foot]) * (height / (p[:, 2].max() - foot))
    who = pieces(p, f)
    ids, inverse, count = np.unique(who, return_inverse=True, return_counts=True)
    inverse = inverse.reshape(-1)
    lucky = np.random.default_rng(seed).random(len(ids)) < keep
    stays = lucky | (count > stem)
    P, N, U, F, at = [], [], [], [], 0
    for i in np.where(stays)[0]:
        g = f[inverse == i]
        used, h = np.unique(g, return_inverse=True)
        q = p[used]
        if count[i] <= stem and keep < 1:
            q = q.mean(0) + (q - q.mean(0)) * min(keep ** -.5, 1.9)
        P.append(q); N.append(n[used]); U.append(uv[used]); F.append(h.reshape(-1, 3) + at)
        at += len(used)
    p, n, uv, f = np.concatenate(P), np.concatenate(N), np.concatenate(U), np.concatenate(F)
    u0, v0, u1, v1 = rect
    uv = np.column_stack([u0 + uv[:, 0] % 1.0001 * (u1 - u0), v0 + uv[:, 1] % 1.0001 * (v1 - v0)])
    # Soft crown: normals lean out of the middle of the plant and up.
    out = p - [0, 0, height * .35]
    out = out / np.maximum(np.linalg.norm(out, axis=1), 1)[:, None]
    n = np.where((n * out).sum(1)[:, None] < 0, -n, n) * .5 + out * .8 + [0, 0, .35]
    m = V.Mesh()
    phase = (np.sin(np.round(p[:, 0] / 25) * 12.9 + np.round(p[:, 1] / 25) * 78.2) * 43758.5) % 1
    m.add(p - [0, 0, 1.5], n, uv, np.column_stack([np.clip(p[:, 2] / height, 0, 1), phase]), f)
    return m


def sphere(level):
    t = (1 + 5 ** .5) / 2
    p = [(-1, t, 0), (1, t, 0), (-1, -t, 0), (1, -t, 0), (0, -1, t), (0, 1, t), (0, -1, -t), (0, 1, -t), (t, 0, -1), (t, 0, 1), (-t, 0, -1), (-t, 0, 1)]
    f = [(0, 11, 5), (0, 5, 1), (0, 1, 7), (0, 7, 10), (0, 10, 11), (1, 5, 9), (5, 11, 4), (11, 10, 2), (10, 7, 6), (7, 1, 8),
         (3, 9, 4), (3, 4, 2), (3, 2, 6), (3, 6, 8), (3, 8, 9), (4, 9, 5), (2, 4, 11), (6, 2, 10), (8, 6, 7), (9, 8, 1)]
    p = [np.array(q) / np.linalg.norm(q) for q in p]
    for _ in range(level):
        known, g = {}, []

        def mid(a, b):
            key = (min(a, b), max(a, b))
            if key not in known:
                q = p[a] + p[b]
                known[key] = len(p); p.append(q / np.linalg.norm(q))
            return known[key]
        for a, b, c in f:
            x, y, z = mid(a, b), mid(b, c), mid(c, a)
            g += [(a, x, z), (b, y, x), (c, z, y), (x, y, z)]
        f = g
    return np.array(p), np.array(f)


def stones(seed, shapes, rects, count, radius, size, level):
    """A few pebbles, each with the outline of a scanned rock, sunk by a third."""
    m = V.Mesh()
    d, f = sphere(level)
    for i in range(count):
        rand = np.random.default_rng((seed, i))
        src = shapes[int(rand.integers(len(shapes)))]
        q = src - (src.max(0) + src.min(0)) / 2
        length = np.linalg.norm(q, axis=1)
        far = np.array([length[np.argsort(-(q @ k) / np.maximum(length, 1e-6))[:12]].mean() for k in d])
        p = d * far[:, None]
        a = rand.random() * 2 * math.pi
        c, s = math.cos(a), math.sin(a)
        p = p @ np.array([[c, s, 0], [-s, c, 0], [0, 0, 1]])
        big = size * (1 if i == 0 else rand.uniform(.3, .65))
        p = p * big / np.ptp(p[:, :2], axis=0).max() * [1, 1, 1.7]
        r, turn = (0 if i == 0 else radius * rand.uniform(.35, 1)), rand.random() * 2 * math.pi
        top = p[:, 2].max()
        p = p + [r * math.cos(turn), r * math.sin(turn), top * .35]
        n = np.zeros_like(p)
        g = np.cross(p[f[:, 1]] - p[f[:, 0]], p[f[:, 2]] - p[f[:, 0]])
        for k in range(3):
            np.add.at(n, f[:, k], g)
        n *= np.sign((n * d).sum(1).mean()) or 1
        n /= np.maximum(np.linalg.norm(n, axis=1), 1e-6)[:, None]
        reach = np.arccos(np.clip(d[:, 2], -1, 1)) / math.pi
        flat = d[:, :2] / np.maximum(np.linalg.norm(d[:, :2], axis=1), 1e-6)[:, None] * reach[:, None] * .7
        u0, v0, u1, v1 = rects[int(rand.integers(len(rects)))]
        uv = np.column_stack([u0 + (.5 + np.clip(flat[:, 0], -.48, .48)) * (u1 - u0), v0 + (.5 + np.clip(flat[:, 1], -.48, .48)) * (v1 - v0)])
        keep = (p[f][:, :, 2] > -2).any(1)
        m.add(np.maximum(p, [-1e9, -1e9, -4]), n, uv, [(np.clip(z / max(top, 1), 0, 1), 0) for z in p[:, 2]], f[keep])
    return m


def rod(m, points, widths, rect, sides, grown, phase):
    """A bent stick along points."""
    points = np.array(points, float)
    along = np.gradient(points, axis=0)
    along /= np.maximum(np.linalg.norm(along, axis=1), 1e-6)[:, None]
    a = np.cross(along, [.31, .2, .93]); a /= np.maximum(np.linalg.norm(a, axis=1), 1e-6)[:, None]
    b = np.cross(along, a)
    u0, v0, u1, v1 = rect
    P, N, U, H = [], [], [], []
    for i, q in enumerate(points):
        for s in range(sides + 1):
            t = 2 * math.pi * s / sides
            n = a[i] * math.cos(t) + b[i] * math.sin(t)
            P.append(q + n * widths[i] / 2); N.append(n + [0, 0, .2])
            U.append((u0 + (u1 - u0) * s / sides, v1 + (v0 - v1) * i / (len(points) - 1))); H.append((min(max(q[2], 0) / grown, 1), phase))
    F = []
    for i in range(len(points) - 1):
        for s in range(sides):
            k = i * (sides + 1) + s
            F += [(k, k + 1, k + sides + 2), (k, k + sides + 2, k + sides + 1)]
    m.add(P, N, U, H, F)


def twigs(seed, rect, count, radius, length, keep=1., sides=3, steps=4):
    m = V.Mesh()
    for i in range(count):
        rand = np.random.default_rng((seed, i))
        r, turn, yaw = radius * math.sqrt(rand.random()), rand.random() * 2 * math.pi, rand.random() * 2 * math.pi
        size, thick = length * rand.uniform(.45, 1.1), rand.uniform(.8, 1.9)
        q = np.array([r * math.cos(turn), r * math.sin(turn), thick * .3])
        rows = [q.copy()]
        for s in range(steps):
            yaw += rand.normal(0, .28)
            q = q + [math.cos(yaw) * size / steps, math.sin(yaw) * size / steps, rand.uniform(-.2, 1.3)]
            rows.append(q.copy())
        if i >= round(count * keep):
            continue
        rod(m, rows, np.linspace(thick, thick * .4, steps + 1), rect, sides, 30, rand.random())
        if sides > 2:
            fork = rows[steps // 2]
            side = yaw + rand.choice([-1, 1]) * rand.uniform(.5, 1)
            rod(m, [fork, fork + np.array([math.cos(side), math.sin(side), .12]) * size * .32], [thick * .55, thick * .25], rect, 3, 30, .5)
    return m


def sprig(seed, size=256):
    """Nine birch leaves on a thin stalk, hanging from the top of the picture."""
    rand = np.random.default_rng((5, seed))
    rgb, al = np.zeros((size, size, 3)), np.zeros((size, size))
    x = size / 2 + np.cumsum(rand.normal(0, .25, size))
    for y in range(4, int(size * .8)):
        k = int(x[y])
        rgb[y, k - 1:k + 2] = .5 * V.MEAN; al[y, k - 1:k + 2] = 1
    for i in range(11):
        col, a = V.leaf_picture(200 + seed * 20 + i, 64)
        big = int(rand.uniform(74, 100))
        side = (-1) ** i
        turn = math.degrees(side * rand.uniform(.4, 1.2)) if i < 10 else 0
        layer = np.dstack([np.clip(V.srgb(col), 0, 1), a])[::-1]          # foot of the leaf on top
        im = Image.fromarray((layer * 255).astype(np.uint8), "RGBA").resize((big, big), Image.LANCZOS)
        full = Image.new("RGBA", (big * 2, big * 2)); full.paste(im, (big // 2, big))
        full = full.rotate(turn, Image.BICUBIC)
        y = int(size * (.04 + .066 * i))
        px, py = int(x[y]) - big, y - big
        v = np.asarray(full).astype(float) / 255
        y0, x0 = max(py, 0), max(px, 0)
        y1, x1 = min(py + big * 2, size), min(px + big * 2, size)
        w = v[y0 - py:y1 - py, x0 - px:x1 - px]
        over = w[..., 3] > .5
        rgb[y0:y1, x0:x1][over] = V.linear(w[..., :3][over]) * rand.uniform(.75, 1.2)
        al[y0:y1, x0:x1][over] = 1
    al[[0, -1]] = 0; al[:, [0, -1]] = 0
    return V.relative(rgb, al, 1.), al


def birch(seed, bark, sprigs, height, keep=1.):
    """A young birch: thin stem, rising branches, hanging sprigs."""
    rand = np.random.default_rng(seed)
    m = V.Mesh()
    lean = rand.normal(0, .05, 2)
    stem = [np.array([lean[0] * z + 5 * math.sin(z / 70 + seed), lean[1] * z + 4 * math.sin(z / 55 + 2 * seed), z - 4]) for z in np.linspace(0, height, 7)]
    rod(m, stem, np.linspace(3.4, .7, 7), bark, 5 if keep == 1 else 3, height, .5)
    at = lambda z: np.array([np.interp(z, [q[2] for q in stem], [q[i] for q in stem]) for i in range(3)])
    number = 0
    for b in range(17):
        t = (b + .5) / 17
        z = height * (.2 + .78 * t)
        yaw = b * 2.4 + rand.normal(0, .3)
        size = height * .34 * (1 - .68 * t) * rand.uniform(.75, 1.15)
        root = at(z)
        out = np.array([math.cos(yaw), math.sin(yaw), 0])
        rows = [root, root + out * size * .5 + [0, 0, size * .38], root + out * size + [0, 0, size * .55]]
        if keep == 1:
            rod(m, rows, [1., .6, .3], bark, 3, height, t)
        for s in range(12):
            k = rand.uniform(.25, 1.02)
            q = rows[0] + (rows[2] - rows[0]) * k + [0, 0, size * .1 * math.sin(k * math.pi)]
            a = rand.random() * 2 * math.pi
            wide, long = rand.uniform(15, 23), rand.uniform(16, 25)
            tilt = rand.uniform(.25, 1.1)
            lucky, rect = rand.random() < keep, sprigs[int(rand.integers(len(sprigs)))]
            number += 1
            if not lucky:
                continue
            wide, long = wide * min(keep ** -.5, 1.8), long * min(keep ** -.5, 1.8)
            side = np.array([math.cos(a), math.sin(a), 0])
            drop = np.array([-math.sin(a) * math.sin(tilt), math.cos(a) * math.sin(tilt), -math.cos(tilt)])
            u0, v0, u1, v1 = rect
            P = [q - side * wide / 2, q + side * wide / 2, q + side * wide / 2 + drop * long, q - side * wide / 2 + drop * long]
            soft = q - at(height * .55); soft = soft / max(np.linalg.norm(soft), 1) + [0, 0, .6]
            m.add(P, [soft] * 4, [(u0, v0), (u1, v0), (u1, v1), (u0, v1)], [(min(max(w[2], 0) / height, 1), number * .37 % 1) for w in P], [(0, 1, 2), (0, 2, 3)])
    return m


def thicket(seed, bark, sprigs, height, radius, count, keep=1.):
    """A dense bush: stems from one root, sprigs over an uneven dome and some inside."""
    rand = np.random.default_rng(seed)
    m = V.Mesh()
    lumps = [(rand.random() * 2 * math.pi, rand.uniform(.55, 1.25)) for _ in range(6)]
    for i in range(9):
        a = i * 2.4 + rand.normal(0, .3)
        k = rand.uniform(.35, .85)
        end = np.array([math.cos(a) * radius * k, math.sin(a) * radius * k, height * rand.uniform(.7, 1.02) * (1 - .3 * k * k)])
        if keep == 1 or i % 2:
            rod(m, [[0, 0, -4], end * [.35, .35, .5], end], [1.8, 1.2, .4], bark, 3, height, .5)
    for i in range(count):
        a, up = rand.random() * 2 * math.pi, rand.random() ** .8
        grow = max((g * (.75 + .25 * math.cos(a - c)) for c, g in lumps))
        deep = 1 if i % 4 else rand.uniform(.45, .8)
        flat = math.cos(up * math.pi / 2) ** .5          # a round crown, not a cone
        q = np.array([math.cos(a) * radius * flat * grow * deep, math.sin(a) * radius * flat * grow * deep, height * (.08 + .84 * math.sin(up * math.pi / 2)) * min(grow, 1.05) * (.5 + .5 * deep)])
        turn, long, wide = a + math.pi / 2 + rand.normal(0, .6), rand.uniform(17, 28), rand.uniform(17, 26)
        # A few shoots leave the crown, so that no bush is a ball.
        q = q * (rand.uniform(1.1, 1.3) if i % 9 == 0 else 1)
        rise, lucky, rect = rand.uniform(-.5, 1.1), rand.random() < keep, sprigs[int(rand.integers(len(sprigs)))]
        if not lucky:
            continue
        long, wide = long * min(keep ** -.5, 1.7), wide * min(keep ** -.5, 1.7)
        side = np.array([math.cos(turn), math.sin(turn), rand.normal(0, .25)])
        # Every third sprig sticks out; the others lie on the dome and close it.
        rise = rise if i % 3 == 0 else rise + 1.05
        out = np.array([math.cos(a) * math.cos(rise), math.sin(a) * math.cos(rise), math.sin(rise)])
        u0, v0, u1, v1 = rect
        foot = q - out * long * .5
        P = [foot - side * wide / 2, foot + side * wide / 2, foot + side * wide / 2 + out * long, foot - side * wide / 2 + out * long]
        P = [np.array([w[0], w[1], max(w[2], 1)]) for w in P]
        soft = q / [radius, radius, height] * [1, 1, .8] + [0, 0, .35] + rand.normal(0, .35, 3)
        m.add(P, [soft] * 4, [(u0, v0), (u1, v0), (u1, v1), (u0, v1)], [(min(w[2] / height, 1) * (.45 + .55 * deep ** 2), i * .37 % 1) for w in P], [(0, 1, 2), (0, 2, 3)])
    return m


def boards(rects, half, high):
    """Far level of shrubs and saplings: upright crossed pictures."""
    m = V.Mesh()
    for i in range(3):
        yaw = math.pi / 3 * i + .3
        side = np.array([math.cos(yaw), math.sin(yaw), 0])
        u0, v0, u1, v1 = rects[i % len(rects)]
        P = [side * -half, side * half, side * half + [0, 0, high], side * -half + [0, 0, high]]
        m.add(P, [side * e * .5 + [0, 0, .8] for e in (-1, 1, 1, -1)], [(u0, v1), (u1, v1), (u1, v0), (u0, v0)],
              [(0, i / 3), (0, i / 3), (1, i / 3), (1, i / 3)], [(0, 1, 2), (0, 2, 3)])
    return m


def main():
    atlas = V.Atlas()
    shade = {}

    def sheet(name, x, y, size, chroma, mask=True):
        rgb = V.linear(np.asarray(Image.open(SRC / name / f"{name}_diff_1k.jpg").convert("RGB").resize((size, size), Image.LANCZOS)).astype(np.float32) / 255)
        a = np.asarray(Image.open(SRC / name / f"{name}_alpha_1k.png").convert("L").resize((size, size), Image.LANCZOS)).astype(np.float32) / 255 if mask else np.ones((size, size), np.float32)
        shade[name] = rgb[a > .5].mean(0).round(4).tolist()
        return atlas.put(x, y, V.relative(rgb, a, chroma), a)
    herb = sheet("shrub_03", 1024, 0, 512, .5)
    fern = sheet("fern_02", 1536, 0, 512, .4)

    def patch(name, box, x, y, w, h):
        rgb = Image.open(SRC / name / f"{name}_diff_1k.jpg").convert("RGB").crop(box).resize((w, h), Image.LANCZOS)
        rgb = V.linear(np.asarray(rgb).astype(np.float32) / 255)
        return atlas.put(x, y, V.relative(rgb, np.ones((h, w)), .6), np.ones((h, w), np.float32))
    rock = [patch("rock_09", (30, 360, 290, 960), 1024, 512, 256, 256), patch("rock_07", (340, 590, 555, 890), 1280, 512, 256, 256),
            patch("rock_moss_set_01", (534, 445, 650, 635), 1536, 512, 256, 256)]
    bark = patch("dry_branches_medium_01", (380, 40, 480, 620), 1792, 512, 64, 512)
    sprigs = []
    for i in range(6):
        rgb, a = sprig(i)
        sprigs.append(atlas.put(256 * (i % 3), 256 * (i // 3), rgb * (.78, 1., 1.24)[i % 3], a))

    herbs, ferns = read("shrub_03"), read("fern_02")
    shapes = [read(n)[k][0] for n, k in (("rock_07", "rock_07"), ("rock_09", "rock_09_LOD0"), ("rock_moss_set_01", "rock_moss_set_01_rock03"), ("rock_moss_set_01", "rock_moss_set_01_rock05"))]
    kinds = {}
    for i, (h, r, n) in enumerate(((122, 66, 400), (90, 62, 330), (62, 56, 250))):
        kinds["bush_" + "abc"[i]] = dict(pixels=256, levels=[thicket(41 + i, bark, sprigs, h, r, n), thicket(41 + i, bark, sprigs, h, r, n, .4)])
    for k, h in (("a", 52), ("b", 44)):
        kinds["herb_" + k] = dict(pixels=128, levels=[plant(herbs["shrub_03_" + k], herb, h, .8), plant(herbs["shrub_03_" + k], herb, h, .4)])
    for k, name, h in (("c", "a", 30), ("d", "d", 27)):
        kinds["herb_" + k] = dict(pixels=128, levels=[plant(ferns["fern_02_" + name], fern, h, stem=1000), plant(ferns["fern_02_" + name], fern, h, .6, stem=0)])
    for i, h in enumerate((285, 230)):
        kinds["sapling_" + "ab"[i]] = dict(pixels=256, levels=[birch(21 + i, bark, sprigs, h), birch(21 + i, bark, sprigs, h, .45)])
    for i, (n, r, s) in enumerate(((1, 0, 16), (4, 17, 12), (7, 26, 9))):
        kinds["stone_" + "abc"[i]] = dict(levels=[stones(61 + i, shapes, rock, n, r, s, l) for l in ((2, 1, 0) if n == 1 else (1, 1, 0))])
    for i, (n, r, l) in enumerate(((6, 34, 38), (9, 45, 26))):
        kinds["twig_" + "ab"[i]] = dict(levels=[twigs(81 + i, bark, n, r, l), twigs(81 + i, bark, n, r, l, 1, 3, 2), twigs(81 + i, bark, n, r, l, .5, 2, 1)])

    folder = OUT / "meshes"
    folder.mkdir(parents=True, exist_ok=True)
    table, x, y = {}, 0, 1024
    for name, kind in kinds.items():
        p = kind["levels"][0].arrays()[0]
        if "pixels" in kind:
            size = kind["pixels"]
            half, high = float(np.abs(p[:, :2]).max()) * 1.02, float(p[:, 2].max()) * 1.01
            rects = []
            for view in range(2):
                if x + size > V.SIZE:
                    x, y = 0, y + 256
                col, al = V.picture(kind["levels"][0], atlas, view * math.pi / 2 + .3, half, high, size)
                rects.append(atlas.put(x, y, col, al)); x += size
            kind["levels"].append(boards(rects, half, high))
        for i, m in enumerate(kind["levels"]):
            V.glb(folder / f"SM_{name}_L{i}.glb", m, f"SM_{name}_L{i}")
        table[name] = dict(height=round(float(p[:, 2].max()), 1), radius=round(float(np.linalg.norm(p[:, :2], axis=1).max()), 1),
                           triangles=[len(m.f) for m in kind["levels"]], atlas="wood")
        print(name, table[name], flush=True)
    Image.fromarray((np.dstack([V.srgb(atlas.rgb), atlas.a]) * 255 + .5).astype(np.uint8), "RGBA").save(OUT / "wood.png")
    (OUT / "wood.json").write_text(json.dumps(dict(mean=V.MEAN, source_colour=shade, kinds=table), indent=1) + "\n")


if __name__ == "__main__":
    main()
