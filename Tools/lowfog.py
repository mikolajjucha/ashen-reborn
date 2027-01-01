#!/usr/bin/env python3
"""Miejsca płatów niskiej mgły z danych mapy: Private/<Tag>LowFog/lowfog.json (AshenLowFog.h).

  woda      powierzchnie wody z BSP, do których gracz może podejść
  krypta    podłogi przy trumnach, kościach i nagrobkach (mapy podziemne)
  cmentarz  nagrobki pod gołym niebem (pozostałe mapy)
  dno       najniższe podłogi okolicy (mapy podziemne)
Klasa mapy: Private/<Tag>Lights/lib.json; barwa: mgła oryginału (Private/Far/far.json).
Nic nie jest wpisane ręcznie; wyjątki tylko w Unreal/Config/LightLib/lowfog.json.
Użycie: python3 -I Tools/lowfog.py <mapa>...|all [--private Private] [--out Private]
"""
import argparse, json, re, struct, sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "Tools"), str(ROOT / "Tools/oryginal")]
import beams_bsp
from light_lib import MAPS, tag_of

CONFIG = ROOT / "Unreal/Config/LightLib/lowfog.json"
GRAVE = re.compile(r"tomb|stele|headstone|grave(?!l)|coffin|sarco|bonescatacomb")
STONE = re.compile(r"tomb|stele|headstone|grave(?!l)")


def ue(p):
    return [round(float((p[0] - 1408) * 2.54), 1), round(float((320 - p[1]) * 2.54), 1), round(float((p[2] + 416) * 2.54), 1)]


def points_of(world, names):
    out = []
    for e in world.entities:
        if e.get("classname", "").startswith(names) and e.get("origin"):
            out.append([float(v) for v in e["origin"].split()])
    return np.array(out).reshape(-1, 3)


def water_triangles(world):
    """Triangles of water surfaces seen from above."""
    vertices = np.frombuffer(world.lump(3), "<f4").reshape(-1, 3).astype(float)
    edges = np.frombuffer(world.lump(12), "<u2").reshape(-1, 2)
    surf = np.frombuffer(world.lump(13), "<i4")
    ring = vertices[edges[np.abs(surf), (surf < 0).astype(int)]]
    planes = np.frombuffer(world.lump(1), "<f4").reshape(-1, 5)[:, :3]
    faces, info, strings = world.lump(7), world.lump(6), world.lump(43)
    table = np.frombuffer(world.lump(44), "<i4")
    names = [strings[i:strings.index(b"\0", i)].decode("latin1").lower() for i in table]
    texdata = np.frombuffer(world.lump(2), "<i4").reshape(-1, 8)
    first, count = struct.unpack_from("<2i", world.lump(14), 44)
    out = []
    for index in range(first, first + count):
        plane, side, start, n, tid = struct.unpack_from("<HBxihh", faces, index * 56)
        data = struct.unpack_from("<i", info, tid * 96 + 92)[0]
        name = names[texdata[data][3]]
        up = planes[plane][2] * (-1 if side else 1)
        if "water" not in name or "waterfall" in name or n < 3 or up < .9:
            continue
        p = ring[start:start + n]
        out += [(p[0], p[k], p[k + 1]) for k in range(1, n - 1)]
    return np.array(out).reshape(-1, 3, 3)


