"""Export half of Tools/break_kits.py (see there)."""
import io
import json
import os
import struct
import sys
import time
import zlib
from collections import Counter
from pathlib import Path

import numpy as np
from PIL import Image

import actors
import break_geom as geom
import l00_shards as shards
import mesh
import model
from break_kits import CM, OUT, PRIVATE, WANTED
sys.path.append(str(Path(__file__).resolve().parents[1] / "Bridge"))
from levels import LEVELS  # noqa: E402

UNIT3 = CM ** 3                      # cm3 in one Source unit cubed
BUDGET = {"ceramic": 6000, "glass": 3000, "bone": 2600, "stone": 2600, "soft": 900}
SMALL_BUDGET = 1500                  # plates, cups, bowls


class Materials:
    """Original textures outside, own rough materials on the break."""

    def __init__(self, f):
        self.f, self.cache, self.plain, self.colour = f, {}, {}, {}
        rng = np.random.default_rng(5)
        grain = np.zeros((256, 256))
        for size, weight in ((8, .35), (32, .35), (128, .3)):
            small = Image.fromarray((rng.random((size, size)) * 255).astype("uint8"))
            grain += np.asarray(small.resize((256, 256), Image.Resampling.BICUBIC), float) / 255. * weight
        grain = np.clip(.88 + (grain - grain.mean()) * .6, 0, 1)
        self.grain = mesh.enc(Image.fromarray((grain * 255).astype("uint8")).convert("RGB"))
        gy, gx = np.gradient(grain)
        n = np.stack([-gx * 9, -gy * 9, np.ones_like(gx)], 2)
        n /= np.linalg.norm(n, axis=2, keepdims=True)
        self.bumps = mesh.enc(Image.fromarray(((n * .5 + .5) * 255).astype("uint8")))
        self.rough = mesh.enc(Image.new("RGB", (4, 4), (255, 235, 0)))    # occlusion, roughness, metal

    def _bake(self, key, pair, substrate):
        if key not in self.cache:
            name = "BK%d" % len(self.cache)
            if pair:
                index = mesh.bake(self.f, name, *pair, n=1024, exact=True,
                                  substrate=None if pair[0].info.get("ashen_surface") else substrate)
                rgb = np.asarray(pair[0].convert("RGB").resize((32, 32)), float) / 255.
            else:
                index = mesh.bake(self.f, name, n=512, substrate=substrate)
                rgb = np.asarray(Image.open(Path(os.environ["RB_PBR"]) / (substrate + "-Diffuse.jpg"))
                                 .convert("RGB").resize((32, 32)), float) / 255.
            self.cache[key] = index
            self.colour[index] = rgb.reshape(-1, 3).mean(0)
        return self.cache[key]

    def model(self, label, dirs, path):
        pair = actors.original(label, dirs)
        key = (label, tuple(dirs)) if pair else mesh.matkey(label + " " + path)
        return self._bake(key, pair, mesh.matkey(label + " " + path))

    def brush(self, name):
        """(material, uv scale, texture size) like Tools/entities_export.py."""
        name = mesh._cleanpath(name) or name
        pair = mesh._exact(name)
        index = self._bake(("brush", mesh.original_name(name)), pair, mesh.matkey(mesh.original_name(name)))
        real = pair[0] if pair else None
        return index, real.info.get("ashen_scale") if real else None, real.size if real else None

    def flat(self, rgb, rough, name=None):
        """One noise texture tinted to ``rgb`` (sRGB 0..1)."""
        rgb = np.round(np.clip(rgb, 0, 1) * 14) / 14
        key = (tuple(rgb.tolist()), rough)
        if key not in self.plain:
            f = self.f
            factor = [float(min(1., (c ** 2.2) / .76)) for c in rgb] + [1.]
            # The same set of maps as the baked materials: another set is
            # another shader permutation, drawn grey in the game.
            orm = f.texture("BKRough_ORM", self.rough)
            f.j["materials"].append({
                "name": "M_BKF%d" % len(self.plain), "doubleSided": True,
                "pbrMetallicRoughness": {"baseColorFactor": factor, "metallicFactor": 1,
                                         "roughnessFactor": rough,
                                         "baseColorTexture": {"index": f.texture("BKGrain_D", self.grain)},
                                         "metallicRoughnessTexture": {"index": orm}},
                "occlusionTexture": {"index": orm},
                "normalTexture": {"index": f.texture("BKGrain_N", self.bumps)}})
            self.plain[key] = len(f.j["materials"]) - 1
            self.colour[self.plain[key]] = rgb
        return self.plain[key]

    def glass(self, index, alpha):
        key = ("glass", index, alpha)
        if key not in self.plain:
            m = json.loads(json.dumps(self.f.j["materials"][index]))
            m["name"] = "M_Glass_%d" % len(self.plain)
            p = m["pbrMetallicRoughness"]
            p.update(metallicFactor=0, roughnessFactor=.06,
                     baseColorFactor=list(p.get("baseColorFactor", (1, 1, 1, 1)))[:3] + [alpha])
            m["alphaMode"] = "BLEND"
            self.f.j["materials"].append(m)
            self.plain[key] = len(self.f.j["materials"]) - 1
            self.colour[self.plain[key]] = self.colour.get(index, np.array([.6, .7, .7]))
        return self.plain[key]

    def broken(self, family, index):
        """Materials of the inner side and of the break of one surface."""
        colour = self.colour[index]
        if family == "glass":
            return {"inner": self.glass(index, .28), "break": self.glass(index, .7)}
        if family == "ceramic":
            body = colour * .45 + np.array([.80, .62, .48]) * .55
            return {"inner": self.flat(colour * .55 + body * .25, .85), "break": self.flat(body, .95)}
        if family == "bone":
            ivory = colour * .35 + np.array([.88, .81, .64]) * .65
            return {"inner": self.flat(ivory * .7, .8), "break": self.flat(ivory, .85)}
        if family == "wood":
            fresh = colour * .25 + np.array([.76, .58, .37]) * .75
            return {"inner": self.flat(fresh * .8, .85), "break": self.flat(fresh, .85)}
        if family == "soft":         # pale flesh of fruit, flour
            fresh = colour * .35 + np.array([.90, .84, .66]) * .65
            return {"inner": self.flat(fresh * .85, .7), "break": self.flat(fresh, .7)}
        fresh = np.clip(colour * 1.04, 0, 1)
        return {"inner": self.flat(colour, .95), "break": self.flat(fresh, .95)}


