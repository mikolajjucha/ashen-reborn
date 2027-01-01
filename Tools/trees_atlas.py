"""Leaf atlases of the tree crowns: twigs and boughs put together from single
CC0 leaves (ambientCG, list in Unreal/Config/LightLib/trees.json).

One atlas is 2048x1024, cells of 512: columns 0-1 four twigs (about 36 cm),
column 2 and the top of column 3 three boughs (about 1 m), the last cell bark.
Every twig and bough grows from the middle of the left edge to the right.
Used by Tools/trees.py; needs only numpy and Pillow.
"""
from __future__ import annotations

import math
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

CELL = 512
TWIGS = [(0, 0), (1, 0), (0, 1), (1, 1)]
BOUGHS = [(2, 0), (2, 1), (3, 0)]
BARK = (3, 1)
SS = 2  # drawn at twice the size


def load_set(folder, name):
    base = next(Path(folder).glob("%s_*_Color.*" % name))
    stem = str(base).rsplit("_Color", 1)[0]
    end = base.suffix
    colour = np.asarray(Image.open(base).convert("RGB")).astype(np.float32)
    alpha = np.asarray(Image.open(stem + "_Opacity" + end).convert("L")).astype(np.float32)
    normal = np.asarray(Image.open(stem + "_NormalGL" + end).convert("RGB")).astype(np.float32)
    return colour, alpha, normal


