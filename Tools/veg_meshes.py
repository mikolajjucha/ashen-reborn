#!/usr/bin/env python3
"""Kępki, podszyt i chwasty z części CC0: Private/Veg/{atlas.png,noise.png,meshes/*.glb,meshes.json}.

Atlas 2048x2048 (wszystkie klasy, jeden materiał): u góry wyprostowane źdźbła i kłosy
ambientCG oraz obrazki gotowych kępek dla dalekiego poziomu, u dołu pokrzywa i szczaw
Poly Haven; wąska kolumna z liśćmi brzozy rysuje ten skrypt. Kolor jest względny: średnia każdej części to 0,25 (liniowo), a barwę daje
odcień podłoża z Tools/veg.py. UV1 = (wysokość 0..1, faza wiatru).
Użycie: python3 -I Tools/veg_meshes.py
"""
import json, math, struct
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
SRC, OUT = ROOT / "Private/Veg/src", ROOT / "Private/Veg"
SIZE, MEAN = 2048, .25


def linear(v):
    return np.where(v <= .04045, v / 12.92, ((v + .055) / 1.055) ** 2.4)


def srgb(v):
    v = np.clip(v, 0, 1)
    return np.where(v <= .0031308, v * 12.92, 1.055 * v ** (1 / 2.4) - .055)


def load(name, colour, mask):
    c = np.asarray(Image.open(SRC / name / colour).convert("RGB")).astype(np.float32) / 255
    a = np.asarray(Image.open(SRC / name / mask).convert("L").resize(c.shape[1::-1])).astype(np.float32) / 255
    return linear(c), a


def relative(rgb, a, chroma):
    """Colour divided by its own mean; chroma keeps that share of the hue changes."""
    w = (a > .5)[..., None]
    mean = (rgb * w).sum((0, 1)) / max(w.sum(), 1)
    rel = rgb / mean
    grey = rel.mean(-1, keepdims=True)
    rel = grey + (rel - grey) * chroma
    rel = np.clip(rel, .25, 3)
    rel /= (rel * w).sum((0, 1)) / max(w.sum(), 1)
    return rel * MEAN


def bleed(rgb, a):
    """Colour under the transparent texels, so that small mips keep it."""
    w = (a > .4).astype(np.float32)
    acc, weight = rgb * w[..., None], w
    levels = [(acc, weight)]
    while min(levels[-1][1].shape) > 1:
        c, v = levels[-1]
        h, k = v.shape[0] // 2 * 2, v.shape[1] // 2 * 2
        f = lambda x: (x[0:h:2, 0:k:2] + x[1:h:2, 0:k:2] + x[0:h:2, 1:k:2] + x[1:h:2, 1:k:2])
        levels.append((f(c), f(v)))
    out = np.zeros(3) + MEAN
    fill = None
    for c, v in reversed(levels):
        if fill is None:
            fill = np.broadcast_to(out, c.shape).copy()
        else:
            fill = np.repeat(np.repeat(fill, 2, 0), 2, 1)
            pad = [(0, max(0, c.shape[i] - fill.shape[i])) for i in (0, 1)] + [(0, 0)]
            fill = np.pad(fill, pad, "edge")[:c.shape[0], :c.shape[1]]
        fill = np.where(v[..., None] > 0, c / np.maximum(v, 1e-6)[..., None], fill)
    return np.where(w[..., None] > 0, rgb, fill)


