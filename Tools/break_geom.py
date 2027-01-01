"""Geometry of Tools/break_kits.py: jagged surface regions, closed solids from
them, convex solids cut by planes. Plain numpy, Source units."""
import numpy as np


# ---------------------------------------------------------------- noise
def _hash(i):
    x = (i[..., 0] * 374761393 + i[..., 1] * 668265263 + i[..., 2] * 1274126177) & 0xffffffff
    x = ((x ^ (x >> 13)) * 1103515245) & 0xffffffff
    return (x ^ (x >> 16)) / 0xffffffff * 2. - 1.


def noise(p, seed=0):
    """Smooth 3D vector noise in [-1,1], a function of position only."""
    p = np.atleast_2d(np.asarray(p, float))
    base = np.floor(p).astype(np.int64)
    f = p - base
    f = f * f * (3 - 2 * f)
    out = np.zeros((len(p), 3))
    for k in range(3):
        for dx in (0, 1):
            for dy in (0, 1):
                for dz in (0, 1):
                    w = ((f[:, 0] if dx else 1 - f[:, 0]) * (f[:, 1] if dy else 1 - f[:, 1]) *
                         (f[:, 2] if dz else 1 - f[:, 2]))
                    out[:, k] += w * _hash(base + np.array([dx, dy, dz]) + seed * 31 + k * 101)
    return out


# ---------------------------------------------------------------- mesh
class Weld:
    """Vertex ids by position."""

    def __init__(self, tol):
        self.tol, self.ids, self.p = tol, {}, []

    def __call__(self, p):
        key = tuple(np.floor(np.asarray(p) / self.tol + .5).astype(int).tolist())
        found = self.ids.get(key)
        if found is None:
            found = self.ids[key] = len(self.p)
            self.p.append(np.asarray(p, float))
        return found


def welded(xyz, uv, parts, tol=.02):
    """(positions, triangles[n,3], uv per corner[n,3,2], material[n])."""
    weld = Weld(tol)
    tris, uvs, mats, seen = [], [], [], set()
    for mat, faces in parts:
        for face in np.asarray(faces).reshape(-1, 3):
            ids = [weld(xyz[i]) for i in face]
            if len(set(ids)) < 3:
                continue
            key = tuple(sorted(ids))
            if key in seen:          # two-sided copy of the same triangle
                continue
            seen.add(key)
            tris.append(ids)
            uvs.append([uv[i] for i in face])
            mats.append(mat)
    return (np.array(weld.p), np.array(tris, int).reshape(-1, 3),
            np.array(uvs, float).reshape(-1, 3, 2), np.array(mats, int))


def decimate(P, T, U, M, cell):
    """Vertex clustering; the UVs stay per corner."""
    keys = np.floor(P / cell).astype(int)
    _, inverse = np.unique(keys, axis=0, return_inverse=True)
    inverse = inverse.ravel()
    count = np.bincount(inverse)
    Q = np.stack([np.bincount(inverse, P[:, k]) / count for k in range(3)], 1)
    T2 = inverse[T]
    good = (T2[:, 0] != T2[:, 1]) & (T2[:, 1] != T2[:, 2]) & (T2[:, 0] != T2[:, 2])
    _, first = np.unique(np.sort(T2, 1), axis=0, return_index=True)
    keep = np.zeros(len(T2), bool)
    keep[first] = True
    keep &= good
    return Q, T2[keep], U[keep], M[keep]