# ---------------------------------------------------------------- writing
class Kit:
    def __init__(self):
        self.f = actors.init()
        self.f.keep_names = True
        self.materials = Materials(self.f)
        self.names, self.families, self.table, self.failed = [], {}, [], []
        self.stats = Counter()

    def part(self, faces, slots, kind):
        """faces: (points, uv or None, material key); slots: key -> material."""
        points = np.array([face[0] for face in faces])
        middle = (points.reshape(-1, 3).min(0) + points.reshape(-1, 3).max(0)) * .5
        name = "H%04d" % len(self.names)
        self.names.append(name)
        actors.new(self.f, name)
        groups = {}
        for pts, uv, key in faces:
            smooth = uv is not None or key == "inner"
            groups.setdefault((slots.get(key, key), smooth), []).append((pts, uv))
        for (material, smooth), rows in groups.items():
            pos, uvs, inds, seen = [], [], [], {}
            for pts, uv in rows:
                if uv is None:
                    n = np.abs(np.cross(pts[1] - pts[0], pts[2] - pts[0]))
                    axes = [k for k in range(3) if k != int(n.argmax())]
                    uv = pts[:, axes] / 12.
                face = []
                for p, t in zip(pts, uv):
                    key = tuple(np.round(p, 3)) + tuple(np.round(t, 4)) if smooth else len(pos)
                    if key not in seen:
                        seen[key] = len(pos)
                        pos.append(p)
                        uvs.append(t)
                    face.append(seen[key])
                inds.append(face)
            self.f.part(mesh.gl(np.array(pos), middle), np.array(uvs), np.array(inds), material)
        return name, middle, len(faces)

    def family(self, key, family, parts, mass, surface, copies):
        """parts: (faces, slots, kind)."""
        good = []
        for faces, slots, kind in parts:
            vol = abs(geom.volume(faces))
            if vol < .02:
                self.stats["dropped_zero_volume"] += 1
                continue
            holes = geom.open_edges(faces)
            if holes:
                self.stats["open_parts"] += 1
                self.stats["open_edges"] += holes
            good.append((faces, slots, kind, vol))
        if len(good) < 2:
            raise ValueError("less than two parts")
        total = sum(row[3] for row in good)
        rows, tris = [], 0
        for faces, slots, kind, vol in good:
            name, middle, count = self.part(faces, slots, kind)
            tris += count
            rows.append(dict(mesh=name, kind=kind, mass=round(max(.01, mass * vol / total), 3),
                             friction=surface[0], bounce=surface[1], debris=False, fade=0,
                             at=[round(float(middle[0]) * CM, 2), round(float(-middle[1]) * CM, 2),
                                 round(float(middle[2]) * CM, 2)], yaw=0))
        self.families[key] = dict(family=family, copies=copies, hard=family not in ("bone", "wood", "soft"), directional=True, parts=rows)
        self.table.append((key, family, len(rows), tris, round(float(mass), 2)))

    def save(self):
        OUT.mkdir(exist_ok=True)
        (OUT / "ready.json").unlink(missing_ok=True)
        self.f.save(str(OUT / "Break.glb"))
        (OUT / "break.json").write_text(json.dumps(dict(version=1, meshes=self.names, families=self.families),
                                                   separators=(",", ":")))