def parts(a, least=4000):
    """Boxes of the separate objects of an atlas (columns and rows of gaps)."""
    small = a[::8, ::8] > .3
    label = np.zeros(small.shape, int)
    boxes, n = [], 0
    for y, x in zip(*np.where(small)):
        if label[y, x]:
            continue
        n += 1
        stack = [(y, x)]
        label[y, x] = n
        cells = []
        while stack:
            j, i = stack.pop()
            cells.append((j, i))
            for dj in (-2, -1, 0, 1, 2):
                for di in (-1, 0, 1):
                    q, r = j + dj, i + di
                    if 0 <= q < small.shape[0] and 0 <= r < small.shape[1] and small[q, r] and not label[q, r]:
                        label[q, r] = n
                        stack.append((q, r))
        c = np.array(cells)
        if len(c) * 64 >= least:
            boxes.append((c[:, 0].min() * 8, c[:, 0].max() * 8 + 8, c[:, 1].min() * 8, c[:, 1].max() * 8 + 8))
    return sorted(boxes, key=lambda b: (b[0] // 512, b[2]))


def strip(rgb, a, box, width, height, straight):
    """One blade as an upright strip (top = tip); straight removes its bend."""
    y0, y1, x0, x1 = box
    y0, y1 = max(0, y0 - 4), min(a.shape[0], y1 + 4)
    x0, x1 = max(0, x0 - 4), min(a.shape[1], x1 + 4)
    c, m = rgb[y0:y1, x0:x1], a[y0:y1, x0:x1]
    rows = np.where((m > .4).sum(1) > 0)[0]
    c, m = c[rows[0]:rows[-1] + 1], m[rows[0]:rows[-1] + 1]
    xs = np.arange(m.shape[1])
    middle = (m * xs).sum(1) / np.maximum(m.sum(1), 1e-3)
    k = np.ones(31) / 31
    middle = np.convolve(np.pad(middle, 15, "edge"), k, "valid")
    if not straight:
        middle[:] = m.shape[1] / 2
        half = m.shape[1] / 2 + 2
    else:
        half = max(4, np.percentile((m > .4).sum(1), 97) / 2 * 1.15)
    ys = np.linspace(0, m.shape[0] - 1, height)
    grid = np.linspace(-half, half, width)
    yy = np.clip(ys.round().astype(int), 0, m.shape[0] - 1)
    step = max(1, int(round(m.shape[0] / height)))
    rgb_out, a_out = np.zeros((height, width, 3)), np.zeros((height, width))
    total = 0
    for s in range(step):
        q = np.clip(yy + s - step // 2, 0, m.shape[0] - 1)
        xx = (middle[q][:, None] + grid[None])
        xi = np.clip(xx.round().astype(int), 0, m.shape[1] - 1)
        inside = (xx >= 0) & (xx < m.shape[1])
        al = np.where(inside, m[q][np.arange(height)[:, None], xi], 0)
        rgb_out += c[q][np.arange(height)[:, None], xi] * al[..., None]
        a_out += al
        total += 1
    rgb_out /= np.maximum(a_out, 1e-4)[..., None]
    a_out /= total
    a_out[:2] = 0
    a_out[:, [0, -1]] = 0
    return rgb_out, a_out


class Atlas:
    def __init__(self):
        self.rgb = np.full((SIZE, SIZE, 3), MEAN, np.float32)
        self.a = np.zeros((SIZE, SIZE), np.float32)

    def put(self, x, y, rgb, a):
        h, w = a.shape
        self.rgb[y:y + h, x:x + w] = bleed(rgb, a)
        self.a[y:y + h, x:x + w] = a
        return (x / SIZE, y / SIZE, (x + w) / SIZE, (y + h) / SIZE)

    def sample(self, uv):
        x = np.clip((uv[:, 0] * SIZE).astype(int), 0, SIZE - 1)
        y = np.clip((uv[:, 1] * SIZE).astype(int), 0, SIZE - 1)
        return self.rgb[y, x], self.a[y, x]


class Mesh:
    """Triangles in cm, Z up."""

    def __init__(self):
        self.p, self.n, self.uv, self.h, self.f = [], [], [], [], []

    def add(self, p, n, uv, h, f):
        at = len(self.p)
        self.p += list(p); self.n += list(n); self.uv += list(uv); self.h += list(h)
        self.f += [[at + i for i in t] for t in f]

    def arrays(self):
        n = np.array(self.n, np.float32)
        return (np.array(self.p, np.float32), n / np.maximum(np.linalg.norm(n, axis=1), 1e-6)[:, None],
                np.array(self.uv, np.float32), np.array(self.h, np.float32), np.array(self.f, int))


def blade(mesh, rand, rect, base, yaw, length, width, lean, bend, segments, top, twist=0.):
    """A bent strip: leaves the ground at `lean` from the vertical and droops by `bend`."""
    out = np.array([math.cos(yaw), math.sin(yaw), 0.])
    a = yaw + math.pi / 2 + twist
    side = np.array([math.cos(a), math.sin(a), 0.])
    u0, v0, u1, v1 = rect
    if rand.random() < .5:
        u0, u1 = u1, u0
    p, at = np.array([base[0], base[1], -1.5]), lean
    phase = rand.random()
    P, N, UV, H = [], [], [], []
    for s in range(segments + 1):
        t = s / segments
        w = width / 2
        for e, u in ((-1, u0), (1, u1)):
            P.append(p + side * w * e)
            # Soft normals: up, a little outwards, a little round across the blade.
            N.append(np.array([0, 0, 1.]) + out * .55 + side * .45 * e)
            UV.append((u, v1 + (v0 - v1) * t))
            H.append((min(max(p[2], 0) / top, 1), phase))
        at = lean + bend * (t + 1 / segments / 2) ** 1.5
        p = p + (out * math.sin(at) + np.array([0, 0, math.cos(at)])) * length / segments
    F = []
    for s in range(segments):
        i = 2 * s
        F += [(i, i + 1, i + 3), (i, i + 3, i + 2)]
    mesh.add(P, N, UV, H, F)


def tuft(seed, blades, heads, count, radius, height, lean, bend, width, segments, plumes=0, keep=1., wide=1.):
    """keep < 1 drops blades for a farther level and widens the rest."""
    rand = np.random.default_rng(seed)
    m = Mesh()
    rows = []
    for i in range(count):
        r = radius * math.sqrt(rand.random())
        turn = rand.random() * 2 * math.pi
        rows.append(dict(r=r, turn=turn, yaw=turn + rand.normal(0, .7), length=height * rand.uniform(.5, 1.05) * (1 - .25 * r / radius),
                         lean=lean * (.25 + .9 * r / radius) * rand.uniform(.6, 1.3), bend=bend * rand.uniform(.5, 1.4),
                         twist=rand.normal(0, .5), width=width * rand.uniform(.75, 1.25), rect=int(rand.integers(len(blades))), order=rand.random()))
    for index, row in enumerate(rows):
        if row["order"] > keep:
            continue
        rand = np.random.default_rng((seed, index))   # the same blade in every level
        b = (row["r"] * math.cos(row["turn"]), row["r"] * math.sin(row["turn"]))
        blade(m, rand, blades[row["rect"]], b, row["yaw"], row["length"], row["width"] * wide, row["lean"], row["bend"], segments, height, row["twist"])
    for i in range(plumes):
        rand = np.random.default_rng((seed, 1000 + i))
        turn = rand.random() * 2 * math.pi
        r = radius * .5 * rand.random()
        k = int(rand.integers(len(heads)))
        rect, aspect = heads[k]
        length = height * rand.uniform(1.0, 1.3)
        if i >= max(1, round(plumes * min(1, keep * 1.6))):
            continue
        blade(m, rand, rect, (r * math.cos(turn), r * math.sin(turn)), turn, length, length * aspect, .12 * rand.random(), .35 * rand.random(),
              max(2, segments - 1), height * 1.3, rand.random() * 3)
    return m


def gltf(name):
    d = SRC / name
    j = json.loads((d / f"{name}.gltf").read_text())
    blob = (d / f"{name}.bin").read_bytes()
    kinds = {5123: "<u2", 5125: "<u4", 5126: "<f4"}
    wide = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}

    def read(i):
        a = j["accessors"][i]
        v = j["bufferViews"][a["bufferView"]]
        n = wide[a["type"]]
        return np.frombuffer(blob, kinds[a["componentType"]], a["count"] * n, v.get("byteOffset", 0) + a.get("byteOffset", 0)).reshape(-1, n)
    out = {}
    for node in j["nodes"]:
        prim = j["meshes"][node["mesh"]]["primitives"][0]
        t = prim["attributes"]
        p = read(t["POSITION"])[:, [0, 2, 1]] * [100, -100, 100]
        n = read(t["NORMAL"])[:, [0, 2, 1]] * [1, -1, 1]
        out[node["name"]] = (p, n, read(t["TEXCOORD_0"]), read(prim["indices"]).reshape(-1, 3).astype(int))
    return out


def cluster(p, n, uv, f, cell):
    """Vertex clustering per island of the texture: fewer triangles, same outline."""
    key = np.column_stack([np.round(p / cell), np.round(uv * 24)]).astype(int)
    _, first, inverse = np.unique(key, axis=0, return_index=True, return_inverse=True)
    inverse = inverse.reshape(-1)
    count = np.bincount(inverse).astype(float)[:, None]
    mean = lambda v: np.column_stack([np.bincount(inverse, v[:, i]) for i in range(v.shape[1])]) / count
    g = inverse[f]
    g = g[(g[:, 0] != g[:, 1]) & (g[:, 1] != g[:, 2]) & (g[:, 0] != g[:, 2])]
    g = g[np.unique(np.sort(g, 1), axis=0, return_index=True)[1]]
    return mean(p), mean(n), mean(uv), g


def weed(part, rect, cell, seed, height):
    p, n, uv, f = part
    scale = height / p[:, 2].max()
    p = p * scale
    if cell:
        p, n, uv, f = cluster(p, n, uv, f, cell)
    used, f2 = np.unique(f, return_inverse=True)
    f = f2.reshape(-1, 3)
    p, n, uv = p[used], n[used], uv[used]
    u0, v0, u1, v1 = rect
    uv = np.column_stack([u0 + uv[:, 0] % 1.0001 * (u1 - u0), v0 + uv[:, 1] % 1.0001 * (v1 - v0)])
    n = n / np.maximum(np.linalg.norm(n, axis=1), 1e-6)[:, None]
    n = np.where(n[:, 2:3] < 0, -n, n) + [0, 0, .6]
    m = Mesh()
    top = p[:, 2].max()
    phase = (np.sin(np.round(p[:, 0] / 8) * 12.9 + np.round(p[:, 1] / 8) * 78.2) * 43758.5) % 1
    m.add(p - [0, 0, .5], n, uv, np.column_stack([np.clip(p[:, 2] / top, 0, 1), phase]), f)
    return m


def picture(mesh, atlas, yaw, half, high, pixels):
    """Orthographic look of a mesh from the side: relative colour and coverage."""
    p, _, uv, _, f = mesh.arrays()
    big = pixels * 4
    a, b, c = p[f[:, 0]], p[f[:, 1]], p[f[:, 2]]
    side = np.array([math.cos(yaw), math.sin(yaw), 0])
    away = np.array([-math.sin(yaw), math.cos(yaw), 0])
    area = np.linalg.norm(np.cross(b - a, c - a), axis=1) / 2
    per = (2 * half / big) ** 2
    need = np.minimum(np.ceil(area / per * 2.5).astype(int) + 3, 60000)
    rand = np.random.default_rng(5)
    who = np.repeat(np.arange(len(f)), need)
    r1, r2 = np.sqrt(rand.random(len(who))), rand.random(len(who))
    w = np.column_stack([1 - r1, r1 * (1 - r2), r1 * r2])
    pos = (w[:, :1] * a[who] + w[:, 1:2] * b[who] + w[:, 2:] * c[who])
    t = (w[:, :1] * uv[f[who, 0]] + w[:, 1:2] * uv[f[who, 1]] + w[:, 2:] * uv[f[who, 2]])
    colour, alpha = atlas.sample(t)
    ok = alpha > .5
    pos, colour = pos[ok], colour[ok]
    x = ((pos @ side / half + 1) / 2 * big).astype(int)
    y = ((1 - pos[:, 2] / high) * big).astype(int)
    inside = (x >= 0) & (x < big) & (y >= 0) & (y < big)
    x, y, colour, depth = x[inside], y[inside], colour[inside], (pos @ away)[inside]
    order = np.argsort(-depth)
    rgb, cover = np.zeros((big, big, 3)), np.zeros((big, big))
    rgb[y[order], x[order]] = colour[order]
    cover[y, x] = 1
    s = lambda v: v.reshape(pixels, 4, pixels, 4, -1).mean((1, 3))
    al = s(cover)[..., 0]
    col = s(rgb * cover[..., None]) / np.maximum(al, 1e-4)[..., None]
    # Thin blades must not vanish at a mask threshold of one half.
    al = np.clip(al * 1.7, 0, 1)
    al[[0]] = 0
    al[:, [0, -1]] = 0
    return col, al


def cards(rects, half, high, top):
    """Far level: three pictures at 60 degrees, leaning out so that no cross shows from above."""
    m = Mesh()
    for i in range(3):
        yaw = math.pi / 3 * i + .3
        side = np.array([math.cos(yaw), math.sin(yaw), 0])
        out = np.array([-math.sin(yaw), math.cos(yaw), 0])
        u0, v0, u1, v1 = rects[i % len(rects)]
        base = -out * half * .25
        P = [base - side * half, base + side * half, base + side * half + out * high * .22 + [0, 0, high], base - side * half + out * high * .22 + [0, 0, high]]
        N = [np.array([0, 0, 1.]) + side * e * .4 for e in (-1, 1, 1, -1)]
        t = min(high / top, 1)
        m.add(P, N, [(u0, v1), (u1, v1), (u1, v0), (u0, v0)], [(0, i / 3), (0, i / 3), (t, i / 3), (t, i / 3)], [(0, 1, 2), (0, 2, 3)])
    return m


def glb(path, mesh, name):
    p, n, uv, h, f = mesh.arrays()
    # cm, Z up -> glTF metres, Y up; the UE import turns it back with Y mirrored,
    # as Tools/glb.py does for the world.
    pos = (p[:, [0, 2, 1]] * [.01, .01, .01]).astype("<f4")
    nor = n[:, [0, 2, 1]].astype("<f4")
    face = f[:, [0, 2, 1]]
    blobs = [pos.tobytes(), nor.tobytes(), uv.astype("<f4").tobytes(), h.astype("<f4").tobytes(), face.astype("<u4").tobytes()]
    views, at = [], 0
    for b in blobs:
        views.append(dict(buffer=0, byteOffset=at, byteLength=len(b)))
        at += len(b)
    acc = [dict(bufferView=i, componentType=5126, count=len(p), type=t) for i, t in enumerate(("VEC3", "VEC3", "VEC2", "VEC2"))]
    acc[0].update(min=pos.min(0).tolist(), max=pos.max(0).tolist())
    acc.append(dict(bufferView=4, componentType=5125, count=int(face.size), type="SCALAR"))
    j = dict(asset=dict(version="2.0"), scene=0, scenes=[dict(nodes=[0])], nodes=[dict(mesh=0, name=name)],
             meshes=[dict(name=name, primitives=[dict(attributes=dict(POSITION=0, NORMAL=1, TEXCOORD_0=2, TEXCOORD_1=3), indices=4)])],
             buffers=[dict(byteLength=at)], bufferViews=views, accessors=acc)
    text = json.dumps(j).encode()
    text += b" " * (-len(text) % 4)
    path.write_bytes(struct.pack("<4sIIII", b"glTF", 2, 28 + len(text) + at, len(text), 0x4E4F534A) + text + struct.pack("<II", at, 0x004E4942) + b"".join(blobs))


def leaf_picture(seed, size=64):
    """A small ovate leaf with a toothed edge, midrib, veins and browned patches."""
    rand = np.random.default_rng((77, seed))
    big = size * 4
    y, x = np.mgrid[0:big, 0:big] / (big - 1.)
    t = np.clip((y - .1) / .7, 0, 1)                      # 0 tip, 1 foot
    bow = .05 * rand.uniform(-1, 1) * np.sin(t * math.pi)
    half = .35 * rand.uniform(.85, 1.1) * np.sin(math.pi * t ** 1.35) ** .8
    half = half * (1 + .09 * np.abs((t * 9 + (x > .5) * .3) % 1 - .5))
    side = x - .5 - bow
    blade = (np.abs(side) < half) & (y > .1) & (y < .8)
    stalk = (np.abs(side) < .018) & (y >= .78) & (y < .94)
    vein = np.exp(-(side / .014) ** 2) + .55 * np.exp(-(((t * 7 - np.abs(side) * 9) % 1 - .5) / .09) ** 2)
    blotch = np.kron(rand.random((8, 8)), np.ones((big // 8, big // 8)))
    for _ in range(3):
        blotch = (blotch + np.roll(blotch, big // 16, 0) + np.roll(blotch, big // 16, 1) + np.roll(blotch, -big // 16, 0) + np.roll(blotch, -big // 16, 1)) / 5
    edge = np.clip(1 - (half - np.abs(side)) / .07, 0, 1)
    light = 1.05 + .22 * vein - .5 * np.clip(blotch - .5, 0, 1) * 2 - .3 * edge ** 2
    rgb = light[..., None] * np.stack([np.ones_like(t), 1 - .18 * edge, 1 - .1 * edge], -1)
    a = (blade | stalk).astype(float)
    down = lambda v: v.reshape(size, 4, size, 4, -1).mean((1, 3))
    al = down(a)[..., 0]
    col = down(rgb * a[..., None]) / np.maximum(al, 1e-3)[..., None]
    return relative(col, al, 1.), al


def litter(seed, rects, count, radius, low, high, size, tilt, height, keep=1., wide=1., fold=True):
    """Single fallen leaves caught at different heights between the blades."""
    m = Mesh()
    for i in range(count):
        rand = np.random.default_rng((seed, i))
        r, turn, yaw = radius * math.sqrt(rand.random()), rand.random() * 2 * math.pi, rand.random() * 2 * math.pi
        z = low + (high - low) * (i + .5 * rand.random()) / count
        s = size * rand.uniform(.75, 1.2) * wide / 2
        a, b, curl = rand.normal(0, tilt), rand.normal(0, tilt), rand.uniform(.05, .45)
        rect = rects[int(rand.integers(len(rects)))]
        if i >= round(count * keep):
            continue
        along = np.array([math.cos(yaw) * math.cos(a), math.sin(yaw) * math.cos(a), math.sin(a)])
        side = np.array([-math.sin(yaw) * math.cos(b), math.cos(yaw) * math.cos(b), math.sin(b)])
        up = np.cross(along, side)
        up *= np.sign(up[2]) or 1
        c = np.array([r * math.cos(turn), r * math.sin(turn), z])
        u0, v0, u1, v1 = rect
        cols = ((-1, u0), (0, (u0 + u1) / 2), (1, u1)) if fold else ((-1, u0), (1, u1))
        P, N, UV = [], [], []
        for e, u in cols:
            for l, v in ((-1, v1), (1, v0)):
                q = c + side * s * e + along * s * l + up * s * curl * (abs(e) if fold else 0)
                P.append(np.array([q[0], q[1], max(q[2], .3)])); N.append(up + [0, 0, .5] - side * e * .25); UV.append((u, v))
        F = []
        for k in range(len(cols) - 1):
            j = 2 * k
            F += [(j, j + 2, j + 3), (j, j + 3, j + 1)]
        m.add(P, N, UV, [(height, rand.random())] * len(P), F)
    return m


def noise(path, size=256):
    rand = np.random.default_rng(7)
    total = np.zeros((size, size))
    for n, amp in ((4, .5), (8, .3), (16, .2)):
        g = rand.random((n, n))
        t = np.arange(size) * n / size
        i, f = t.astype(int), t % 1
        f = f * f * (3 - 2 * f)
        q = lambda a, b: g[np.ix_(a % n, b % n)]
        fy, fx = f[:, None], f[None]
        total += amp * ((q(i, i) * (1 - fx) + q(i, i + 1) * fx) * (1 - fy) + (q(i + 1, i) * (1 - fx) + q(i + 1, i + 1) * fx) * fy)
    Image.fromarray((total / total.max() * 255).astype(np.uint8), "L").save(path)


def main():
    atlas = Atlas()
    jpg = lambda n: load(n, f"{n}_2K-JPG_Color.jpg", f"{n}_2K-JPG_Opacity.jpg")
    blades, x = [], 0
    for name, want in (("Foliage001", (0, 1, 2, 3, 5, 6, 7)), ("Foliage006", (0, 1, 2, 5, 6))):
        rgb, a = jpg(name)
        boxes = [b for b in parts(a) if (b[1] - b[0]) > 3.5 * (b[3] - b[2])]
        for k in want:
            if k < len(boxes):
                c, m = strip(rgb, a, boxes[k], 64, 1024, True)
                blades.append(atlas.put(x, 0, relative(c, m, .45), m))
                x += 64
    heads = []
    for name, want, width in (("Foliage002", range(4), 128), ("Foliage004", range(3), 64)):
        rgb, a = jpg(name)
        boxes = [b for b in parts(a, 2000) if (b[1] - b[0]) > 2 * (b[3] - b[2])]
        for k in want:
            b = boxes[k]
            c, m = strip(rgb, a, b, width, 1024, False)
            heads.append((atlas.put(x, 0, relative(c, m, .6), m), (b[3] - b[2] + 12) / (b[1] - b[0])))
            x += width
    assert x <= 1536, x
    fallen = [atlas.put(1472, 64 * i, *leaf_picture(i)) for i in range(12)]
    assert x <= 1472, x
    plants = {}
    for i, name in enumerate(("nettle_plant", "weed_plant_02")):
        rgb, a = load(name, f"{name}_diff_2k.jpg", f"{name}_alpha_2k.png")
        half = lambda v: v.reshape(1024, 2, 1024, 2, -1).mean((1, 3))
        al = half(a)[..., 0]
        rgb = half(rgb * a[..., None]) / np.maximum(al, 1e-3)[..., None]
        plants[name] = (gltf(name), atlas.put(1024 * i, 1024, relative(rgb, al, .5), al))
        print(name, {k: len(v[3]) for k, v in plants[name][0].items()})

    kinds = {}
    plain, seed = blades, heads
    for i, (n, h, r, lean, bend) in enumerate(((26, 54, 9, .5, .9), (22, 62, 7, .35, .8), (30, 56, 12, .5, .95))):
        kinds["green_" + "abc"[i]] = dict(top=h, half=h * .75, levels=[
            tuft(11 + i, plain, seed, n, r, h, lean, bend, 1.5, 4), tuft(11 + i, plain, seed, n, r, h, lean, bend, 1.5, 2, keep=.5, wide=1.7)])
    for i, (n, h, r, lean, bend, plumes) in enumerate(((24, 50, 8, .5, 1.0, 3), (22, 56, 7, .4, .8, 4), (28, 54, 11, .5, 1.0, 1))):
        kinds["dry_" + "abc"[i]] = dict(top=h * 1.3, half=h * .75, levels=[
            tuft(31 + i, plain, seed, n, r, h, lean, bend, 1.25, 4, plumes), tuft(31 + i, plain, seed, n, r, h, lean, bend, 1.25, 2, plumes, keep=.5, wide=1.7)])
    for i, (n, h, r) in enumerate(((44, 24, 31), (40, 18, 33))):
        kinds["under_" + "ab"[i]] = dict(top=h, half=r + 6, levels=[
            tuft(51 + i, plain, seed, n, r, h, .6, .9, 1.2, 2), tuft(51 + i, plain, seed, n, r, h, .6, .9, 1.2, 1, keep=.55, wide=1.8)])
    nettle, nr = plants["nettle_plant"]
    dock, dr = plants["weed_plant_02"]
    for name, part, rect, height, cells in (("weed_nettle", nettle["nettle_plant_medium_b_LOD0"], nr, 52, (1.6, 4.)),
                                           ("weed_sprout", nettle["nettle_plant_small_a_LOD0"], nr, 30, (1.2, 3.)),
                                           ("weed_dock", dock["weed_plant_02_a_LOD0"], dr, 15, (1.6, 4.))):
        levels = [weed(part, rect, c, 1, height) for c in cells]
        kinds[name] = dict(top=height, half=float(np.percentile(np.abs(levels[0].arrays()[0][:, :2]), 99)), levels=levels)
    # Tall round tussocks of the dry coast.
    for i, (n, h, r, lean, bend, plumes) in enumerate(((150, 92, 24, .72, .7, 4), (135, 86, 27, .8, .8, 2))):
        kinds["tall_" + "ab"[i]] = dict(top=h * 1.25, half=h * .72, levels=[
            tuft(71 + i, plain, seed, n, r, h, lean, bend, 2.1, 4, plumes), tuft(71 + i, plain, seed, n, r, h, lean, bend, 2.1, 2, plumes, keep=.4, wide=1.9)])
    for i, (name, low, high, tilt, grown) in enumerate((("leaf_up", 2, 19, .45, .5), ("leaf_low", .6, 3, .16, .35))):
        f = lambda **k: litter(91 + i, fallen, 9, 24, low, high, 7.5, tilt, grown, **k)
        kinds[name] = dict(top=high, half=30, levels=[f(), f(keep=.67, wide=1.15, fold=False), f(keep=.34, wide=1.5, fold=False)])

    folder = OUT / "meshes"
    folder.mkdir(parents=True, exist_ok=True)
    table = {}
    for k, (name, kind) in enumerate(kinds.items()):
        half, high = kind["half"], kind["top"]
        rects = []
        for view in range(2 if len(kind["levels"]) < 3 else 0):
            slot = 2 * k + view
            col, al = picture(kind["levels"][0], atlas, view * math.pi / 2 + .3, half, high, 128)
            rects.append(atlas.put(1536 + slot % 4 * 128, slot // 4 * 128, col, al))
        if rects:
            kind["levels"].append(cards(rects, half, high, high))
        for i, m in enumerate(kind["levels"]):
            glb(folder / f"SM_{name}_L{i}.glb", m, f"SM_{name}_L{i}")
        p = kind["levels"][0].arrays()[0]
        table[name] = dict(height=round(float(p[:, 2].max()), 1), radius=round(float(np.linalg.norm(p[:, :2], axis=1).max()), 1),
                           triangles=[len(m.f) for m in kind["levels"]])
        print(name, table[name])
    image = np.dstack([srgb(atlas.rgb), atlas.a])
    Image.fromarray((image * 255 + .5).astype(np.uint8), "RGBA").save(OUT / "atlas.png")
    noise(OUT / "noise.png")
    used = atlas.a > .5
    (OUT / "meshes.json").write_text(json.dumps(dict(mean=MEAN, atlas_mean=atlas.rgb[used].mean(0).round(4).tolist(), kinds=table), indent=1) + "\n")


if __name__ == "__main__":
    main()