def subdivide(P, T, U, M, length, limit=5):
    """Split every edge longer than ``length``; neighbours stay conforming."""
    P = list(P)
    for _ in range(limit):
        mid = {}

        def split(a, b):
            if np.linalg.norm(P[a] - P[b]) <= length:
                return None
            key = (min(a, b), max(a, b))
            if key not in mid:
                mid[key] = len(P)
                P.append((P[a] + P[b]) * .5)
            return mid[key]

        T2, U2, M2, changed = [], [], [], False
        for tri, uv, mat in zip(T, U, M):
            m = [split(tri[i], tri[(i + 1) % 3]) for i in range(3)]
            n = sum(x is not None for x in m)
            if not n:
                T2.append(tri), U2.append(uv), M2.append(mat)
                continue
            changed = True
            mu = [(uv[i] + uv[(i + 1) % 3]) * .5 for i in range(3)]
            if n == 3:
                out = [(tri[0], m[0], m[2], uv[0], mu[0], mu[2]), (m[0], tri[1], m[1], mu[0], uv[1], mu[1]),
                       (m[2], m[1], tri[2], mu[2], mu[1], uv[2]), (m[0], m[1], m[2], mu[0], mu[1], mu[2])]
            else:
                # rotate so that edge 0 is split (and edge 1 when two are)
                for r in range(3):
                    if m[r] is not None and (n == 1 or m[(r + 1) % 3] is not None):
                        break
                a, b, c = (tri[(r + i) % 3] for i in range(3))
                ua, ub, uc = (uv[(r + i) % 3] for i in range(3))
                d, ud = m[r], mu[r]
                if n == 1:
                    out = [(a, d, c, ua, ud, uc), (d, b, c, ud, ub, uc)]
                else:
                    e, ue = m[(r + 1) % 3], mu[(r + 1) % 3]
                    out = [(d, b, e, ud, ub, ue), (a, d, e, ua, ud, ue), (a, e, c, ua, ue, uc)]
            for x, y, z, p, q, s in out:
                T2.append((x, y, z)), U2.append(np.array([p, q, s])), M2.append(mat)
        T, U, M = np.array(T2, int), np.array(U2), np.array(M2, int)
        if not changed:
            break
    return np.array(P), T, U, M


def outer_wall(P, T, U, M, reach):
    """Models with an inner surface: drop it (the shell gives the thickness).
    Inner = faces the upright axis, with a wall right behind and something in
    front."""
    a, e1, e2 = P[T[:, 0]], P[T[:, 1]] - P[T[:, 0]], P[T[:, 2]] - P[T[:, 0]]
    N = np.cross(e1, e2)
    N /= np.maximum(np.linalg.norm(N, axis=1, keepdims=True), 1e-12)
    C = P[T].mean(1)
    axis = (P.max(0) + P.min(0)) * .5

    def hit(o, d, far):
        h = np.cross(d, e2)
        det = (e1 * h).sum(1)
        ok = np.abs(det) > 1e-9
        inv = np.where(ok, 1. / np.where(ok, det, 1), 0)
        s = o - a
        u = (s * h).sum(1) * inv
        q = np.cross(s, e1)
        v = (q @ d) * inv
        t = (q * e2).sum(1) * inv
        return bool((ok & (u >= 0) & (v >= 0) & (u + v <= 1) & (t > .02) & (t < far)).any())

    keep = np.ones(len(T), bool)
    for i in range(len(T)):
        if abs(N[i, 2]) < .7 and (axis - C[i])[:2] @ N[i, :2] > 0:
            keep[i] = not (hit(C[i], -N[i], reach) and hit(C[i], N[i], 1e9))
    if keep.sum() < 8 or keep.mean() > .93:
        return P, T, U, M
    return P, T[keep], U[keep], M[keep]


def vertex_normals(P, T):
    n = np.cross(P[T[:, 1]] - P[T[:, 0]], P[T[:, 2]] - P[T[:, 0]])
    out = np.zeros_like(P)
    for k in range(3):
        np.add.at(out, T[:, k], n)
    return out / np.maximum(np.linalg.norm(out, axis=1, keepdims=True), 1e-12)


def _clip(poly, value):
    """Keep the side of a barycentric polygon where value@bary >= 0."""
    out = []
    d = [float(b @ value) for b in poly]
    for i, a in enumerate(poly):
        j = (i + 1) % len(poly)
        b, da, db = poly[j], d[i], d[j]
        if da >= 0:
            out.append(a)
        if (da >= 0) != (db >= 0):
            out.append(a + (b - a) * (da / (da - db)))
    return out


