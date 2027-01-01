"""Painted architecture of a texture as a real body: the facade kit.

One kit per texture, in texels, so the same texture has the same body on every
map and its depth follows the scale of the wall. A kit is a tiling of the
picture into convex cells, each with a plane height (texels, + out of the wall).
Where two cells meet at different heights facade_relief.py builds the reveal.

The shapes come from the picture itself (bands() and panels(), both with a
confidence; too little of it and the wall stays flat) or, for textures listed in
facade_masks.json, from there. No other file knows any texture by name.

Shapes, all in texels of the original picture, y down, heights in texels:
  rows/cols   [[y, h], ...]                      moulding along the whole tile
  panel       outline (rect, gothic or poly) and profile [[inset, h], ...]:
              rings from the outline inwards, the last height fills the middle
  rib         path (gothic, arc or points) and profile [[offset, h], ...]
Any shape may have repeat [[dx, dy], ...] and mirror x (a copy about that x).
"""
import json
import re
from pathlib import Path

import numpy as np
from PIL import Image

DATA = Path(__file__).resolve().with_name("facade_masks.json")
GRID = 64.              # kit corners snap to 1/64 texel


# ---- convex polygons -----------------------------------------------------

def area(p):
    x, y = p[:, 0], p[:, 1]
    return .5 * float(x[:-1] @ y[1:] + x[-1] * y[0] - y[:-1] @ x[1:] - y[-1] * x[0])


def cut(p, a, b, c, eps=1e-6):
    """Split a convex polygon (rows may carry more columns) by a x + b y = c."""
    d = p[:, 0] * a + p[:, 1] * b - c
    d[abs(d) < eps] = 0
    if (d <= 0).all():
        return p, None
    if (d >= 0).all():
        return None, p
    low, high = [], []
    n = len(p)
    for i in range(n):
        j = (i + 1) % n
        if d[i] <= 0:
            low.append(p[i])
        if d[i] >= 0:
            high.append(p[i])
        if d[i] * d[j] < 0:
            q = p[i] + (p[j] - p[i]) * (d[i] / (d[i] - d[j]))
            low.append(q)
            high.append(q)
    return np.array(low), np.array(high)


def sides(shape):
    """Lines of a convex polygon with the inside at a x + b y <= c."""
    if area(shape) < 0:
        shape = shape[::-1]
    out = []
    for s, e in zip(shape, np.roll(shape, -1, 0)):
        d = e - s
        size = np.hypot(*d)
        if size > 1e-9:
            a, b = d[1] / size, -d[0] / size
            out.append((a, b, a * s[0] + b * s[1]))
    return out


def inside(p, lines):
    for a, b, c in lines:
        p, _ = cut(p, a, b, c)
        if p is None or len(p) < 3:
            return None
    return p


# ---- outlines ------------------------------------------------------------

def gothic(x0, x1, base, spring, apex, steps=8):
    """Pointed (or round) arch: left foot, left curve, apex, right curve, foot."""
    half, rise = (x1 - x0) / 2, spring - apex
    r = (half * half + rise * rise) / (2 * half)
    end = np.arctan2(rise, r - half)            # seen from the centre on the spring line
    t = np.linspace(0, end, min(steps, max(3, round(r * end / 28))) + 1)
    left = np.column_stack((x0 + r - r * np.cos(t), spring - r * np.sin(t)))
    right = left[::-1][1:] * [-1, 1] + [x0 + x1, 0]
    path = np.vstack((left, right))
    return path if base is None else np.vstack(([[x0, base]], path, [[x1, base]]))


def outline(row, steps):
    if "rect" in row:
        x0, y0, x1, y1 = row["rect"]
        return np.array([[x0, y0], [x1, y0], [x1, y1], [x0, y1]], float)
    if "gothic" in row:
        return gothic(*row["gothic"], steps)
    if "arc" in row:                            # centre, radii, angles in degrees, 0 = right, 90 = up
        cx, cy, rx, ry, a, b = row["arc"]
        t = np.radians(np.linspace(a, b, max(3, int(2 * steps * abs(b - a) / 180) + 1)))
        return np.column_stack((cx + rx * np.cos(t), cy - ry * np.sin(t)))
    return np.array(row.get("poly") or row["points"], float)