# ---------------------------------------------------------------- models
def seeds_on(P, T, count, rng):
    """Points spread over the surface (farthest point of random samples)."""
    a = np.linalg.norm(np.cross(P[T[:, 1]] - P[T[:, 0]], P[T[:, 2]] - P[T[:, 0]]), axis=1)
    pick = rng.choice(len(T), size=400, p=a / a.sum())
    r = rng.random((400, 2))
    flip = r.sum(1) > 1
    r[flip] = 1 - r[flip]
    pts = P[T[pick, 0]] + r[:, :1] * (P[T[pick, 1]] - P[T[pick, 0]]) + r[:, 1:] * (P[T[pick, 2]] - P[T[pick, 0]])
    chosen = [pts[0]]
    dist = np.linalg.norm(pts - pts[0], axis=1)
    for _ in range(count - 1):
        # not exactly the farthest: sizes then differ, as in a real break
        i = rng.choice(len(pts), p=dist ** 4 / (dist ** 4).sum())
        chosen.append(pts[i])
        dist = np.minimum(dist, np.linalg.norm(pts - pts[i], axis=1))
    spacing = float(np.sqrt(a.sum() * .5 / count))
    return np.array(chosen), spacing


def wall_gap(P, T, rng, reach):
    """Median distance to the opposite side of a wall, None for single sheets."""
    N = geom.vertex_normals(P, T)
    pick = rng.choice(len(P), size=min(80, len(P)), replace=False)
    a, e1, e2 = P[T[:, 0]], P[T[:, 1]] - P[T[:, 0]], P[T[:, 2]] - P[T[:, 0]]
    gaps = []
    for i in pick:
        d = -N[i]
        h = np.cross(d, e2)
        det = (e1 * h).sum(1)
        ok = np.abs(det) > 1e-9
        inv = np.where(ok, 1. / np.where(ok, det, 1), 0)
        s = P[i] - a
        u = (s * h).sum(1) * inv
        q = np.cross(s, e1)
        v = (q @ d) * inv
        t = (q * e2).sum(1) * inv
        hit = ok & (u >= 0) & (v >= 0) & (u + v <= 1) & (t > .03) & (t < reach)
        if hit.any():
            gaps.append(t[hit].min())
    return float(np.median(gaps)) if len(gaps) > .3 * len(pick) else None


def see_through(xyz, uv, meshes, dirs, actors):
    """Share of the surface the cut-out texture leaves open (ribs)."""
    rng = np.random.default_rng(0)
    total = clear = 0.
    for label, faces in meshes:
        faces = np.asarray(faces)
        a = np.linalg.norm(np.cross(xyz[faces[:, 1]] - xyz[faces[:, 0]], xyz[faces[:, 2]] - xyz[faces[:, 0]]), axis=1)
        total += a.sum()
        pair = actors.original(label, dirs)
        cutoff = pair and pair[0].info.get("ashen_alpha")
        if not cutoff:
            continue
        alpha = np.asarray(pair[0].convert("RGBA"))[:, :, 3] / 255.
        r = rng.random((len(faces), 40, 2))
        over = r.sum(2) > 1
        r[over] = 1 - r[over]
        t = uv[faces]
        at = (t[:, None, 0] + r[:, :, :1] * (t[:, None, 1] - t[:, None, 0]) +
              r[:, :, 1:] * (t[:, None, 2] - t[:, None, 0])) % 1
        value = alpha[(at[:, :, 1] * (alpha.shape[0] - 1)).astype(int),
                      (at[:, :, 0] * (alpha.shape[1] - 1)).astype(int)]
        clear += (a * (value < cutoff).mean(1)).sum()
    return clear / max(total, 1e-9)


