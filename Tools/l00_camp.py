"""Campfire beds: charred logs, coals and soft ash/ember decal maps. Needs RB_HOST."""
import os
from pathlib import Path

import numpy as np
from PIL import Image

from glb import File
import mesh
from codec import decode, get
from model import data

OUT = Path(os.environ.get("RB_CAMP_OUT") or Path(__file__).resolve().parents[1] / "Private/L00Camp")
MODEL = "models/props/tools/humans/firecamp01/firecamp02.mdl"
rng = np.random.default_rng(7)


def texture(name):
    x = decode(get("mm/materials/" + name + ".vtf"))
    x = x if hasattr(x, "save") else Image.fromarray(x)
    return np.asarray(x.convert("RGBA").resize((512, 512)), float) / 255


def noise(cells, size=512):
    g = rng.random((cells, cells))
    g = Image.fromarray(np.pad(g, ((0, 1), (0, 1)), mode="wrap").astype(np.float32))
    return np.asarray(g.resize((size, size), Image.BICUBIC), float).clip(0, 1)


def cracks(nu, nv, size=512):
    """Distance between the two nearest cell centres: 0 on a crack."""
    y, x = np.mgrid[0:size, 0:size] / size
    x = (x + (noise(16) - .5) * .05) * nu
    y = (y + (noise(16) - .5) * .08) * nv
    jitter = rng.random((nv, nu, 2))
    near = np.full((2, size, size), 9.0)
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            ix, iy = np.floor(x).astype(int) + dx, np.floor(y).astype(int) + dy
            j = jitter[iy % nv, ix % nu]
            d = np.hypot(ix + j[..., 0] - x, iy + j[..., 1] - y)
            near = np.sort(np.stack((near[0], near[1], d)), axis=0)[:2]
    return near[1] - near[0]


def smooth(a, b, x):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def save(name, a):
    Image.fromarray((np.clip(a, 0, 1) * 255 + .5).astype(np.uint8)).save(OUT / (name + ".png"))


def textures():
    wood = texture("models/firecamp01/wood_logs01_v")[..., :3]
    r, g, b = wood[..., 0], wood[..., 1], wood[..., 2]
    lum = wood @ [.3, .59, .11]
    edge = cracks(14, 9)
    fine = cracks(40, 30)
    # Charcoal: the original grain, nearly black, with grey ash on the scales.
    ash = smooth(.45, .85, noise(10)) * smooth(.08, .3, edge)
    colour = (.035 + .13 * lum)[..., None] * [1.05, 1, .95]
    colour = colour + ash[..., None] * (.16 * (.5 + lum))[..., None]
    colour *= (.45 + .55 * smooth(.0, .14, edge))[..., None]
    save("wood_D", colour)
    # Embers only inside the cracks, strongest where the original glowed.
    hot = smooth(.15, .55, r - .5 * (g + b))
    line = np.maximum(1 - smooth(.02, .16, edge), .6 * (1 - smooth(.01, .09, fine)))
    save("wood_E", line * np.clip(.12 + hot, 0, 1) * smooth(.3, .7, noise(7)))
    height = smooth(0, .22, edge) + .35 * smooth(0, .14, fine)
    dy, dx = np.gradient(height)
    n = np.stack((-dx * 7, -dy * 7, np.ones_like(dx)), axis=-1)
    n /= np.linalg.norm(n, axis=-1, keepdims=True)
    save("wood_N", n * .5 + .5)

    y, x = (np.mgrid[0:512, 0:512] - 255.5) / 255.5
    bed = texture("models/firecamp01/ashes02")
    rim = np.hypot(x, y) + (noise(12) - .5) * .35
    alpha = bed[..., 3] * (1 - smooth(.42, .9, rim))
    rgb = bed[..., :3] * (.75 - .25 * smooth(.3, .8, rim))[..., None]
    save("ash_D", np.dstack((rgb, alpha)))
    r, g, b = bed[..., 0], bed[..., 1], bed[..., 2]
    glow = smooth(.18, .6, r - b) * smooth(.35, .8, r) * (1 - smooth(.35, .7, rim))
    save("ash_E", glow * (.35 + .65 * smooth(.25, .75, noise(48))))
    spot = texture("decals/firecampashes")
    alpha = spot[..., 3] * (1 - smooth(.55, 1.0, np.hypot(x, y) + (noise(9) - .5) * .3))
    save("spot_D", np.dstack((spot[..., :3] * .8, alpha * .92)))