def offset(path, d, closed):
    """Parallel path; + is to the right of the way with y down."""
    if abs(d) < 1e-9:
        return path
    seg = np.diff(np.vstack((path, path[:1])) if closed else path, axis=0)
    seg /= np.hypot(*seg.T)[:, None]
    n = np.column_stack((-seg[:, 1], seg[:, 0]))
    if closed:
        before, after = np.roll(n, 1, 0), n
    else:
        before, after = np.vstack((n[:1], n)), np.vstack((n, n[-1:]))
    mid = before + after
    mid *= (2 / np.maximum((mid * mid).sum(1), .2))[:, None]
    return path + mid * d


# ---- cells ---------------------------------------------------------------

def plane(points, heights):
    """a, b, c of the height plane through a (nearly) flat polygon."""
    m = np.column_stack((points - points.mean(0), np.ones(len(points))))
    a, b, c = np.linalg.lstsq(m, np.asarray(heights, float), rcond=None)[0]
    return np.array([a, b, c - a * points[:, 0].mean() - b * points[:, 1].mean()])


def strips(row, size, steps):
    """A shape as convex parts: (polygon, height at each corner)."""
    W, H = size
    out = []
    for key, k in (("rows", 1), ("cols", 0)):
        if key in row:
            lo, hi = row.get("span", (0, size[1 - k]))
            for (s, h0), (e, h1) in zip(row[key], row[key][1:]):
                if e - s > 1e-6:
                    p = np.array([[lo, s], [hi, s], [hi, e], [lo, e]], float)
                    out.append((p if k else p[:, ::-1], (h0, h0, h1, h1)))
    if "panel" in row:
        shape = outline(row["panel"], steps)
        if area(shape) < 0:
            shape = shape[::-1]
        prof = row["profile"]
        if convex(clean(shape)):
            out.append((shape, [.123] * len(shape)))
        rings = [(offset(shape, d, True), h) for d, h in prof]
        for (p, h0), (q, h1) in zip(rings, rings[1:]):
            if abs(p - q).max() < 1e-6:
                continue
            for i in range(len(p)):
                j = (i + 1) % len(p)
                out.append((np.array([p[i], p[j], q[j], q[i]]), (h0, h0, h1, h1)))
        last, h = rings[-1]
        parts = [last] if convex(clean(last)) else ears(clean(last))
        out += [(p, [h] * len(p)) for p in parts]
    if "rib" in row:
        path = outline(row["rib"], steps)
        prof = row["profile"]
        lines = [(offset(path, d, False), h) for d, h in prof]
        a, b = lines[0][0], lines[-1][0]
        out += [(np.array([a[i], a[i + 1], b[i + 1], b[i]]), [.123] * 4) for i in range(len(path) - 1)]
        for (p, h0), (q, h1) in zip(lines, lines[1:]):
            if abs(p - q).max() < 1e-6:
                continue
            for i in range(len(p) - 1):
                out.append((np.array([p[i], p[i + 1], q[i + 1], q[i]]), (h0, h0, h1, h1)))
    return out


def ears(p):
    """Triangles of a simple polygon with positive area."""
    p, out = list(p), []
    while len(p) > 3:
        best = None
        for i in range(len(p)):
            a, b, c = p[i - 1], p[i], p[(i + 1) % len(p)]
            t = np.array([a, b, c])
            size = area(t)
            if size <= 1e-9:
                continue
            others = [q for j, q in enumerate(p) if j not in (i, (i - 1) % len(p), (i + 1) % len(p))]
            lines = sides(t)
            if any(all(x * q[0] + y * q[1] < z - 1e-9 for x, y, z in lines) for q in others):
                continue
            edge = max(np.hypot(*(a - b)), np.hypot(*(b - c)), np.hypot(*(c - a)))
            if best is None or size / edge ** 2 > best[0]:
                best = size / edge ** 2, i, t
        if best is None:
            return out
        out.append(best[2])
        p.pop(best[1])
    return out + [np.array(p)]