def regions(P, T, U, M, cells):
    """Split the surface. ``cells``: list of [constraint], a constraint being a
    value per vertex that is >= 0 inside (linear over each triangle, so the
    cuts of neighbouring regions meet exactly).
    Returns (weld, normals per weld id, [[(ids, uv, material)] per cell])."""
    normals = vertex_normals(P, T)
    weld = Weld(1e-3)
    N = {}
    out = [[] for _ in cells]
    for k, constraints in enumerate(cells):
        values = np.array(constraints)                   # [c, vertices]
        corner = values[:, T]                            # [c, tris, 3]
        inside = (corner.max(2) >= 0).all(0)
        full = (corner.min(2) >= 0).all(0)
        for t in np.nonzero(inside)[0]:
            poly = [np.array(r, float) for r in np.eye(3)]
            if not full[t]:
                for c in range(len(values)):
                    poly = _clip(poly, corner[c, t])
                    if len(poly) < 3:
                        break
            if len(poly) < 3:
                continue
            ids, uvs = [], []
            for bary in poly:
                i = weld(bary @ P[T[t]])
                if ids and (ids[-1] == i or ids[0] == i):
                    continue
                ids.append(i)
                uvs.append(bary @ U[t])
                if i not in N:
                    n = bary @ normals[T[t]]
                    N[i] = n / max(np.linalg.norm(n), 1e-12)
            for a in range(1, len(ids) - 1):
                tri = (ids[0], ids[a], ids[a + 1])
                if len(set(tri)) == 3:
                    out[k].append((tri, (uvs[0], uvs[a], uvs[a + 1]), int(M[t])))
    return weld, N, out


def area(weld, tris):
    if not tris:
        return 0.
    p = np.array([[weld.p[i] for i in t[0]] for t in tris])
    return float(np.linalg.norm(np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0]), axis=1).sum() * .5)


def components(tris):
    parent = {}

    def find(i):
        while parent.setdefault(i, i) != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for ids, _, _ in tris:
        a = find(ids[0])
        for i in ids[1:]:
            parent[find(i)] = a
    groups = {}
    for t in tris:
        groups.setdefault(find(t[0][0]), []).append(t)
    return list(groups.values())