def cut_model(kit, key, family):
    _, _, vertices, meshes, dirs = model.data(key)
    xyz = np.asarray(vertices[:, 4:7], float)
    uv = np.asarray(vertices[:, 10:12], float)
    used = np.unique(np.concatenate([np.asarray(f).ravel() for _, f in meshes]))
    lo, hi = xyz[used].min(0), xyz[used].max(0)
    size = hi - lo
    span, centre = float(size.max()), (lo + hi) * .5
    materials = [kit.materials.model(label, dirs, key) for label, _ in meshes]
    if family == "glass":
        outer = {i: kit.materials.glass(m, .42) for i, m in enumerate(materials)}
    else:
        outer = dict(enumerate(materials))
    P0, T0, U0, M0 = geom.welded(xyz, uv, [(i, faces) for i, (_, faces) in enumerate(meshes)])
    slots = dict(kit.materials.broken(family, materials[int(np.bincount(M0).argmax())]))

    order = np.sort(size)
    width = float(max(size[0], size[1]))
    flat = size[2] < .3 * width
    jar = family == "ceramic" and size[2] > .75 * width and span > 6
    long_bone = family == "bone" and order[2] > 2.6 * order[1]
    budget = BUDGET[family]
    if family == "ceramic" and (flat or span < 12):
        budget = SMALL_BUDGET
    if family == "glass" and span < 6:
        budget = 1800
    count = {"ceramic": int(np.clip(8 + span / 2.5, 10, 15)), "glass": int(np.clip(13 + span / 2, 14, 24)),
             "bone": int(np.clip(4 + span / 4, 5, 8)), "stone": int(np.clip(9 + span / 10, 10, 15)),
             "soft": int(np.clip(2 + span / 5, 3, 6))}[family]
    if flat and family == "ceramic":
        count = 11
    mode = "shell" if family in ("ceramic", "glass") else "cone"
    masked = family == "bone" and see_through(xyz, uv, meshes, dirs, actors) > .1
    if masked:
        mode, long_bone = "shell", False
    towards = centre
    if family == "stone":            # a tall statue breaks towards its own axis
        c = P0.mean(0)
        spread, frame = np.linalg.svd(P0 - c, full_matrices=False)[1:]
        if spread[0] > 1.6 * spread[1]:
            towards = lambda p: c + frame[0] * ((p - c) @ frame[0])
    stack = len([c for c in geom.components([(tuple(t), None, 0) for t in T0]) if len(c) > 40]) >= 3
    if stack:                        # a pile of plates
        budget, count = 3200, 15
    elif mode == "shell" and not flat:
        P0, T0, U0, M0 = geom.outer_wall(P0, T0, U0, M0, span * .12)

    rng = np.random.default_rng(zlib.crc32(key.encode()))
    thickness = 0.
    if mode == "shell":
        thickness = .14 if family in ("glass", "bone") else float(np.clip(span * .028, .22, .75))
        gap = wall_gap(P0, T0, rng, thickness * 3)
        if gap:
            thickness = max(.07, min(thickness, gap * .45))

    length = span / (7. if budget > SMALL_BUDGET else 5.)
    cell = 0.
    best = None
    for attempt in range(9):
        rng = np.random.default_rng(zlib.crc32(key.encode()) + 1)
        P, T, U, M = geom.decimate(P0, T0, U0, M0, cell) if cell else (P0, T0, U0, M0)
        if len(T) < 8:
            break
        P, T, U, M = geom.subdivide(P, T, U, M, length)
        kinds = []
        if long_bone:
            c = P.mean(0)
            axis = np.linalg.svd(P - c, full_matrices=False)[2][0]
            t = (P - c) @ axis
            radius = float(np.median(np.linalg.norm(P - c - t[:, None] * axis, axis=1)))
            t = t + geom.noise(P / max(radius, .3), 3)[:, 0] * radius * .9
            pieces = 3 if span > 13 else 2
            cuts = np.linspace(t.min(), t.max(), pieces + 1)
            cuts[1:-1] += rng.uniform(-.08, .08, pieces - 1) * (t.max() - t.min())
            cells = [[t - cuts[i] + (1e3 if i == 0 else 0), cuts[i + 1] - t + (1e3 if i == pieces - 1 else 0)]
                     for i in range(pieces)]
            kinds = ["bone"] * pieces
        else:
            n = count - (3 if jar else 0)
            S, spacing = seeds_on(P, T, n, rng)
            Q = P + geom.noise(P / (spacing * .42), 11) * spacing * .24
            weights = np.zeros(n)
            if family == "stone":
                weights[rng.choice(n, 3, replace=False)] = spacing ** 2 * .7
            D = np.array([((Q - s) ** 2).sum(1) - w for s, w in zip(S, weights)])
            low, top = [], []
            cells = []
            if jar:
                zb = lo[2] + size[2] * .15
                zn = hi[2] - size[2] * .2
                height = Q[:, 2] + geom.noise(P / (spacing * .3), 5)[:, 0] * size[2] * .03
                low, top = [height - zb], [zn - height]
                angle = rng.uniform(0, np.pi)
                side = (Q[:, :2] - centre[:2]) @ np.array([np.cos(angle), np.sin(angle)])
                cells += [[zb - height], [height - zn, side], [height - zn, -side]]
                kinds += ["base", "neck", "neck"]
            cells += [low + top + [D[j] - D[i] for j in range(n) if j != i] for i in range(n)]
            kinds += [{"ceramic": "shard", "glass": "shard", "bone": "bone", "stone": "chunk", "soft": "piece"}[family]] * n
        weld, normals, split = geom.regions(P, T, U, M, cells)
        tagged = []
        for kind, tris in zip(kinds, split):
            if tris:
                tagged.append((kind, tris))
        if jar or long_bone:
            # the named pieces stay whole; only the wall is broken into islands
            kept = [tris for kind, tris in tagged if kind in ("base", "neck") or long_bone]
            wall = [tris for kind, tris in tagged if kind not in ("base", "neck") and not long_bone]
        else:
            kept, wall = [], [tris for _, tris in tagged]
        groups = [(("bone" if long_bone else ("base" if i == 0 else "neck")), t) for i, t in enumerate(kept)]
        if wall:
            near = max(thickness * 1.8, .25) if mode == "shell" else .35
            most = {"ceramic": 18 - len(kept), "glass": 28, "bone": 9, "stone": 16, "soft": 7}[family]
            kind = {"ceramic": "shard", "glass": "shard", "bone": "bone", "stone": "chunk", "soft": "piece"}[family]
            groups += [(kind, t) for t in geom.partition(weld, wall, near, most, .08 if family == "glass" else .2)]
        parts = []
        for k, (kind, tris) in enumerate(groups):
            if mode == "shell":
                faces = geom.shell(weld, normals, tris, thickness, outer, masked)
            elif long_bone:
                faces = geom.cone(weld, tris, outer, centre, 0., .3, radius, 20 + k, axis)
            else:
                faces = geom.cone(weld, tris, outer, towards, .72 if family == "stone" else .12,
                                  .3, span / 12, 20 + k)
            parts.append((faces, slots, kind))
        total = sum(len(p[0]) for p in parts)
        if best is None or total < best[0]:
            best = (total, parts)
        if total <= budget:
            break
        length *= 1.3
        cell = span / 34. if not cell else cell * 1.3
    if best is None:
        raise ValueError("no triangles")
    body = shards.solid(key)
    surface = kit.table_surfaces.get(body.get("surfaceprop", "default").lower(), kit.table_surfaces["default"])
    mass = float(body.get("mass", 0)) or float(np.clip(np.prod(size) * UNIT3 * .25 / 1000., .2, 60))
    return best[1], mass, (float(surface.get("friction", .7)), float(surface.get("elasticity", .2)))