def snap(p):
    return np.round(p * GRID) / GRID


def clean(p):
    return p[abs(p - np.roll(p, 1, 0)).max(1) > 1e-9]


def build(shapes, size, steps=8):
    """Cells [(polygon, plane)] covering the tile; later shapes lie on top."""
    W, H = size
    cells = [boxed(np.array([[0, 0], [W, 0], [W, H], [0, H]], float), np.zeros(3))]
    for row in shapes:
        copies = [np.zeros(2)] + [np.array(d, float) for d in row.get("repeat", ())]
        parts = strips(row, size, steps)
        if "mirror" in row:
            m = float(row["mirror"])
            parts += [(p * [-1, 1] + [2 * m, 0], h) for p, h in parts]
        for shift in copies:
            for poly, heights in parts:
                poly = poly + shift
                lo, hi = poly.min(0), poly.max(0)
                if not row.get("wrap"):
                    lines = [(-1, 0, 0), (1, 0, W), (0, -1, 0), (0, 1, H)]
                    z = plane(poly, heights)
                    poly = inside(poly, lines)
                    if poly is not None and abs(area(snap(poly))) > .02:
                        cells = put(cells, snap(poly), z)
                    continue
                for tx in range(int(np.floor(lo[0] / W)), int(np.ceil(hi[0] / W))):
                    for ty in range(int(np.floor(lo[1] / H)), int(np.ceil(hi[1] / H))):
                        q = snap(poly - [tx * W, ty * H])
                        if abs(area(q)) < .02:
                            continue
                        z = plane(q, heights)
                        cells = put(cells, q, z)
        cells = [boxed(*c) for c in merge([c[:2] for c in cells])]
    return conform([c[:2] for c in cells], size)


def put(cells, shape, z):
    lines = sides(shape)
    (x0, y0), (x1, y1) = (shape.min(0) + 1e-9).tolist(), (shape.max(0) - 1e-9).tolist()
    same, out = [], []
    for cell in cells:
        p, old, box = cell
        if box[2] <= x0 or box[3] <= y0 or box[0] >= x1 or box[1] >= y1:
            same.append(cell)
            continue
        rest = inside(p, lines)
        if rest is None or abs(area(rest)) < .01:
            same.append(cell)           # only the boxes meet
            continue
        rest = p
        for a, b, c in lines:
            rest, off = cut(rest, a, b, c)
            if off is not None and len(off) > 2:
                out.append((off, old))
            if rest is None or len(rest) < 3:
                break
        else:
            out.append((rest, z))
    for p, h in out:
        p = clean(snap(p))
        if len(p) > 2 and abs(area(p)) > .01:
            same.append(boxed(p, h))
    return same


def boxed(p, h):
    return p, h, (*p.min(0).tolist(), *p.max(0).tolist())


def convex(p):
    d = np.roll(p, -1, 0) - p
    e = np.roll(d, -1, 0)
    c = d[:, 0] * e[:, 1] - d[:, 1] * e[:, 0]
    return (c > -1e-6).all()


def merge(cells):
    """Join neighbours of one plane while the result stays convex."""
    cells = [(p if area(p) > 0 else p[::-1], h) for p, h in cells]
    while True:
        edges, done = {}, False
        for i, (p, _) in enumerate(cells):
            for k in range(len(p)):
                edges.setdefault((tuple(p[k]), tuple(p[(k + 1) % len(p)])), (i, k))
        gone = set()
        fresh = []
        for (s, e), (i, k) in edges.items():
            j, m = edges.get((e, s), (None, 0))
            if j is None or i in gone or j in gone or i == j or abs(cells[i][1] - cells[j][1]).max() > 1e-6:
                continue
            p, q = cells[i][0], cells[j][0]
            new = np.vstack((np.roll(p, -k - 1, 0), np.roll(q, -m - 1, 0)[1:-1]))
            new = straight(new)
            if convex(new):
                fresh.append((new, cells[i][1]))
                gone |= {i, j}
                done = True
        cells = [c for i, c in enumerate(cells) if i not in gone] + fresh
        if not done:
            return cells


