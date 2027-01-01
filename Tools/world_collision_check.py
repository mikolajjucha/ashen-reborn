#!/usr/bin/env python3
"""Sprawdzenie Private/Collision/<MAPA>.bin bez gry: tory gracza z nagrań i punkty z danych map.

  python3 -I Tools/world_collision_check.py track [--runs katalog] [--maps L00,...]
  python3 -I Tools/world_collision_check.py points [--maps ...] [--jobs 4]

Przemiatanie pudełka gracza liczone dokładnie (SAT: ściany, osie, krawędź x oś), jak w Source.
Jednostki Source; 1 cm = 0,3937 j.
"""
import argparse
import collections
import json
import math
import multiprocessing
import os
import re
import struct
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
CM = 1 / 2.54
TOL = CM                          # 1 cm
STAND, DUCK = np.array((16.0, 16.0, 36.0)), np.array((16.0, 16.0, 25.0))
AXES = np.eye(3)


# ---------- plik ----------
class Reader:
    def __init__(self, data):
        self.d, self.p = data, 0

    def get(self, fmt):
        v = struct.unpack_from("<" + fmt, self.d, self.p)
        self.p += struct.calcsize("<" + fmt)
        return v

    def str(self):
        n, = self.get("H")
        v = self.d[self.p:self.p + n].decode("utf-8")
        self.p += n
        return v

    def array(self, dtype, count):
        v = np.frombuffer(self.d, dtype, count, self.p)
        self.p += v.nbytes
        return v

    def hull(self):
        kind, contents, nv = self.get("BIH")
        verts = self.array("<f4", nv * 3).reshape(-1, 3).astype(float)
        faces = []
        for _ in range(self.get("H")[0]):
            nx, ny, nz, d, surface, k = self.get("4fHB")
            faces.append((np.array((nx, ny, nz)), d, surface, self.get("%dH" % k)))
        return dict(kind=kind, contents=contents, verts=verts, faces=faces)


def load(path):
    r = Reader(Path(path).read_bytes())
    magic, version, n = r.get("4sIH")
    assert magic == b"AWC1" and version == 1, path
    m = dict(surfaces=[r.str() for _ in range(n)])
    for key in ("solid", "water"):
        m[key] = [r.hull() for _ in range(r.get("I")[0])]
    m["meshes"] = []
    for _ in range(r.get("I")[0]):
        surface, nv = r.get("HI")
        verts = r.array("<f4", nv * 3).reshape(-1, 3).astype(float)
        nt, = r.get("I")
        m["meshes"].append((surface, verts, r.array("<u2", nt * 3).reshape(-1, 3)))
    m["ladders"] = [r.get("6fI") for _ in range(r.get("I")[0])]
    m["dismounts"] = [r.get("3f") for _ in range(r.get("I")[0])]
    ents = []
    for _ in range(r.get("I")[0]):
        number, hid = r.get("II")
        cls, name, model = r.str(), r.str(), r.str()
        *pose, flags, nb = r.get("6f2H")
        ents.append(dict(number=number, id=hid, cls=cls, name=name, model=model, origin=pose[:3],
                         angles=pose[3:], flags=flags, hulls=[r.hull() for _ in range(nb)]))
    m["entities"] = ents
    assert r.p == len(r.d), "nieprzeczytane bajty w %s" % path
    return m


def angle_matrix(angles):
    p, y, r = (math.radians(a) for a in angles)
    sp, cp, sy, cy, sr, cr = math.sin(p), math.cos(p), math.sin(y), math.cos(y), math.sin(r), math.cos(r)
    return np.array(((cp * cy, sp * sr * cy - cr * sy, sp * cr * cy + sr * sy),
                     (cp * sy, sp * sr * sy + cr * cy, sp * cr * sy - sr * cy),
                     (-sp, sr * cp, cr * cp)))


# ---------- płaszczyzny ----------
def planes_of(verts, normals, edges):
    """Normalne do SAT pudełko kontra wypukłe: ściany, ±osie, ±(krawędź x oś); każda styczna."""
    dirs = list(normals) + list(AXES) + list(-AXES)
    if len(edges):
        e = verts[edges[:, 1]] - verts[edges[:, 0]]
        c = np.cross(e[:, None, :], AXES[None, :, :]).reshape(-1, 3)
        length = np.linalg.norm(c, axis=1)
        c = c[length > 1e-6] / length[length > 1e-6, None]
        dirs += list(c) + list(-c)
    n = np.array(dirs)
    _, first = np.unique(np.round(n, 5), axis=0, return_index=True)
    n = n[np.sort(first)]
    d = (verts @ n.T).max(0)
    return np.column_stack((n, d))