# ---------------------------------------------------------------- brushes
class Brushes:
    """Convex brushes of the brush models of one map."""

    def __init__(self):
        self.planes = mesh.items(1, "4f4x")
        self.infos = mesh.items(6, "8f56xii")
        names = mesh.lump(43)
        names = [names[i:].split(b"\0")[0].decode("latin1").lower() for i, in mesh.items(44, "i")]
        self.tex = [(names[i], w, h) for i, w, h in mesh.items(2, "12xiii8x")]
        self.models = mesh.items(14, "9f4i")
        self.nodes = mesh.items(5, "3i20x")
        self.leafbrushes = np.frombuffer(mesh.lump(17), "<u2")
        self.brushes = mesh.items(18, "iii")
        self.sides = mesh.items(19, "Hhhh")
        raw = mesh.lump(10)
        version, = struct.unpack_from("<i", mesh.b, 8 + 10 * 16 + 8)
        step = 56 if version == 0 else 32
        self.leafs = [struct.unpack_from("<HH", raw, k + 24) for k in range(0, len(raw), step)]

    def of(self, index):
        """[(box of faces, planes)] of brush model ``index``."""
        row = self.models[index]
        found, stack = set(), [row[10]]
        while stack:
            node = stack.pop()
            if node >= 0:
                stack += [self.nodes[node][1], self.nodes[node][2]]
            else:
                first, count = self.leafs[-node - 1]
                found.update(int(x) for x in self.leafbrushes[first:first + count])
        lo, hi = np.array(row[0:3]), np.array(row[3:6])
        out = []
        for b in sorted(found):
            first, count, _ = self.brushes[b]
            faces = geom.box_faces(lo - 2, hi + 2)
            planes = []
            for plane, info, _, bevel in self.sides[first:first + count]:
                if bevel & 0xff:
                    continue
                n, d = np.array(self.planes[plane][:3], float), float(self.planes[plane][3])
                faces = geom.clip_convex(faces, n, d, int(info))
                planes.append((n, d))
                if not faces:
                    break
            if faces:
                out.append((faces, planes))
        return out