def straight(p):
    """Drop corners in the middle of a straight side."""
    d0, d1 = p - np.roll(p, 1, 0), np.roll(p, -1, 0) - p
    c = d0[:, 0] * d1[:, 1] - d0[:, 1] * d1[:, 0]
    return p[abs(c) > 1e-7 * np.maximum(np.hypot(*d0.T) * np.hypot(*d1.T), 1e-9)]


def weld(cells, size, near=.07):
    """Corners closer than a cut can tell apart become one; empty cells go."""
    cells = [(p, h) for p, h in cells if abs(area(p)) > .01]
    cloud = np.unique(np.vstack([p for p, _ in cells]), axis=0)
    edge = ((cloud == 0) | (cloud == np.array(size, float))).sum(1)
    cloud = cloud[np.argsort(-edge, kind="stable")]             # the tile's border stays
    to, kept = {}, np.zeros((0, 2))
    for q in cloud:
        d = abs(kept - q).max(1) if len(kept) else np.zeros(0)
        if len(d) and d.min() < near:
            to[tuple(q)] = kept[d.argmin()]
        else:
            kept = np.vstack((kept, q))
    cells = [(clean(np.array([to.get(tuple(q), q) for q in p])), h) for p, h in cells]
    return [(p, h) for p, h in cells if len(p) > 2 and abs(area(p)) > .01]


def spurs(p):
    """Without the tails where the outline goes out and straight back."""
    p = [tuple(q) for q in p.tolist()]
    i = 0
    while len(p) > 2 and i < len(p):
        if p[i - 1] == p[(i + 1) % len(p)]:
            for k in sorted((i, (i + 1) % len(p)), reverse=True):
                del p[k]
            i = 0
        elif p[i - 1] == p[i]:
            del p[i]
            i = 0
        else:
            i += 1
    return np.array(p, float).reshape(-1, 2)


def conform(cells, size):
    """Every corner also becomes a corner of the cells whose side it lies on. Cells
    without area go first: they would stand between two neighbours as a third one."""
    cells = weld(cells, size)
    cloud = np.unique(np.vstack([p for p, _ in cells]), axis=0)
    wrap = [cloud]
    for k in (0, 1):
        for a, b in ((0, size[k]), (size[k], 0)):
            more = cloud[cloud[:, k] == a].copy()
            more[:, k] = b
            wrap.append(more)
    cloud = np.unique(np.vstack(wrap), axis=0)
    out = []
    for p, h in cells:
        p, rows = clean(p), []
        near = cloud[((cloud >= p.min(0) - .02) & (cloud <= p.max(0) + .02)).all(1)]
        for s, e in zip(p, np.roll(p, -1, 0)):
            d = e - s
            n = d @ d
            t = (near - s) @ d / n
            off = abs((near - s) @ np.array([-d[1], d[0]])) / np.sqrt(n)
            ok = (off < .05) & (t > 1e-6) & (t < 1 - 1e-6)
            rows.append(s[None])
            rows.append(near[ok][np.argsort(t[ok])])
        out.append((spurs(np.vstack(rows)), h))
    return [(p, h) for p, h in out if len(p) > 2 and abs(area(p)) > .02]