def sprites(folder, name, tip):
    """Single leaves of a set, turned so that the tip points along +x."""
    colour, alpha, normal = load_set(folder, name)
    h, w = alpha.shape
    step = 8
    small = alpha[: h // step * step, : w // step * step].reshape(h // step, step, w // step, step).max((1, 3)) > 90
    seen = np.zeros_like(small)
    found = []
    for y0, x0 in zip(*np.nonzero(small)):
        if seen[y0, x0]:
            continue
        stack, cells = [(y0, x0)], []
        seen[y0, x0] = True
        while stack:
            y, x = stack.pop()
            cells.append((y, x))
            for yy in range(max(0, y - 1), min(small.shape[0], y + 2)):
                for xx in range(max(0, x - 1), min(small.shape[1], x + 2)):
                    if small[yy, xx] and not seen[yy, xx]:
                        seen[yy, xx] = True
                        stack.append((yy, xx))
        c = np.array(cells)
        if len(c) < 60:
            continue
        y1, x1 = c.min(0) * step
        y2, x2 = (c.max(0) + 1) * step
        a = alpha[y1:y2, x1:x2]
        rgb = colour[y1:y2, x1:x2]
        # Pale paper shows at the rim of the cut-out: take the rim colour from inside.
        mask = a > 250
        inner = Image.fromarray((mask * 255).astype(np.uint8)).filter(ImageFilter.MinFilter(5))
        rgb = bleed(rgb, np.asarray(inner) > 0)
        rgba = np.dstack([rgb, a]).clip(0, 255).astype(np.uint8)
        nrm = normal[y1:y2, x1:x2].clip(0, 255).astype(np.uint8)
        leaf = Image.fromarray(rgba, "RGBA").rotate(-tip, expand=True, resample=Image.BICUBIC)
        nrm = Image.fromarray(nrm, "RGB").rotate(-tip, expand=True, resample=Image.BICUBIC, fillcolor=(128, 128, 255))
        nrm = turn_normal(nrm, -tip)
        box = leaf.getchannel("A").getbbox()
        found.append((leaf.crop(box), nrm.crop(box)))
    return found


def turn_normal(image, degrees):
    """Rotate the xy of an OpenGL normal map together with its picture."""
    n = np.asarray(image).astype(np.float32) / 127.5 - 1
    c, s = math.cos(math.radians(degrees)), math.sin(math.radians(degrees))
    out = np.dstack([n[..., 0] * c - n[..., 1] * s, n[..., 0] * s + n[..., 1] * c, n[..., 2]])
    return Image.fromarray(((out + 1) * 127.5).clip(0, 255).astype(np.uint8), "RGB")


def bleed(rgb, mask):
    """Spread the colour of the kept pixels over the rest (pull and push)."""
    levels = [(rgb * mask[..., None], mask.astype(np.float32))]
    while min(levels[-1][1].shape) > 1:
        c, m = levels[-1]
        h, w = m.shape
        c = np.pad(c, ((0, h % 2), (0, w % 2), (0, 0)))
        m = np.pad(m, ((0, h % 2), (0, w % 2)))
        h, w = m.shape
        levels.append((c.reshape(h // 2, 2, w // 2, 2, 3).sum((1, 3)), m.reshape(h // 2, 2, w // 2, 2).sum((1, 3))))
    c, m = levels[-1]
    full = c / np.maximum(m, 1e-6)[..., None]
    for c, m in levels[-2::-1]:
        h, w = m.shape
        up = full.repeat(2, 0).repeat(2, 1)[:h, :w]
        full = np.where(m[..., None] > 0, c / np.maximum(m, 1e-6)[..., None], up)
    return full


class Card:
    """A picture, its normals and its mask, drawn at SS times CELL."""

    def __init__(self, rng, bark):
        n = CELL * SS
        self.n, self.rng, self.bark = n, rng, bark
        self.rgb = np.zeros((n, n, 3), np.float32)
        self.nrm = np.zeros((n, n, 3), np.float32)
        self.nrm[..., 2] = 1
        self.a = np.zeros((n, n), np.float32)

    def paste(self, leaf, nrm, x, y, tone, tilt):
        """Top-left corner in pixels; the leaf shades what lies under it."""
        w, h = leaf.size
        pad = 10
        x, y = int(x) - pad, int(y) - pad
        big = Image.new("RGBA", (w + 2 * pad, h + 2 * pad))
        big.paste(leaf, (pad, pad))
        nbig = Image.new("RGB", big.size, (128, 128, 255))
        nbig.paste(nrm, (pad, pad))
        a = np.asarray(big.getchannel("A")).astype(np.float32) / 255
        shade = np.asarray(big.getchannel("A").filter(ImageFilter.GaussianBlur(6))).astype(np.float32) / 255
        rgb = np.asarray(big)[..., :3].astype(np.float32) * tone
        nn = np.asarray(nbig).astype(np.float32) / 127.5 - 1
        nn = nn + np.array([tilt[0], tilt[1], 0], np.float32)
        x0, y0 = max(0, x), max(0, y)
        x1, y1 = min(self.n, x + a.shape[1]), min(self.n, y + a.shape[0])
        if x1 <= x0 or y1 <= y0:
            return
        cut = np.s_[y0 - y:y1 - y, x0 - x:x1 - x]
        at = np.s_[y0:y1, x0:x1]
        a, shade, rgb, nn = a[cut], shade[cut], rgb[cut], nn[cut]
        self.rgb[at] *= (1 - .45 * shade * (1 - a))[..., None]
        self.rgb[at] = self.rgb[at] * (1 - a[..., None]) + rgb * a[..., None]
        self.nrm[at] = self.nrm[at] * (1 - a[..., None]) + nn * a[..., None]
        self.a[at] = np.maximum(self.a[at], a)

    def line(self, pts, r0, r1):
        """A round twig along a polyline, radii in pixels."""
        pts = np.asarray(pts, float)
        lo = np.maximum(np.floor(pts.min(0) - r0 - 2), 0).astype(int)
        hi = np.minimum(np.ceil(pts.max(0) + r0 + 2), self.n).astype(int)
        if (hi <= lo).any():
            return
        yy, xx = np.mgrid[lo[1]:hi[1], lo[0]:hi[0]] + .5
        best = np.full(xx.shape, 9e9)
        side = np.zeros(xx.shape)
        rad = np.ones(xx.shape)
        nx, ny = np.zeros(xx.shape), np.zeros(xx.shape)
        m = len(pts) - 1
        for i in range(m):
            p, d = pts[i], pts[i + 1] - pts[i]
            L = np.hypot(*d) + 1e-6
            t = (((xx - p[0]) * d[0] + (yy - p[1]) * d[1]) / L ** 2).clip(0, 1)
            dx, dy = xx - p[0] - t * d[0], yy - p[1] - t * d[1]
            dist = np.hypot(dx, dy)
            near = dist < best
            best = np.where(near, dist, best)
            rad = np.where(near, r0 + (r1 - r0) * (i + t) / m, rad)
            s = (dx * d[1] - dy * d[0]) / L
            side = np.where(near, s, side)
            nx, ny = np.where(near, d[1] / L, nx), np.where(near, -d[0] / L, ny)
        a = (rad - best + .5).clip(0, 1)
        q = (side / rad).clip(-1, 1)
        at = np.s_[lo[1]:hi[1], lo[0]:hi[0]]
        col = self.bark * (.75 + .25 * np.sqrt(1 - q * q))[..., None]
        nn = np.dstack([nx * q, -ny * q, np.sqrt(1 - q * q) + .2])
        self.rgb[at] = self.rgb[at] * (1 - a[..., None]) + col * a[..., None]
        self.nrm[at] = self.nrm[at] * (1 - a[..., None]) + nn * a[..., None]
        self.a[at] = np.maximum(self.a[at], a)

    def done(self):
        n = self.n
        rgb = bleed(self.rgb, self.a > .5)
        s = lambda v: v.reshape(CELL, SS, CELL, SS, -1).mean((1, 3))
        nn = s(self.nrm)
        nn /= np.maximum(np.linalg.norm(nn, axis=2, keepdims=True), 1e-6)
        # Nothing may touch the border: neighbours in the atlas would leak in.
        a = s(self.a)[..., 0]
        rim = 3
        a[:rim] = a[-rim:] = 0
        a[:, -rim:] = 0
        return s(rgb), a, nn


def curve(x0, y0, angle, length, bend, n=8):
    pts, x, y = [(x0, y0)], x0, y0
    for _ in range(n):
        angle += bend / n
        x += math.cos(angle) * length / n
        y += math.sin(angle) * length / n
        pts.append((x, y))
    return pts


def put_leaf(card, leaves, x, y, angle, size, tone):
    rng = card.rng
    leaf, nrm = leaves[rng.integers(len(leaves))]
    # A leaf seen at a slant is narrower; some hang almost edge on.
    wide = rng.uniform(.5, 1.)
    w = max(6, int(size))
    h = max(4, int(size * leaf.size[1] / leaf.size[0] * wide))
    if rng.random() < .5:
        leaf, nrm = leaf.transpose(Image.FLIP_TOP_BOTTOM), turn_flip(nrm)
    deg = -math.degrees(angle)
    leaf = leaf.resize((w, h), Image.LANCZOS)
    nrm = nrm.resize((w, h), Image.LANCZOS)
    # The stem (left middle) lands on the twig.
    sx, sy = -w / 2, 0
    c, s = math.cos(angle), math.sin(angle)
    leaf = leaf.rotate(deg, expand=True, resample=Image.BICUBIC)
    nrm = turn_normal(nrm.rotate(deg, expand=True, resample=Image.BICUBIC, fillcolor=(128, 128, 255)), deg)
    px = x - (sx * c - sy * s) - leaf.size[0] / 2
    py = y - (sx * s + sy * c) - leaf.size[1] / 2
    card.paste(leaf, nrm, px, py, tone * rng.uniform(.78, 1.12), rng.normal(0, .35, 2))


def turn_flip(nrm):
    n = np.asarray(nrm.transpose(Image.FLIP_TOP_BOTTOM)).copy()
    n[..., 1] = 255 - n[..., 1]
    return Image.fromarray(n, "RGB")


def twig(rng, leaves, bark, size, count, side=1.):
    card = Card(rng, bark)
    n = card.n
    y0 = n / 2
    main = curve(0, y0, rng.uniform(-.12, .12), n * .78, rng.uniform(-.45, .45))
    todo = []
    forks = [(main, 5.5, 2.)]
    for k in range(2):
        i = 2 + 2 * k + rng.integers(0, 2)
        s = 1 if (k % 2) else -1
        base = math.atan2(main[i + 1][1] - main[i][1], main[i + 1][0] - main[i][0])
        forks.append((curve(*main[i], base + s * rng.uniform(.5, .8), n * rng.uniform(.25, .36), -s * .3, 5), 3.5, 1.5))
    share = [.5, .25, .25]
    for (pts, r0, r1), part in zip(forks, share):
        card.line(pts, r0, r1)
        m = max(2, int(round(count * part)))
        for j in range(m):
            t = .2 + .8 * (j + rng.uniform(0, .6)) / m if pts is main else .25 + .75 * (j + .5) / m
            t = min(t, .999) * (len(pts) - 1)
            i = int(t)
            p = [pts[i][c] + (pts[i + 1][c] - pts[i][c]) * (t - i) for c in (0, 1)]
            a = math.atan2(pts[i + 1][1] - pts[i][1], pts[i + 1][0] - pts[i][0])
            s = 1 if j % 2 else -1
            todo.append((p[0], p[1], a + s * rng.uniform(.35, 1.15) * side))
        e = pts[-1]
        todo.append((e[0], e[1], a + rng.uniform(-.3, .3)))
    rng.shuffle(todo)
    for i, (x, y, a) in enumerate(todo):
        put_leaf(card, leaves, x, y, a, size * n * rng.uniform(.75, 1.1), .72 + .28 * i / len(todo))
    return card.done()


def bough(rng, leaves, bark, size, count):
    """A whole spray: what a twig of a metre looks like from ten metres."""
    card = Card(rng, bark)
    n = card.n
    main = curve(0, n / 2, rng.uniform(-.08, .08), n * .84, rng.uniform(-.3, .3), 12)
    forks = [(main, 7., 2.5)]
    for k in range(8):
        i = 1 + k + int(rng.random() < .4)
        s = 1 if k % 2 else -1
        base = math.atan2(main[i + 1][1] - main[i][1], main[i + 1][0] - main[i][0])
        ln = n * (.44 - .03 * k) * rng.uniform(.8, 1.1)
        forks.append((curve(*main[i], base + s * rng.uniform(.6, .95), ln, -s * .45, 6), 4., 1.5))
    total = sum(len(f[0]) for f in forks)
    todo = []
    for pts, r0, r1 in forks:
        card.line(pts, r0, r1)
        m = int(round(count * len(pts) / total))
        for j in range(m):
            t = min(.18 + .82 * (j + rng.random()) / m, .999) * (len(pts) - 1)
            i = int(t)
            p = [pts[i][c] + (pts[i + 1][c] - pts[i][c]) * (t - i) for c in (0, 1)]
            a = math.atan2(pts[i + 1][1] - pts[i][1], pts[i + 1][0] - pts[i][0])
            todo.append((p[0], p[1], a + (1 if j % 2 else -1) * rng.uniform(.3, 1.3)))
    rng.shuffle(todo)
    for i, (x, y, a) in enumerate(todo):
        put_leaf(card, leaves, x, y, a, size * n * rng.uniform(.75, 1.1), .6 + .4 * i / len(todo))
    return card.done()


def grade(rgb, mask, target, keep):
    """Pull the mean leaf colour to target (sRGB), keep the variety."""
    lin = (rgb / 255).clip(0, 1) ** 2.2
    mean = lin[mask].mean(0)
    want = (np.asarray(target, np.float32) / 255) ** 2.2
    grey = lin @ np.array([.2126, .7152, .0722], np.float32)
    lin = grey[..., None] * (1 - keep) + lin * keep
    mean = lin[mask].mean(0)
    return ((lin * want / np.maximum(mean, 1e-4)).clip(0, 1) ** (1 / 2.2)) * 255


def atlas(spec, folder, seed):
    """(colour RGBA, normal RGB) pictures of one species."""
    rng = np.random.default_rng(seed)
    leaves = []
    for name, tip, weight in spec["leaves"]:
        leaves += sprites(Path(folder) / name, name, tip) * weight
    wood = np.array(spec["twig"], np.float32)
    rgb = np.zeros((2 * CELL, 4 * CELL, 3), np.float32)
    alpha = np.zeros(rgb.shape[:2], np.float32)
    nrm = np.zeros_like(rgb)
    nrm[..., 2] = 1
    for cells, draw, args in ((TWIGS, twig, (spec["twig_leaf"], spec["twig_count"])),
                              (BOUGHS, bough, (spec["bough_leaf"], spec["bough_count"]))):
        for cx, cy in cells:
            c, a, n = draw(rng, leaves, wood, *args)
            at = np.s_[cy * CELL:(cy + 1) * CELL, cx * CELL:(cx + 1) * CELL]
            rgb[at], alpha[at], nrm[at] = c, a, n
    leafy = alpha > .5
    rgb = grade(rgb, leafy, spec["colour"], spec.get("variety", .8))
    cx, cy = BARK
    at = np.s_[cy * CELL:(cy + 1) * CELL, cx * CELL:(cx + 1) * CELL]
    bark = next((Path(folder) / spec["bark"]).glob("*_Color.jpg"))
    b = np.asarray(Image.open(bark).convert("RGB").resize((CELL, CELL), Image.LANCZOS)).astype(np.float32)
    rgb[at] = grade(b, np.ones((CELL, CELL), bool), spec["bark_colour"], .6)
    alpha[at] = 1
    bn = np.asarray(Image.open(str(bark).replace("_Color", "_NormalGL")).convert("RGB")
                    .resize((CELL, CELL), Image.LANCZOS)).astype(np.float32) / 127.5 - 1
    nrm[at] = bn
    colour = Image.fromarray(np.dstack([rgb, alpha * 255]).clip(0, 255).astype(np.uint8), "RGBA")
    normal = Image.fromarray(((nrm + 1) * 127.5).clip(0, 255).astype(np.uint8), "RGB")
    return colour, normal