def solid_volume(faces):
    centre = np.mean([p for f in faces for p in f[0]], axis=0)
    total = 0.
    for pts, _, _ in faces:
        for i in range(1, len(pts) - 1):
            total += abs(np.dot(pts[0] - centre, np.cross(pts[i] - centre, pts[i + 1] - centre))) / 6.
    return total


def pane_cells(faces, lo, hi, rng):
    """Radial and ring cracks from near the middle of a thin brush."""
    size = hi - lo
    thin = int(size.argmin())
    a, b = [k for k in range(3) if k != thin]
    mid = (lo[thin] + hi[thin]) * .5
    half = min(size[thin] * .5, .15)
    axis = np.eye(3)[thin]
    faces = geom.clip_convex(faces, axis, mid + half, -1)
    faces = geom.clip_convex(faces, -axis, -(mid - half), -1)
    centre = (lo + hi) * .5
    centre[a] += rng.uniform(-.1, .1) * size[a]
    centre[b] += rng.uniform(-.1, .1) * size[b]
    small = float(min(size[a], size[b]))
    sectors = 11 if small > 30 else 8
    angles = np.linspace(0, 2 * np.pi, sectors, endpoint=False) + rng.uniform(-.25, .25, sectors)
    radii = (.16, .42) if small > 14 else (.3,)
    out = []
    for k in range(sectors):
        t0, t1 = angles[k], angles[(k + 1) % sectors]
        t1 += 2 * np.pi if t1 <= t0 else 0
        sector = faces
        for angle, sign in ((t0, -1.), (t1, 1.)):
            n = np.zeros(3)
            n[a], n[b] = -np.sin(angle) * sign, np.cos(angle) * sign
            sector = geom.clip_convex(sector, n, float(n @ centre), -1)
        if not sector:
            continue
        m = np.zeros(3)
        m[a], m[b] = np.cos((t0 + t1) * .5), np.sin((t0 + t1) * .5)
        rest = sector
        for radius in radii:
            d = float(m @ centre) + radius * small * rng.uniform(.75, 1.3) * np.cos((t1 - t0) * .5)
            inner = geom.clip_convex(rest, m, d, -1)
            rest = geom.clip_convex(rest, -m, -d, -1)
            if inner:
                out.append(inner)
        if rest:
            out.append(rest)
    return out