def groups(cells, size):
    """Number of the connected raised or sunk body each cell belongs to; 0 = wall,
    -1 = a body without ends (a moulding that runs on into the next tile)."""
    flat = np.array([abs(p @ h[:2] + h[2]).max() < 1e-6 for p, h in cells])
    parent = list(range(len(cells)))

    def find(i):
        while parent[i] != i:
            i = parent[i]
        return i
    edges, wraps = {}, []
    for i, (p, _) in enumerate(cells):
        if not flat[i]:
            for s, e in zip(p, np.roll(p, -1, 0)):
                edges[tuple(s), tuple(e)] = i
    for (s, e), i in edges.items():
        j = edges.get((e, s))
        if j is not None:
            parent[find(i)] = find(j)
        for k in (0, 1):
            if s[k] == e[k] == 0:
                a, b = list(s), list(e)
                a[k] = b[k] = size[k]
                j = edges.get((tuple(b), tuple(a)))
                if j is not None:
                    wraps.append((i, j))
    endless = {find(i) for pair in wraps for i in pair}
    names = {}
    return [0 if flat[i] else -1 if find(i) in endless else names.setdefault(find(i), len(names) + 1)
            for i in range(len(cells))]


# ---- what the picture says -----------------------------------------------

def blur1(a, s):
    k = np.exp(-.5 * (np.arange(-int(3 * s) - 1, int(3 * s) + 2) / s) ** 2)
    k /= k.sum()
    n = len(k) // 2
    return np.convolve(np.pad(a, n, mode="wrap"), k, "valid")


def simplify(points, tol):
    if len(points) < 3:
        return points
    (x0, y0), (x1, y1) = points[0], points[-1]
    x, y = points.T
    d = abs(y - (y0 + (y1 - y0) * (x - x0) / max(x1 - x0, 1e-9)))
    k = int(d.argmax())
    if d[k] < tol:
        return points[[0, -1]]
    return np.vstack((simplify(points[:k + 1], tol), simplify(points[k:], tol)[1:]))