class Solids:
    """Zbiór wypukłych brył i trójkątów z siatką do wyszukiwania."""
    CELL = 128.0

    def __init__(self):
        self.planes, self.lo, self.hi, self.tag = [], [], [], []
        self.grid = collections.defaultdict(list)

    def add(self, verts, normals, edges, tag):
        i = len(self.planes)
        self.planes.append(None)
        self.lazy = getattr(self, "lazy", [])
        self.lazy.append((verts, normals, edges))
        lo, hi = verts.min(0), verts.max(0)
        self.lo.append(lo)
        self.hi.append(hi)
        self.tag.append(tag)
        a, b = np.floor(lo / self.CELL).astype(int), np.floor(hi / self.CELL).astype(int)
        for x in range(a[0], b[0] + 1):
            for y in range(a[1], b[1] + 1):
                self.grid[(x, y)].append(i)

    def add_hull(self, hull, tag):
        edges = set()
        for _, _, _, ids in hull["faces"]:
            for a, b in zip(ids, ids[1:] + ids[:1]):
                edges.add((min(a, b), max(a, b)))
        self.add(hull["verts"], [f[0] for f in hull["faces"]], np.array(sorted(edges)), tag)

    def add_mesh(self, verts, tris, tag):
        for t in tris:
            v = verts[t]
            n = np.cross(v[1] - v[0], v[2] - v[0])
            n = n / np.linalg.norm(n)
            self.add(v, [n, -n], np.array(((0, 1), (1, 2), (2, 0))), tag)

    def freeze(self):
        self.lo, self.hi = np.array(self.lo).reshape(-1, 3), np.array(self.hi).reshape(-1, 3)
        return self

    def near(self, lo, hi):
        a, b = np.floor(lo[:2] / self.CELL).astype(int), np.floor(hi[:2] / self.CELL).astype(int)
        ids = set()
        for x in range(a[0], b[0] + 1):
            for y in range(a[1], b[1] + 1):
                ids.update(self.grid.get((x, y), ()))
        if not ids:
            return []
        ids = np.fromiter(ids, int)
        keep = np.all((self.lo[ids] <= hi) & (self.hi[ids] >= lo), axis=1)
        return ids[keep]

    def stacked(self, ids, half):
        for i in ids:
            if self.planes[i] is None:
                self.planes[i] = planes_of(*self.lazy[i])
        p = [self.planes[i] for i in ids]
        sizes = np.array([len(x) for x in p])
        start = np.concatenate(([0], np.cumsum(sizes)[:-1]))
        all_ = np.concatenate(p)
        return all_[:, :3], all_[:, 3] + np.abs(all_[:, :3]) @ half, start, sizes

    def depth(self, centre, half):
        """(głębokość, numer bryły) największego wejścia pudełka."""
        ids = self.near(centre - half, centre + half)
        if not len(ids):
            return 0.0, -1
        n, d, start, _ = self.stacked(ids, half)
        inside = np.minimum.reduceat(d - n @ centre, start)
        k = int(np.argmax(inside))
        return (float(inside[k]), int(ids[k])) if inside[k] > 0 else (0.0, -1)

    def sweep(self, a, b, half):
        """(ułamek drogi, numer bryły, normalna, startsolid) jak CM_ClipBoxToBrush (bez epsilonu)."""
        ids = self.near(np.minimum(a, b) - half, np.maximum(a, b) + half)
        if not len(ids):
            return 1.0, -1, None, False
        n, d, start, sizes = self.stacked(ids, half)
        d1, d2 = n @ a - d, n @ b - d
        out_start = d1 > -0.08                # nagrania mają 0,1 j.: dotyk to nie "w bryle"
        miss = out_start & (d2 >= d1 - 1e-9)                 # cała droga przed płaszczyzną
        miss |= out_start & (d2 > 1e-6)
        with np.errstate(divide="ignore", invalid="ignore"):
            f = d1 / (d1 - d2)
        enter = np.where(out_start & (d2 <= d1), f, -np.inf)
        leave = np.where((~out_start) & (d2 > 1e-6), f, np.inf)
        enter_max = np.maximum.reduceat(enter, start)
        leave_min = np.minimum.reduceat(leave, start)
        missed = np.logical_or.reduceat(miss, start)
        any_out = np.logical_or.reduceat(out_start, start)
        best, who, normal, solid = 1.0, -1, None, False
        for k in np.nonzero(~missed)[0]:
            if not any_out[k]:
                return 0.0, int(ids[k]), None, True
            if enter_max[k] > -np.inf and enter_max[k] <= leave_min[k] + 1e-9 and enter_max[k] < best:
                best, who = float(max(enter_max[k], 0.0)), int(ids[k])
                s, e = start[k], start[k] + sizes[k]
                normal = n[s + int(np.argmax(enter[s:e]))]
        return best, who, normal, solid