def board_cells(faces, lo, hi, rng):
    """Boards along the longest side, each snapped at a slant."""
    size = hi - lo
    long, wide = [int(k) for k in np.argsort(size)[::-1][:2]]
    strips = int(np.clip(round(size[wide] / 10.), 1, 4))
    pieces = int(np.clip(round(size[long] / 60.) + 1, 1, 3)) if size[long] > 24 else 1
    edges = np.linspace(lo[wide], hi[wide], strips + 1)
    out = []
    for i in range(strips):
        strip = geom.clip_convex(faces, np.eye(3)[wide], edges[i + 1], -1)
        strip = geom.clip_convex(strip, -np.eye(3)[wide], -edges[i], -1)
        for k in range(1, pieces):
            n = np.eye(3)[long] + np.eye(3)[wide] * rng.uniform(-.8, .8)
            n /= np.linalg.norm(n)
            point = (lo + hi) * .5
            point[long] = lo[long] + size[long] * (k + rng.uniform(-.25, .25)) / pieces
            point[wide] = (edges[i] + edges[i + 1]) * .5
            first = geom.clip_convex(strip, n, float(n @ point), -1)
            strip = geom.clip_convex(strip, -n, float(-n @ point), -1)
            if first:
                out.append(first)
        if strip:
            out.append(strip)
    return out