def partition(weld, cells, near, most, least=.18):
    """Regions to parts: loose islands apart (walls closer than ``near`` stay
    together), crumbs merged into the neighbour they touch, at most ``most``."""
    parts = []
    for tris in cells:
        islands = components(tris)
        pts = [np.array([weld.p[i] for i in {v for t in isl for v in t[0]}]) for isl in islands]
        order = sorted(range(len(islands)), key=lambda i: -area(weld, islands[i]))
        mine = []
        for i in order:
            for part in mine:
                a, b = pts[i][::max(1, len(pts[i]) // 60)], part[1]
                if np.linalg.norm(a[:, None] - b[None, ::max(1, len(b) // 120)], axis=2).min() <= near:
                    part[0].extend(islands[i])
                    part[1] = np.vstack([b, pts[i]])
                    break
            else:
                mine.append([list(islands[i]), pts[i]])
        parts += [part[0] for part in mine]
    parts = [p for p in parts if p]
    total = sum(area(weld, p) for p in parts)
    while len(parts) > 2:
        sizes = [area(weld, p) for p in parts]
        small = int(np.argmin(sizes))
        if sizes[small] > least * total / len(parts) and len(parts) <= most:
            break
        mine = {v for t in parts[small] for v in t[0]}
        shared = [len(mine & {v for t in p for v in t[0]}) if i != small else -1 for i, p in enumerate(parts)]
        best = int(np.argmax(shared))
        if shared[best] <= 0:          # isolated: the closest part takes it
            c = np.mean([weld.p[v] for v in mine], axis=0)
            far = [np.linalg.norm(np.mean([weld.p[v] for t in p for v in t[0]], axis=0) - c)
                   if i != small else 1e18 for i, p in enumerate(parts)]
            best = int(np.argmin(far))
        parts[best] = parts[best] + parts[small]
        parts.pop(small)
    return parts


def boundary(tris):
    net = {}
    for ids, _, _ in tris:
        for i in range(3):
            a, b = ids[i], ids[(i + 1) % 3]
            if net.get((b, a), 0) > 0:
                net[(b, a)] -= 1
            else:
                net[(a, b)] = net.get((a, b), 0) + 1
    return [e for e, c in net.items() for _ in range(c)]


# A solid is a list of faces: (points[3,3], uv[3,2] or None, material key).
def shell(weld, N, tris, thickness, outer, both=False):
    """Surface patch with thickness: original outside, inner side, walls."""
    P = weld.p
    inner = {i: P[i] - N[i] * thickness for t in tris for i in t[0]}
    faces = []
    for ids, uv, mat in tris:
        a, b, c = ids
        faces.append((np.array([P[a], P[b], P[c]]), np.array(uv), outer[mat]))
        back = np.array([inner[a], inner[c], inner[b]])
        # a cut-out surface (ribs) must stay see-through from both sides
        faces.append((back, np.array(uv)[[0, 2, 1]], outer[mat]) if both else (back, None, "inner"))
    for a, b in boundary(tris):
        faces.append((np.array([P[b], P[a], inner[a]]), None, "break"))
        faces.append((np.array([P[b], inner[a], inner[b]]), None, "break"))
    return faces


def cone(weld, tris, outer, towards, pull, rough, scale, seed, axis=None):
    """Surface patch closed by a rough break towards one inner point."""
    P = weld.p
    faces = [(np.array([P[i] for i in ids]), np.array(uv), outer[mat]) for ids, uv, mat in tris]
    edges = boundary(tris)
    loops = components([((a, b, b), None, 0) for a, b in edges])
    for loop in loops:
        pairs = [(t[0][0], t[0][1]) for t in loop]
        ids = sorted({i for e in pairs for i in e})
        pts = np.array([P[i] for i in ids])
        apex = pts.mean(0)
        radius = float(np.linalg.norm(pts - apex, axis=1).mean())
        apex = apex + ((towards(apex) if callable(towards) else towards) - apex) * pull
        ring_at = pts + (apex - pts) * .5
        jag = noise(pts / max(scale, .1), seed)
        if axis is not None:      # a snapped bone: splinters along its length
            spike = noise(pts * 2.3 / max(scale, .1), seed + 7)[:, 0]
            ring_at = ring_at + axis * (spike * radius * 1.3)[:, None] + jag * radius * .18
            apex = apex + axis * noise(apex[None] * .9, seed + 3)[0, 0] * radius
        else:
            ring_at = ring_at + jag * radius * rough
        ring = dict(zip(ids, ring_at))
        for a, b in pairs:
            faces.append((np.array([P[b], P[a], ring[a]]), None, "break"))
            faces.append((np.array([P[b], ring[a], ring[b]]), None, "break"))
            faces.append((np.array([ring[b], ring[a], apex]), None, "break"))
    return faces


# ---------------------------------------------------------------- convex
def box_faces(lo, hi):
    x0, y0, z0 = lo
    x1, y1, z1 = hi
    c = lambda x, y, z: np.array([x, y, z], float)
    quads = [((-1, 0, 0), [c(x0, y0, z0), c(x0, y0, z1), c(x0, y1, z1), c(x0, y1, z0)]),
             ((1, 0, 0), [c(x1, y0, z0), c(x1, y1, z0), c(x1, y1, z1), c(x1, y0, z1)]),
             ((0, -1, 0), [c(x0, y0, z0), c(x1, y0, z0), c(x1, y0, z1), c(x0, y0, z1)]),
             ((0, 1, 0), [c(x0, y1, z0), c(x0, y1, z1), c(x1, y1, z1), c(x1, y1, z0)]),
             ((0, 0, -1), [c(x0, y0, z0), c(x0, y1, z0), c(x1, y1, z0), c(x1, y0, z0)]),
             ((0, 0, 1), [c(x0, y0, z1), c(x1, y0, z1), c(x1, y1, z1), c(x0, y1, z1)])]
    return [(pts, np.array(n, float), None) for n, pts in quads]


def clip_convex(faces, normal, dist, tag, eps=1e-4):
    """Keep normal.p <= dist. faces: (points, outward normal, tag)."""
    out, cut = [], []
    for pts, n, t in faces:
        d = np.array([normal @ p - dist for p in pts])
        keep = []
        for i in range(len(pts)):
            j = (i + 1) % len(pts)
            if d[i] <= eps:
                keep.append(pts[i])
                if d[i] >= -eps:
                    cut.append(pts[i])
            if (d[i] < -eps and d[j] > eps) or (d[i] > eps and d[j] < -eps):
                x = pts[i] + (pts[j] - pts[i]) * (d[i] / (d[i] - d[j]))
                keep.append(x)
                cut.append(x)
        if len(keep) >= 3 and (d < -eps).any():
            out.append((keep, n, t))
    if not out:
        return []
    uniq = []
    for p in cut:
        if not any(np.linalg.norm(p - q) < 10 * eps for q in uniq):
            uniq.append(p)
    if len(uniq) >= 3 and len(out) and any((np.array([normal @ p - dist for p in f[0]]) < -eps).any() for f in out):
        c = np.mean(uniq, axis=0)
        u = np.cross(normal, [0, 0, 1.] if abs(normal[2]) < .9 else [1., 0, 0])
        u /= np.linalg.norm(u)
        v = np.cross(normal, u)
        uniq.sort(key=lambda p: np.arctan2((p - c) @ v, (p - c) @ u))
        out.append((uniq, normal, tag))
    return out


def roughen(faces, planes, step, amp, seed, textured):
    """Convex piece to triangles; broken faces get finer and uneven. The shift
    depends on position only and stays in the planes of the original surface.
    ``textured(tag, points) -> (uv, material)``."""
    def move(P):
        D = noise(P / (step * 1.4), seed) * amp
        on = np.array([np.abs(P @ n - dist) < 2e-2 for n, dist in planes]).T if planes else np.zeros((len(P), 0))
        for i in np.nonzero(on.any(1))[0]:
            d, basis = D[i], []
            for k in np.nonzero(on[i])[0]:
                n = planes[k][0]
                for b in basis:
                    n = n - b * (n @ b)
                if np.linalg.norm(n) > 1e-6:
                    basis.append(n / np.linalg.norm(n))
            for b in basis:
                d = d - b * (d @ b)
            D[i] = d
        return P + D

    out = []
    for pts, normal, tag in faces:
        ring = []
        for i in range(len(pts)):
            a, b = pts[i], pts[(i + 1) % len(pts)]
            n = max(1, min(6, int(np.ceil(np.linalg.norm(b - a) / step - .25))))
            ring += [a + (b - a) * (k / n) for k in range(n)]
        centre = np.mean(ring, axis=0)
        inner = [(p + centre) * .5 for p in ring]
        tris = []
        m = len(ring)
        for i in range(m):
            j = (i + 1) % m
            tris += [(ring[i], ring[j], inner[j]), (ring[i], inner[j], inner[i]), (inner[i], inner[j], centre)]
        tris = np.array(tris)
        moved = move(tris.reshape(-1, 3)).reshape(-1, 3, 3) if amp else tris
        for tri, shifted in zip(tris, moved):
            uv, mat = textured(tag, tri)
            out.append((shifted, uv, mat))
    return out


# ---------------------------------------------------------------- checks
def volume(faces):
    p = np.array([f[0] for f in faces])
    c = p.reshape(-1, 3).mean(0)
    q = p - c
    return float((q[:, 0] * np.cross(q[:, 1], q[:, 2])).sum() / 6.)


def open_edges(faces, tol=2e-3):
    """Directed edges without their reverse: 0 for a closed solid."""
    weld = Weld(tol)
    net = {}
    for pts, _, _ in faces:
        ids = [weld(p) for p in pts]
        for i in range(3):
            a, b = ids[i], ids[(i + 1) % 3]
            if a != b:
                key, sign = ((a, b), 1) if a < b else ((b, a), -1)
                net[key] = net.get(key, 0) + sign
    return sum(abs(v) for v in net.values())