def entity_world_hulls(e):
    rot, origin = angle_matrix(e["angles"]), np.array(e["origin"])
    for h in e["hulls"]:
        yield dict(h, verts=h["verts"] @ rot.T + origin,
                   faces=[(rot @ n, d, s, ids) for n, d, s, ids in h["faces"]])


def scene(m):
    world, moving, water = Solids(), Solids(), Solids()
    for h in m["solid"]:
        world.add_hull(h, ("swiat", h["kind"]))
    for _, verts, tris in m["meshes"]:
        world.add_mesh(verts, tris, ("disp", 0))
    for e in m["entities"]:
        if e["cls"] == "func_water_analog":
            for h in entity_world_hulls(e):
                water.add_hull(h, ("woda", e["number"]))
        elif not e["flags"] & 1:
            for h in entity_world_hulls(e):
                moving.add_hull(h, ("encja", e["number"], e["cls"]))
    for h in m["water"]:
        water.add_hull(h, ("woda", -1))
    return world.freeze(), moving.freeze(), water.freeze()


# ---------- tory ----------
def tracks(runs, wanted, pattern="play_*/l00.jsonl"):
    """{mapa: [odcinek: [(t, x, y, z, plik, q)]]} z l00.jsonl (punkt gracza = stopy)."""
    out = collections.defaultdict(list)
    # tylko sesje gry: klipy do renderów (kamera - 64 j.) nie są fizyką gracza
    for f in sorted(Path(runs).glob(pattern)):
        seg, key = [], None
        for line in open(f, errors="ignore"):
            try:
                d = json.loads(line)
                p, mp = d["player"], d["map"]
                t = d.get("t_ns") or int(d["q"]) * 16_666_667      # klipy nie mają czasu
            except (ValueError, KeyError):
                continue
            k = (mp, d.get("gen"))
            if k != key or (seg and (t - seg[-1][0] > 1e9 or math.dist(p, seg[-1][1:4]) > 100)):
                if seg and (not wanted or key[0] in wanted):
                    out[key[0]].append(seg)
                seg, key = [], k
            if not d.get("paused"):
                seg.append((t, p[0], p[1], p[2], str(f.parent.relative_to(runs)), d.get("q")))
        if seg and (not wanted or key[0] in wanted):
            out[key[0]].append(seg)
    return out


def near_ladder(m, p):
    for x0, y0, z0, x1, y1, z1, _ in m["ladders"]:
        a, b = np.array((x0, y0, z0)), np.array((x1, y1, z1))
        d = b - a
        t = min(1.0, max(0.0, float((p - a) @ d / (d @ d or 1.0))))
        q = a + d * t
        if math.hypot(p[0] - q[0], p[1] - q[1]) < 24 and min(z0, z1) - 8 < p[2] < max(z0, z1) + 8:
            return True
    return False


def probe(world, p, half):
    """(odstęp stóp nad podłożem w j. albo None, normalna, numer bryły, startsolid); próba od z+2."""
    for up in (2.0, 0.01):                  # niski strop: próba od samych stóp
        a = p + (0, 0, half[2] + up)
        b = p + (0, 0, half[2] - 96.0)
        f, who, normal, solid = world.sweep(a, b, half)
        if not solid:
            break
    if solid or who < 0:
        return None, None, who, solid
    return float(f * (96.0 + up) - up), normal, who, False