def stone_cells(faces, planes, count, rng):
    pts = np.array([p for f in faces for p in f[0]])
    lo, hi = pts.min(0), pts.max(0)
    inside = []
    for _ in range(200):
        x = rng.uniform(lo, hi, (64, 3))
        keep = np.all([x @ n <= d for n, d in planes], axis=0) if planes else np.ones(64, bool)
        inside += list(x[keep])
        if len(inside) > 300:
            break
    if len(inside) < count:
        return [faces], 1.
    inside = np.array(inside)
    seeds = [inside[0]]
    dist = np.linalg.norm(inside - inside[0], axis=1)
    for _ in range(count - 1):
        i = rng.choice(len(inside), p=dist ** 3 / (dist ** 3).sum())
        seeds.append(inside[i])
        dist = np.minimum(dist, np.linalg.norm(inside - inside[i], axis=1))
    spacing = float((solid_volume(faces) / count) ** (1 / 3))
    weights = np.zeros(count)
    weights[rng.choice(count, max(2, count // 4), replace=False)] = spacing ** 2 * .35
    out = []
    for i, s in enumerate(seeds):
        cell = faces
        for j, q in enumerate(seeds):
            if j == i or not cell:
                continue
            n = 2 * (q - s)
            scale = np.linalg.norm(n)
            d = (q @ q - s @ s + weights[i] - weights[j]) / scale
            cell = geom.clip_convex(cell, n / scale, float(d), -1)
        if cell:
            out.append(cell)
    return out, spacing


def cut_brush(kit, key, family, brushes, index):
    def drawn(tag):
        return tag is not None and 0 <= tag < len(brushes.infos) and not brushes.tex[brushes.infos[tag][-1]][0]\
            .startswith(("tools/", "effects/", "decals/", "sprites/"))

    rows = [row for row in brushes.of(index) if any(drawn(face[2]) for face in row[0])]
    if not rows:
        raise ValueError("no brushes")
    rng = np.random.default_rng(zlib.crc32(key.encode()))
    volumes = [solid_volume(f) for f, _ in rows]
    total = sum(volumes)
    # textures of the drawn sides; hidden sides get the commonest of them
    sides = {}
    for faces, _ in rows:
        for pts, _, tag in faces:
            if drawn(tag):
                sides[tag] = brushes.tex[brushes.infos[tag][-1]]
    common = Counter(v[0] for v in sides.values()).most_common(1)[0][0]
    main_tag = next(t for t, v in sides.items() if v[0] == common)
    baked = {name: kit.materials.brush(name) for name in sorted({v[0] for v in sides.values()})}
    main = baked[common][0]
    def window(tag):
        return any(word in sides[tag][0] for word in ("window", "glass"))

    glazed = [any(drawn(t) and window(t) for _, _, t in faces) for faces, _ in rows]
    if family == "glass" and not any(glazed):
        family = "wood"              # Source "glass" boards and bridges
    slots = kit.materials.broken(family, main)
    see = {}

    def textured(tag, tri):
        if tag == -1 or tag is None:
            return None, "break"
        tag = tag if tag in sides else main_tag
        name, w, h = sides[tag]
        material, scale, real = baked[name]
        if family == "glass" and window(tag):
            material = see.setdefault(material, kit.materials.glass(material, .42))
        t = np.array(brushes.infos[tag][:8]).reshape(2, 4)
        rescale = np.array(scale) * [w, h] / real if scale is not None else 1
        return (tri @ t[:, :3].T + t[:, 3]) / np.array([max(w, 1), max(h, 1)]) * rescale, material

    budget = int(np.clip(9 + total ** (1 / 3) / 7, 9, 15))
    parts = []
    for number, ((faces, planes), vol) in enumerate(zip(rows, volumes)):
        pts = np.array([p for f in faces for p in f[0]])
        lo, hi = pts.min(0), pts.max(0)
        share = vol / total
        if family == "wood" or (family == "glass" and not glazed[number]):
            for cell in board_cells(faces, lo, hi, rng):
                parts.append((geom.roughen(cell, planes, 7., .7, 7 + number, textured), slots, "board"))
        elif family == "glass":
            cells = pane_cells(faces, lo, hi, rng) if min(hi - lo) < .25 * max(hi - lo) and share > .05 else [faces]
            for cell in cells:
                parts.append((geom.roughen(cell, [], 1e9, 0, 1, textured), slots, "pane"))
        else:
            count = max(1, int(round(budget * share)))
            cells, spacing = stone_cells(faces, planes, count, rng) if count > 1 else ([faces], vol ** (1 / 3))
            for cell in cells:
                rough = geom.roughen(cell, planes, spacing * .5, spacing * .13, 7 + number, textured)
                parts.append((rough, slots, "chunk"))
    parts = parts[:40]
    density = {"wood": .6}.get(family, 2.5)
    mass = float(np.clip(total * UNIT3 * density / 1000., .5, 60. if family == "glass" else 400.))
    return parts, mass, {"glass": (.5, .2), "wood": (.7, .2)}.get(family, (.8, .15)), family


# ---------------------------------------------------------------- all
def export():
    root = Path(os.environ["RB_HOST"]).expanduser()
    if not (root / ".ashen-l00-sandbox").is_file():
        raise SystemExit("RB_HOST nie wskazuje oznaczonej lokalnej kopii")
    started = time.time()
    catalog = json.loads((PRIVATE / "CampaignGibs" / "catalog.json").read_text())
    models = catalog["models"]
    wanted, uses = {}, {}
    for tag, mapping in catalog["maps"].items():
        here = Counter(mapping.values())
        for key, count in here.items():
            family = WANTED.get(models.get(key, {}).get("material"))
            if family:
                wanted[key] = family
                uses[key] = max(uses.get(key, 0), count)
    only = os.environ.get("RB_KIT_ONLY")
    if only:
        wanted = {k: v for k, v in wanted.items() if any(x in k for x in only.split(","))}
    kit = Kit()
    kit.table_surfaces = shards.surfaces()

    def add(key, family, work, copies):
        try:
            parts, mass, surface, *other = work()
            family = other[0] if other else family
            kit.family(key, family, parts, mass, surface, copies)
        except Exception as e:
            import traceback
            kit.failed.append((key, "%s: %s" % (type(e).__name__, e)))
            if only:
                traceback.print_exc()

    for key in sorted(k for k in wanted if "/*" not in k):
        add(key, wanted[key], lambda: cut_model(kit, key, wanted[key]), min(uses[key], 2))
    print("modele: %d rodzin, %.0f s" % (len(kit.families), time.time() - started), flush=True)
    levels = {level.tag: level for level in LEVELS}
    for tag in sorted({k.split("/")[0] for k in wanted if "/*" in k}):
        mesh.b = (mesh.root / levels[tag].bsp).read_bytes()
        brushes = Brushes()
        for key in sorted(k for k in wanted if k.startswith(tag + "/*")):
            number = int(key.split("*")[1])
            add(key, wanted[key], lambda: cut_brush(kit, key, wanted[key], brushes, number), 1)
    for key, row in kit.families.items():     # lets the loader take one map's only
        row["maps"] = sorted(tag for tag, mapping in catalog["maps"].items() if key in mapping.values())
    kit.save()
    (OUT / "table.tsv").write_text("".join("%s\t%s\t%d\t%d\t%s\n" % row for row in kit.table))
    summary = dict(families=len(kit.families), meshes=len(kit.names), materials=len(kit.f.j["materials"]),
                   glb_mb=round((OUT / "Break.glb").stat().st_size / 1e6, 1),
                   seconds=round(time.time() - started), failed=kit.failed, **kit.stats)
    (OUT / "export.json").write_text(json.dumps(summary, indent=1))
    print(json.dumps(summary, indent=1))