def logs():
    """The model's two logs as (positions, uv, triangles), centred, along +X."""
    m, bones, a, parts, dirs = data(MODEL)
    pos, uv = a[:, 4:7].astype(float), a[:, 10:12].astype(float)
    tri = np.array(dict(parts)["wood_logs01_v"]).reshape(-1, 3)
    parent, weld = {}, {}

    def find(i):
        while parent.setdefault(i, i) != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def key(i):
        return weld.setdefault(tuple(pos[i].round(2)), i)

    for t in tri:
        for j in t[1:]:
            parent[find(key(j))] = find(key(t[0]))
    groups = {}
    for t in tri:
        groups.setdefault(find(key(t[0])), []).append(t)
    out = []
    for faces in groups.values():
        ids, local = np.unique(np.array(faces), return_inverse=True)
        p = pos[ids]
        centre = (p.max(0) + p.min(0)) / 2
        axis = np.linalg.svd(p - p.mean(0))[2][0]
        side = np.cross(axis, [0, 0, 1])
        side /= np.linalg.norm(side)
        p = (p - centre) @ np.stack((axis, side, np.cross(axis, side))).T
        p -= (p.max(0) + p.min(0)) / 2
        out.append((p, uv[ids], local.reshape(-1, 3)))
    return out


def place(log, a, b, roll):
    """Put a log on the line a -> b (a is one end, b a point it rests on)."""
    p, uv, tri = log
    d = np.subtract(b, a)
    d /= np.linalg.norm(d)
    side = np.cross([0, 0, 1], d)
    side /= np.linalg.norm(side)
    up = np.cross(d, side)
    c, s = np.cos(roll), np.sin(roll)
    frame = np.stack((d, side * c + up * s, up * c - side * s))
    length = p[:, 0].max() - p[:, 0].min()
    return p @ frame + np.asarray(a, float) + d * length / 2, uv, tri


def chunk(centre, size):
    t = (1 + 5 ** .5) / 2
    v = np.array([(-1, t, 0), (1, t, 0), (-1, -t, 0), (1, -t, 0), (0, -1, t), (0, 1, t),
                  (0, -1, -t), (0, 1, -t), (t, 0, -1), (t, 0, 1), (-t, 0, -1), (-t, 0, 1)], float)
    f = np.array([(0, 11, 5), (0, 5, 1), (0, 1, 7), (0, 7, 10), (0, 10, 11), (1, 5, 9), (5, 11, 4),
                  (11, 10, 2), (10, 7, 6), (7, 1, 8), (3, 9, 4), (3, 4, 2), (3, 2, 6), (3, 6, 8),
                  (3, 8, 9), (4, 9, 5), (2, 4, 11), (6, 2, 10), (8, 6, 7), (9, 8, 1)])
    v /= np.linalg.norm(v[0])
    v *= rng.uniform(.6, 1.35, (12, 1)) * size
    v[:, 2] *= .65
    # Flat shaded: every face gets its own vertices and a small texture patch.
    p = v[f].reshape(-1, 3) + centre
    base = rng.uniform(0, .8, (20, 1, 2))
    uv = (base + np.array([(0, 0), (.14, 0), (.07, .14)])).reshape(-1, 2)
    return p, uv, np.arange(60).reshape(-1, 3)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    textures()
    one, two = sorted(logs(), key=lambda l: -np.ptp(l[0][:, 0]))
    r1, r2 = np.ptp(one[0][:, 2]) / 2, np.ptp(two[0][:, 2]) / 2
    half = np.ptp(one[0][:, 0]) / 2
    top = 1.7 * r1
    parts = [
        # One log lies in the ash, two lean on it from either side.
        place(one, (-half, -5, r1 * .75), (half, -1, r1 * .75), .4),
        place(two, (-7, 13, r2 * .7), (-1, -3.2, top + r2 * .45), 1.9),
        place(one, (13, 9, r1 * .7), (1, -3, top + r1 * .55), 3.6),
    ]
    for i in range(22):
        angle, radius = rng.uniform(0, 2 * np.pi), rng.uniform(3, 15)
        size = rng.uniform(.6, 1.5) * (1.2 - radius / 30)
        parts.append(chunk((radius * np.cos(angle), radius * np.sin(angle) - 1, size * .35), size))
    f = File()
    mat = f.material("Camp", None, None)
    for index, (p, uv, tri) in enumerate(parts):
        a, b, c = p[tri].transpose(1, 0, 2)
        outward = (np.cross(b - a, c - a) * ((a + b + c) / 3 - p.mean(0))).sum()
        if outward < 0:
            tri = tri[:, [0, 2, 1]]
        f.part(mesh.gl(p, (0, 0, 0)), uv, tri, mat)
        low = p.min(0).round(1)
        if index < 3:
            print("log", low, p.max(0).round(1))
    f.save(OUT / "Camp.glb")
    print("l00-camp done")


if __name__ == "__main__":
    main()