def check_map(job):
    name, segs, folder = job
    m = load(Path(folder) / (name + ".bin"))
    world, moving, water = scene(m)
    seen = {}
    count = collections.Counter()
    gaps, still, depths, steps, sweeps = [], [], [], [], []
    worst = []
    for seg in segs:
        previous = None
        for i, s in enumerate(seg):
            p = np.array(s[1:4])
            before = np.array(seg[i - 1][1:4]) if i else None
            after = np.array(seg[i + 1][1:4]) if i + 1 < len(seg) else None
            resting = (before is not None and after is not None and np.linalg.norm(before - p) < 0.01
                       and np.linalg.norm(after - p) < 0.01)
            count["probki"] += 1
            key = tuple(np.round(p, 2))
            if key in seen:
                result = seen[key]
            else:
                half = STAND
                depth, who = world.depth(p + (0, 0, half[2]), half)
                duck = False
                if depth > TOL:
                    d2, w2 = world.depth(p + (0, 0, DUCK[2]), DUCK)
                    if d2 < depth - 0.05:
                        half, depth, who, duck = DUCK, d2, w2, True
                t0 = time.perf_counter()
                gap, normal, ground, solid = probe(world, p, half)
                sweeps.append(time.perf_counter() - t0)
                mgap, _, mwho, msolid = probe(moving, p, half)
                mdepth, mw = moving.depth(p + (0, 0, half[2]), half)
                wet = water.depth(p + (0, 0, 1.0), np.array((0.5, 0.5, 0.5)))[0] > 0
                result = (half, depth, who, gap, ground, normal, mgap, mwho, mdepth, mw, wet, duck, msolid)
                seen[key] = result
            half, depth, who, gap, ground, normal, mgap, mwho, mdepth, mw, wet, duck, msolid = result
            if duck:
                count["kucki"] += 1
            on_entity = (mgap is not None and abs(mgap) <= 2.5 and (gap is None or mgap <= gap + TOL)) or mdepth > TOL
            if near_ladder(m, p):
                cat = "drabina"
            elif wet:
                cat = "woda"
            elif gap is not None and -TOL <= gap <= TOL:
                cat = "podloze_1cm"
                steps.append((s[4], i, p[2]))
            elif on_entity:
                cat = "encja_ruchoma"
            elif gap is None or gap > 2.5:
                cat = "powietrze"
            else:
                cat = "przy_podlozu_1-6cm" if gap > 0 else "w_podlozu"
            count[cat] += 1
            if resting:
                count["stoi"] += 1
                count["stoi_" + cat] += 1
                if cat not in ("drabina", "woda", "encja_ruchoma"):
                    still.append(gap if gap is not None else 999.0)
                    if gap is None or abs(gap) > TOL:
                        worst.append((abs(gap) if gap is not None else 999.0, "stoi", s, gap, ground))
            if gap is not None and -2.5 < gap < 2.5 and cat not in ("drabina", "woda", "encja_ruchoma"):
                gaps.append(gap)
            depths.append(depth)
            if depth > TOL and cat != "drabina":
                count["w_scianie"] += 1
                worst.append((depth, "wejscie", s, depth, who))
    for g in (gaps, still):
        g.sort()
    stats = dict(map=name, count=dict(count), unique=len(seen),
                 near=summary(gaps), still=summary(still), depth=summary(sorted(depths)),
                 sweep_ms=1000 * float(np.median(sweeps)) if sweeps else 0)
    # najgorsze miejsca: po jednym na okolice 64 j.
    picked, where, per_kind = [], [], collections.Counter()
    for value, kind, s, raw, who in sorted(worst, key=lambda w: -w[0]):
        if per_kind[kind] >= 8:
            continue
        p = np.array(s[1:4])
        if any(np.linalg.norm(p - q) < 96 and k == kind for q, k in where):
            continue
        where.append((p, kind))
        per_kind[kind] += 1
        tag = world.tag[who] if who is not None and who >= 0 else None
        picked.append(dict(kind=kind, cm=round(value * 2.54, 1), pos=[round(float(v), 1) for v in p],
                           run=s[4], q=s[5], hull=str(tag),
                           box=[np.round(world.lo[who]).tolist(), np.round(world.hi[who]).tolist()] if tag else None))
    stats["worst"] = picked
    return stats