def bands(normal, axis):
    """Mouldings across the whole tile, from the normal map: a line belongs to one
    only when nearly all its texels lean the same way. Returns (profile, confidence)."""
    n = np.asarray(normal.convert("RGB"), float) / 127.5 - 1
    z = np.maximum(n[..., 2], .3)
    slope = n[..., 1] / z if axis == 0 else -n[..., 0] / z
    if axis:
        slope = slope.T
    L = len(slope)
    lo, m, hi = np.percentile(slope, (22, 50, 78), axis=1)
    spread = (hi - lo) / 1.55
    sure = np.clip((abs(m) / (spread + .06) - 1.) / 1.2, 0, 1) * np.clip((abs(m) - .05) / .08, 0, 1)
    step = np.where(sure > 0, m * sure, 0)
    # A joint goes down and comes straight back; a moulding stays for a while.
    h = np.cumsum(step)
    k = max(3, round(L / 170))
    wide = np.pad(h, 2 * k, mode="edge")
    view = lambda a, f: f(np.lib.stride_tricks.sliding_window_view(np.pad(a, k // 2, mode="edge"), k // 2 * 2 + 1), axis=1)
    closed = view(view(wide, np.max), np.min)[2 * k:-2 * k]
    h = np.minimum(closed, np.maximum(h, closed - .0)) if len(closed) == L else h
    # The wall itself is the height most of the picture has.
    bins = np.round(h / .5).astype(int)
    values, count = np.unique(bins, return_counts=True)
    h = h - np.median(h[abs(bins - values[count.argmax()]) <= 1])
    h[abs(h) < .45] = 0
    # Levels that differ a little between two mouldings are the drift of the sum,
    # not a step: a long run close to the wall is the wall.
    still = np.flatnonzero(np.diff(np.r_[1, (sure > .2).astype(int), 1]))
    for s, e in zip(still[::2], still[1::2]):
        if e - s > .05 * L and abs(np.median(h[s:e])) < max(2.2, .22 * np.ptp(h)):
            h[s:e] = 0
    line = simplify(np.column_stack((np.arange(L) + .5, h)), .4)
    line[0, 0], line[-1, 0] = 0, L
    body = float((abs(h) > 1).mean())
    conf = float(np.sort(sure)[-max(3, L // 200):].mean()) * min(1, float(np.ptp(h)) / 2.5)
    # Overlapping boards and slates climb step by step: no wall to return to.
    if float((h == 0).mean()) < .25:
        conf = 0.
    return line, conf, body


def label(mask):
    """Connected regions of a small picture, numbered from 1."""
    lab = np.where(mask, np.arange(1, mask.size + 1).reshape(mask.shape), 0)
    while True:
        new = lab.copy()
        for ax in (0, 1):
            for way in (1, -1):
                # Sweep with running minima instead of one step per round.
                a = np.moveaxis(new, ax, 0)[::way]
                for i in range(1, len(a)):
                    both = (a[i] > 0) & (a[i - 1] > 0)
                    a[i][both] = np.minimum(a[i][both], a[i - 1][both])
        if (new == lab).all():
            return lab
        lab = new


def blur2(a, s):
    for axis in (0, 1):
        a = np.apply_along_axis(blur1, axis, a, s)
    return a


def settle(rect, lum, reach):
    """Move each side of a rectangle to the strongest edge of the picture beside it."""
    x0, y0, x1, y1 = rect
    H, W = lum.shape
    r = int(np.ceil(reach))

    def best(strip, at, top, sign):
        # mean difference across a line, bright outside and dark inside
        line = strip.mean(0)
        places = np.arange(max(2, int(at) - r), min(top - 2, int(at) + r) + 1)
        if not len(places):
            return at
        edge = [sign * (line[p - 2:p].mean() - line[p:p + 2].mean()) for p in places]
        k = int(np.argmax(edge))
        return float(places[k]) if edge[k] > 4 else at
    a, b = lum[int(y0):int(y1)], lum[:, int(x0):int(x1)].T
    return [best(a, x0, W, 1), best(b, y0, H, 1), best(a, x1, W, -1), best(b, y1, H, -1)]


def panels(colour, normal):
    """Windows, doors and niches: areas much darker than what surrounds them, with
    a straight outline that hardly moves when the threshold does."""
    W, H = colour.size
    f = max(1, max(W, H) // 256)
    small = np.asarray(colour.convert("RGB").resize((W // f, H // f), Image.Resampling.BOX), float)
    lum = small @ [.299, .587, .114]
    h, w = lum.shape
    # Lead and glass of one pane belong together.
    k = max(1, round(max(w, h) / 90))
    box = lambda a, g: g([np.roll(a, (i, j), (0, 1)) for i in range(-k, k + 1) for j in range(-k, k + 1)], axis=0)
    dark = box(box(lum, np.min), np.max)
    wall = np.percentile(lum, 60)
    # A brown door in a grey wall is foreign by its colour more than by its shade.
    tone = np.stack([blur2(small[..., c], k) for c in range(3)], -1)
    tone /= np.maximum(tone.sum(-1, keepdims=True), 1)
    strange = np.abs(tone - np.median(tone.reshape(-1, 3), 0)).sum(-1)
    dark = dark / np.maximum(wall, 1) - 2.2 * np.clip(strange - .03, 0, .2)
    seen = {}
    levels = np.linspace(.22, .62, 9)
    full = np.asarray(colour.convert("RGB"), float) @ [.299, .587, .114]
    for level in levels:
        lab = label(dark < level)
        for v in np.unique(lab[lab > 0]):
            ys, xs = np.nonzero(lab == v)
            x0, x1, y0, y1 = xs.min(), xs.max() + 1, ys.min(), ys.max() + 1
            bw, bh = x1 - x0, y1 - y0
            if bw * bh < .006 * w * h or min(bw, bh) < .04 * max(w, h) or bw > .9 * w or (bw > .7 * w and bh > .7 * h):
                continue
            fill = len(xs) / (bw * bh)
            seen.setdefault((round((x0 + x1) / 2 / 6), round((y0 + y1) / 2 / 6)), []).append((x0, y0, x1, y1, fill))
    out = []
    for rows in seen.values():
        r = np.array(rows, float)
        steady = len(r) / len(levels)
        box_ = np.median(r, 0)
        x0, y0, x1, y1, fill = box_
        ring = lum[max(0, int(y0) - 6):int(y1) + 6, max(0, int(x0) - 6):int(x1) + 6].mean()
        contrast = np.clip((ring / max(lum[int(y0):int(y1), int(x0):int(x1)].mean(), 1) - 1.) / .5, 0, 1)
        conf = min(1, steady * 1.6) * np.clip((fill - .72) / .2, 0, 1) * contrast
        out.append(dict(rect=settle([float(x) * f for x in (x0, y0, x1, y1)], full, 2.5 * f * k),
                        fill=float(fill), conf=float(conf)))
    return out


SURE = .55


def automatic(colour, normal):
    """(shapes, report) read from the picture alone."""
    shapes, notes = [], dict(rows=0., cols=0., panels=[])
    W, H = colour.size
    if normal is not None and min(normal.size) > 16:
        sx, sy = W / normal.width, H / normal.height
        for axis, key, k in ((0, "rows", sy), (1, "cols", sx)):
            line, conf, body = bands(normal, axis)
            notes[key] = round(conf, 2)
            if conf >= SURE and body > .01:
                shapes.append({key: [[float(a * k), float(b * k)] for a, b in line]})
        if len(shapes) == 2:            # a grid of both would only be stairs: the surer one
            shapes = [shapes[0 if notes["rows"] >= notes["cols"] else 1]]
    for p in panels(colour, normal):
        notes["panels"].append(round(p["conf"], 2))
        if p["conf"] >= SURE:
            x0, y0, x1, y1 = p["rect"]
            deep = .11 * min(x1 - x0, y1 - y0)
            shapes.append(dict(panel=dict(rect=p["rect"]), profile=[[0, 0], [1.5, -1.5], [1.5, -deep]]))
    return shapes, notes


def shapes_of(name, colour, normal, known):
    """Shapes of a texture and where they come from: drawn, automatic or flat."""
    if name in known.get("shapes", {}):
        return known["shapes"][name], "drawn"
    if "_blend_" in name or any(re.search(p, name) for p in known.get("flat", ())):     # blends: ground, cliffs
        return [], "flat"
    shapes, notes = automatic(colour, normal)
    return shapes, "automatic" if shapes else "nothing"


def data():
    return json.loads(DATA.read_text()) if DATA.is_file() else {}


def key(name):
    """Texture name of a material: the same for a map's own copy and the shared one."""
    return re.sub(r"^(MI|M|W)_", "", name).removesuffix("_Blend")


def height_image(cells, size, scale=1.):
    """Rasterised kit: for the sheets and for map_walls.py."""
    W, H = int(round(size[0] * scale)), int(round(size[1] * scale))
    out = np.zeros((H, W), "f")
    for p, h in cells:
        if abs(p @ h[:2] + h[2]).max() < 1e-6:
            continue
        q = p * scale
        x0, y0 = np.maximum(np.floor(q.min(0)).astype(int), 0)
        x1, y1 = np.minimum(np.ceil(q.max(0)).astype(int), (W, H))
        if x1 <= x0 or y1 <= y0:
            continue
        gx, gy = np.meshgrid(np.arange(x0, x1) + .5, np.arange(y0, y1) + .5)
        ok = np.zeros(gx.shape, bool)       # even-odd: conform() leaves sides a hair from straight
        for (ax, ay), (bx, by) in zip(q, np.roll(q, -1, 0)):
            if ay != by:
                ok ^= ((ay > gy) != (by > gy)) & (gx < ax + (gy - ay) * (bx - ax) / (by - ay))
        v = (gx * h[0] + gy * h[1]) / scale + h[2]
        out[y0:y1, x0:x1][ok] = v[ok]
    return out