def samples(tris, step):
    """Grid points on near horizontal triangles, one per cell and height."""
    seen, out = set(), []
    for a, b, c in tris:
        d = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
        if abs(d) < 1:
            continue
        low = np.ceil(np.minimum(np.minimum(a, b), c)[:2] / step).astype(int)
        high = np.floor(np.maximum(np.maximum(a, b), c)[:2] / step).astype(int)
        if (high < low).any():
            continue
        x, y = np.meshgrid(np.arange(low[0], high[0] + 1) * step, np.arange(low[1], high[1] + 1) * step)
        x, y = x.ravel(), y.ravel()
        u = ((x - a[0]) * (c[1] - a[1]) - (y - a[1]) * (c[0] - a[0])) / d
        v = ((b[0] - a[0]) * (y - a[1]) - (b[1] - a[1]) * (x - a[0])) / d
        ok = (u >= 0) & (v >= 0) & (u + v <= 1)
        z = a[2] + u * (b[2] - a[2]) + v * (c[2] - a[2])
        for p in zip(x[ok], y[ok], z[ok]):
            key = (int(p[0] // step), int(p[1] // step), int(round(p[2] / 32)))
            if key not in seen:
                seen.add(key)
                out.append(p)
    return np.array(out).reshape(-1, 3)


def near(points, others, flat, high):
    """Mask of points with one of the others within flat units and high in height."""
    ok = np.zeros(len(points), bool)
    for o in others:
        ok |= (np.hypot(points[:, 0] - o[0], points[:, 1] - o[1]) < flat) & (np.abs(points[:, 2] - o[2]) < high)
    return ok


def room(world, p):
    """Median free distance around a point, in Source units."""
    at = p + (0, 0, 40)
    out = []
    for turn in np.arange(8) * np.pi / 4:
        hit, sky = world.ray(at, np.array([np.cos(turn), np.sin(turn), 0.0]), 1200.0, skip=1.0)
        out.append(hit if hit is not None else 1200.0)
    return float(np.median(out))


def colour_of(far, name):
    for row in far.get("maps", []):
        if row.get("map", "").lower() == name.lower() and row.get("fog"):
            return [int(v) for v in row["fog"]["color"]]
    return [60, 66, 72]


def build(name, private, out, config, far):
    places = config["places"]
    title = name.upper()
    fixes = config["maps"].get(title, {})
    tag = tag_of(title)
    folder = out / f"{tag}LowFog"
    kind = fixes.get("class")
    lib = private / f"{tag}Lights/lib.json"
    if not kind and lib.is_file():
        kind = json.loads(lib.read_text()).get("class")
    volumes = []
    if not fixes.get("off"):
        world = beams_bsp.Map(name)
        up = world.parallel((0.0, 0.0, 1.0))
        nodes = points_of(world, ("info_node", "info_player_start", "npc_"))
        exclude = fixes.get("exclude", [])

        def allowed(p, r):
            return not any(x0 - r < p[0] < x1 + r and y0 - r < p[1] < y1 + r for x0, y0, x1, y1 in exclude)

        graves = [p for m, p, _ in world.static if GRAVE.search(m.rsplit("/", 1)[-1])]
        stones = [p for m, p, _ in world.static if STONE.search(m.rsplit("/", 1)[-1])]
        for e in world.entities:
            model = e.get("model", "").lower().rsplit("/", 1)[-1]
            if e.get("classname", "").startswith("prop_") and e.get("origin") and GRAVE.search(model):
                graves.append(np.array([float(v) for v in e["origin"].split()]))
                if STONE.search(model):
                    stones.append(graves[-1])

        found = []   # (kind, score, point)
        water = samples(water_triangles(world), 96)
        if len(water) and len(nodes):
            water = water[near(water, nodes, places["water_node"], 420)]
            if len(water):
                dist, _ = up.hits(water + (0, 0, 2))
                for p in water[dist > 48]:
                    d = np.linalg.norm(nodes - p, axis=1).min()
                    found.append(("woda", -d, p))

        floor = np.empty((0, 3))
        if len(nodes):
            flat = np.abs(world.normals[:, 2]) > .85
            floor = samples(world.tris[flat & ~world.sky], 64)
            floor = floor[near(floor, nodes, places["node"], 140)]
        if len(floor):
            dist, sky = up.hits(floor + (0, 0, 2))
            keep = (dist > 88) & (np.isfinite(dist) | sky)
            floor, dist, sky = floor[keep], dist[keep], sky[keep]
        if len(floor):
            under = kind in places["underground"]
            open_sky = sky | (dist > 600)          # dachy i skybox daleko nad głową
            if under:
                for p in floor:
                    close = sum(np.hypot(*(g - p)[:2]) < 220 and abs(g[2] - p[2]) < 160 for g in graves)
                    if close >= 2:
                        found.append(("krypta", close, p))
                for i, p in enumerate(floor):
                    flatd = np.hypot(floor[:, 0] - p[0], floor[:, 1] - p[1])
                    around = floor[flatd < 500]
                    around = around[np.abs(around[:, 2] - p[2]) < 320]
                    level = ((flatd < 200) & (np.abs(floor[:, 2] - p[2]) < 24)).sum()
                    if p[2] - around[:, 2].min() <= 40 and level >= 10:
                        found.append(("dno", level + (p[2] < np.median(around[:, 2]) - 40) * 30, p))
            else:
                for p in floor[open_sky]:
                    close = sum(np.hypot(*(g - p)[:2]) < 260 and abs(g[2] - p[2]) < 160 for g in stones)
                    if close >= 2:
                        found.append(("cmentarz", close, p))

        limit, quota = places["limit"], places["quota"]
        groups = {k: sorted((f for f in found if f[0] == k), key=lambda f: (-f[1], f[2][0], f[2][1]))
                  for k in ("woda", "krypta", "cmentarz", "dno")}
        rooms = {}

        def take(group, most):
            got = 0
            for _, _, p in groups[group]:
                if len(volumes) >= limit or got >= most:
                    break
                if any(np.linalg.norm(p - v["src"]) < places["spacing"] for v in volumes):
                    continue
                key = tuple(np.round(p).astype(int))
                size = rooms.setdefault(key, room(world, p))
                if size < 80:
                    continue
                radius = float(np.clip(size * 1.15, 130, 300))
                if not allowed(p, radius):
                    continue
                volumes.append(dict(src=p, kind=group, radius=radius))
                got += 1

        take("woda", quota["woda"])
        take("krypta", quota["groby"])
        take("cmentarz", quota["groby"])
        take("dno", limit)
        take("woda", limit)

    folder.mkdir(parents=True, exist_ok=True)
    doc = dict(version=1, map=title, **{"class": kind}, color=colour_of(far, title),
               volumes=[dict(t=v["kind"], p=ue(v["src"]), r=round(v["radius"] * 2.54, 1),
                             source=[round(float(c), 1) for c in v["src"]]) for v in volumes])
    (folder / "lowfog.json").write_text(json.dumps(doc, ensure_ascii=False, separators=(",", ":")) + "\n")
    count = {}
    for v in volumes:
        count[v["kind"]] = count.get(v["kind"], 0) + 1
    print(f"{title:7} {str(kind):12} płaty {len(volumes):2} {count}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("maps", nargs="+")
    parser.add_argument("--private", default=str(ROOT / "Private"))
    parser.add_argument("--out")
    a = parser.parse_args()
    private = Path(a.private)
    config = json.loads(CONFIG.read_text())
    far = json.loads((private / "Far/far.json").read_text())
    for name in (MAPS if a.maps == ["all"] else [m.lower() for m in a.maps]):
        build(name, private, Path(a.out or a.private), config, far)


if __name__ == "__main__":
    main()