def summary(values):
    if not values:
        return dict(n=0)
    a = np.abs(np.array(values)) * 2.54
    return dict(n=len(a), med=round(float(np.median(a)), 3), p95=round(float(np.percentile(a, 95)), 3),
                p99=round(float(np.percentile(a, 99)), 3), max=round(float(a.max()), 2),
                within_1cm=round(float((a <= 1.0).mean() * 100), 2))


# ---------- dane map bez nagrań ----------
def map_points(job):
    name, folder = job
    sys.path.insert(0, str(ROOT / "Tools/oryginal"))
    sys.path.insert(0, str(ROOT / "Tools"))
    import dane_lib
    import entlump
    m = load(Path(folder) / (name + ".bin"))
    world, moving, water = scene(m)
    lmp = entlump.loaded(name.lower())
    ents = (dane_lib.parse_entities(lmp[0].decode("latin1")) if lmp
            else dane_lib.Bsp(dane_lib.map_bytes(name.lower(), original=False)[0]).entities())
    groups = collections.defaultdict(list)
    for e in map(dane_lib.ed, ents):
        c = e.get("classname", "")
        if "origin" not in e:
            continue
        p = np.array([float(x) for x in e["origin"].split()])
        if c == "info_player_start":
            groups["start"].append((p, STAND, e))
        elif c == "info_node":
            groups["node"].append((p, np.array((13.0, 13.0, 36.0)), e))
        elif c.startswith("npc_") and c not in ("npc_furniture", "npc_template_maker", "npc_maker"):
            if not any(x in c for x in ("turret", "rat", "spider", "fish", "bird", "bat")):
                groups["npc"].append((p, np.array((13.0, 13.0, 36.0)), e))
    out = {}
    for key, points in groups.items():
        c = collections.Counter()
        bad = []
        for p, half, e in points:
            depth = world.depth(p + (0, 0, half[2] + 1.0), half - (0.1, 0.1, 0.1))[0]
            f, who, normal, solid = world.sweep(p + (0, 0, half[2] + 8.0), p + (0, 0, half[2] - 504.0), half)
            f2, who2, _, solid2 = moving.sweep(p + (0, 0, half[2] + 8.0), p + (0, 0, half[2] - 504.0), half)
            gap = None if solid or who < 0 else f * 512.0 - 8.0
            mgap = None if solid2 or who2 < 0 else f2 * 512.0 - 8.0
            if mgap is not None and (gap is None or mgap < gap):
                gap = mgap
                c["na_encji"] += 1
            c["n"] += 1
            if solid and depth > TOL:
                c["w_bryle"] += 1
                bad.append(("w bryle", round(depth * 2.54, 1), e.get("classname"), e["origin"]))
            elif gap is None:
                c["startsolid" if solid else "brak_podloza"] += 1
                bad.append(("brak podloza", 0, e.get("classname"), e["origin"]))
            elif gap <= 2.0:
                c["do_5cm"] += 1
            elif gap <= 24.0:
                c["do_61cm"] += 1
            else:
                c["wyzej"] += 1
        out[key] = dict(c, przyklady=bad[:4])
    zero = sum(1 for h in m["solid"] if len(h["verts"]) < 4)
    return dict(map=name, hulls=len(m["solid"]), tris=sum(len(t) for _, _, t in m["meshes"]),
                entities=len(m["entities"]), degenerate=zero, points=out)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("what", choices=("track", "points"))
    ap.add_argument("--maps")
    ap.add_argument("--runs", default=str(ROOT / "Runs"))
    ap.add_argument("--bins", default=str(ROOT / "Private/Collision"))
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--pattern", default="play_*/l00.jsonl", help="pliki z torem, względem --runs")
    ap.add_argument("--json")
    args = ap.parse_args()
    wanted = set(args.maps.split(",")) if args.maps else None
    if args.what == "track":
        t = tracks(args.runs, wanted, args.pattern)
        jobs = [(k, v, args.bins) for k, v in sorted(t.items())]
        fn = check_map
    else:
        names = sorted(wanted) if wanted else sorted(p.stem for p in Path(args.bins).glob("*.bin"))
        jobs = [(n, args.bins) for n in names]
        fn = map_points
    with multiprocessing.Pool(max(1, min(args.jobs, 6, len(jobs)))) as pool:
        results = pool.map(fn, jobs, chunksize=1)
    text = json.dumps(results, ensure_ascii=False, indent=1)
    if args.json:
        Path(args.json).write_text(text)
    print(text)


if __name__ == "__main__":
    main()
