#!/usr/bin/env python3
"""Snopy światła wszystkich map z ich własnych danych: Private/<Tag>Beams/beams.json (AshenBeams.h).

Źródła (klasy i wygląd: Unreal/Config/LightLib/beams.json, więc strojenie nie wymaga ponownego eksportu):
  snop      point_spotlight oryginału i dodatki naszej scenerii (ash04_*), zapalone na starcie
  okno      light_spot w barwie słońca mapy, skierowany w dół (światło z okien i otworów)
  reflektor wąski, mocny light_spot w dół, bez modelu lampy przy sobie
  otwor     mała plama słońca pod dachem: light_environment + geometria (okno, dziura w dachu)
  promien   models/fx/ray_of_lux na mapach, których AshenLightFx nie obsługuje ("frozen")

Nic nie jest wpisane ręcznie: nowa mapa = jedno uruchomienie. Wyjątki wyłącznie w beams.json ("maps").
Użycie: python3 -I Tools/beams.py <mapa>...|all [--private Private] [--report plik.json]
"""
import argparse, collections, json, math, os, re, struct, sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "Tools"), str(ROOT / "Tools/oryginal")]
import dane_lib
import beams_bsp
from light_lib import MAPS, tag_of

CONFIG = ROOT / "Unreal/Config/LightLib/beams.json"
PATTERNS = ROOT / "Unreal/Config/LightLib/patterns.json"
LAMP = re.compile(r"chandelier|lustre|spiderlight|lantern|applique|lightstaff|torch|firebrand|candle|fire|brazier|womblight|crystal")


def num(e, key, default=0.0):
    try:
        v = float(str(e.get(key, default)).split()[0])
        return v if math.isfinite(v) else default
    except (ValueError, IndexError):
        return default


def vec(e, key, default="0 0 0"):
    try:
        v = [float(x) for x in str(e.get(key, default)).split()]
    except ValueError:
        v = []
    return np.array(v[:3] if len(v) >= 3 else [float(x) for x in default.split()])


def ue(p):
    return [round(float((p[0] - 1408) * 2.54), 1), round(float((320 - p[1]) * 2.54), 1), round(float((p[2] + 416) * 2.54), 1)]


def forward(pitch, yaw):
    """Source direction; negative pitch of a light points down."""
    p, y = math.radians(pitch), math.radians(yaw)
    return np.array([math.cos(p) * math.cos(y), math.cos(p) * math.sin(y), math.sin(p)])


def light_value(e):
    v = [float(x) for x in e.get("_light", "255 255 255 200").split()]
    v = (v + [200.0] * 4)[:4] if len(v) >= 3 else [255.0, 255.0, 255.0, 200.0]
    hdr = num({"s": (e.get("_lightHDR", "1").split() or ["1"])[-1]}, "s", 1.0)
    return np.array(v[:3]), v[3] * (hdr if 0 < hdr <= 4 else 1.0)


def hue(rgb):
    top = max(rgb) or 1
    return [round(float((v / top) ** 1.4), 3) for v in rgb]


def row(kind, start, end, w0, w1, colour, k, ident):
    return dict(t=kind, a=ue(start), b=ue(end), w=[round(float(w0), 1), round(float(w1), 1)],
                c=colour, k=round(float(k), 3), id=ident)


def land(world, r, start, way, length, cfg):
    """Where a shaft ends. Meshes and entities have a length of their own and may stop in the
    air: a shaft mesh goes on to a surface close to its end. A far one means a floor which is
    not in the map's geometry (a hatch, a prop), so the mesh keeps its own end. h=1 ends on a surface, h=0 in the air
    (the material then fades it over its whole length)."""
    far = length * cfg["reach"] if r["t"] == "promien" else length + cfg["touch"]
    hit, sky = world.ray(start, way, far, skip=min(24.0, length * .5))
    touches = hit is not None and not sky
    if touches and r["t"] == "promien":
        length = max(hit, length)
        r["b"] = ue(start + way * length)
    r["h"] = int(touches)
    return r


class Report:
    def __init__(self):
        self.found, self.drawn = collections.Counter(), collections.Counter()
        self.skipped = collections.defaultdict(collections.Counter)

    def skip(self, kind, why):
        self.skipped[kind][why] += 1


def spotlights(world, rep, cfg):
    """point_spotlight: the beams the original draws itself."""
    out = []
    for index, e in enumerate(world.entities):
        if e.get("classname") != "point_spotlight":
            continue
        rep.found["snop"] += 1
        if not int(num(e, "spawnflags")) & 1:
            rep.skip("snop", "startuje zgaszony (stanu I/O nie przesyłamy)")
            continue
        if e.get("parentname"):
            rep.skip("snop", "przyczepiony do ruchomej encji")
            continue
        start = vec(e, "origin")
        a = vec(e, "angles")
        way = forward(-a[0], a[1])          # entity pitch: positive is down
        length = num(e, "spotlightlength", 500)
        hit, _ = world.ray(start, way, length, skip=12.0)
        length = min(length, hit or length)
        if length < cfg["min_length"]:
            rep.skip("snop", "ściana tuż przed źródłem")
            continue
        width = num(e, "spotlightwidth", 50) * 2.54
        w0 = max(width, 30.0)
        w1 = w0 + min(max(length * 2.54 * .08, 25.0), 140.0)
        colour = [round(float(v), 3) for v in np.clip(vec(e, "rendercolor", "255 255 255") / 255, 0, 1)]
        strength = num(e, "renderamt", 255) / 255 * min(num(e, "HDRColorScale", 1.0), 2.0)
        out.append((row("snop", start + way * 4, start + way * length, w0, w1, colour, strength, index), start, way, length))
    return out


def near_static(world, point, radius, pattern):
    return any(pattern.search(m.rsplit("/", 1)[-1]) and np.linalg.norm(p - point) < radius for m, p, _ in world.static)


def spot_lights(world, rep, cfg, sun_rgb, beams, shafts):
    """light_spot used as window or roof light, and narrow strong reflectors."""
    out = []
    lamps = [vec(e, "origin") for e in world.entities
             if e.get("classname") in ("env_torch", "env_fire")
             or e.get("classname", "").startswith("prop_") and LAMP.search(e.get("model", "").lower().rsplit("/", 1)[-1])]
    for index, e in enumerate(world.entities):
        if e.get("classname") != "light_spot":
            continue
        rep.found["light_spot"] += 1
        rgb, bright = light_value(e)
        a = vec(e, "angles")
        pitch = num(e, "pitch", a[0]) or a[0]
        way = forward(pitch, a[1])
        cone = num(e, "_cone", 45)
        start = vec(e, "origin")
        spec = cfg["light_spot"]
        sunlike = sun_rgb is not None and np.abs(rgb / (rgb.max() or 1) - sun_rgb / (sun_rgb.max() or 1)).max() < spec["sun_match"]
        if way[2] > -spec["down"]:
            rep.skip("light_spot", "świeci poziomo albo w górę")
            continue
        if e.get("targetname") and int(num(e, "spawnflags")) & 1:
            rep.skip("light_spot", "startuje zgaszony (stanu I/O nie przesyłamy)")
            continue
        if bright < spec["bright"]:
            rep.skip("light_spot", "słabe światło wypełniające")
            continue
        if cone < spec["thin"]:
            rep.skip("light_spot", "igła 4°: snop rysuje para point_spotlight")
            continue
        if sunlike:
            kind = "okno"
        elif cone <= spec["reflector_cone"] and way[2] <= -spec["reflector_down"]:
            kind = "reflektor"
        else:
            rep.skip("light_spot", "nie okno (inna barwa niż słońce) i nie wąski reflektor w dół")
            continue
        if near_static(world, start, spec["lamp_radius"], LAMP) or any(np.linalg.norm(p - start) < spec["lamp_radius"] for p in lamps):
            rep.skip("light_spot", "światło lampy albo płomienia, nie snop")
            continue
        if any(np.linalg.norm(start - s) < spec["same"] and float(way @ d) > .8 for _, s, d, _ in beams):
            rep.skip("light_spot", "ten sam snop ma point_spotlight")
            continue
        if any(np.linalg.norm(start - p) < spec["same"] for p in shafts):
            rep.skip("light_spot", "ma własną siatkę ray_of_lux")
            continue
        reach = num(e, "_zero_percent_distance") or 4 * (num(e, "_fifty_percent_distance") or 100)
        length = min(spec["length"], max(reach, 192.0))
        hit, _ = world.ray(start, way, length, skip=8.0)
        length = min(length, hit or length)
        if length < cfg["min_length"] * 1.5:
            rep.skip("light_spot", "ściana tuż przed źródłem")
            continue
        outer = math.tan(math.radians(min(cone, 60.0)))
        w0 = min(max(outer * 60 * 2.54, 60.0), 160.0)
        w1 = min(max(outer * length * 2.54 * .9, w0 * 1.3), 340.0)
        strength = min(max(bright / 300.0, .5), 1.4)
        out.append((row(kind, start + way * 10, start + way * length, w0, w1, hue(rgb), strength, index), start, way, length))
    # The same window filled by several lights: keep the strongest.
    out.sort(key=lambda r: -r[0]["k"] * r[3])
    kept = []
    for item in out:
        _, start, way, _ = item
        if any(np.linalg.norm(start - s) < cfg["light_spot"]["same"] and float(way @ d) > .8 for _, s, d, _ in kept):
            rep.skip(item[0]["t"], "drugi taki sam tuż obok")
            continue
        kept.append(item)
    return kept


def sun_openings(world, rep, cfg, sun_travel, sun_rgb, others):
    """Patches of sun under a roof. Casting every floor sample towards the sun
    finds windows and holes without any hand-written place."""
    spec = cfg["otwor"]
    if sun_travel is None or not world.sky.any():
        return []
    toward = -sun_travel
    if toward[2] < spec["sun_height"]:
        rep.skip("otwor", "słońce prawie poziome")
        return []
    up = world.normals[:, 2] > .8
    floors = world.tris[up & ~world.sky]
    step = spec["step"]
    seen, samples = set(), []
    for tri in floors:
        low, high = tri[:, :2].min(axis=0), tri[:, :2].max(axis=0)
        xs = np.arange(math.ceil(low[0] / step), math.floor(high[0] / step) + 1)
        ys = np.arange(math.ceil(low[1] / step), math.floor(high[1] / step) + 1)
        if not len(xs) or not len(ys) or len(xs) * len(ys) > 40000:
            continue
        grid = np.stack(np.meshgrid(xs, ys, indexing="ij"), axis=-1).reshape(-1, 2)
        p = grid * step
        v0, v1, v2 = tri[0], tri[1] - tri[0], tri[2] - tri[0]
        det = v1[0] * v2[1] - v1[1] * v2[0]
        if abs(det) < 1e-6:
            continue
        d = p - v0[:2]
        u = (d[:, 0] * v2[1] - d[:, 1] * v2[0]) / det
        v = (v1[0] * d[:, 1] - v1[1] * d[:, 0]) / det
        inside = (u >= 0) & (v >= 0) & (u + v <= 1)
        for (i, j), uu, vv in zip(grid[inside], u[inside], v[inside]):
            z = v0[2] + uu * v1[2] + vv * v2[2]
            key = (int(i), int(j), int(round(z / 48)))
            if key not in seen:
                seen.add(key)
                samples.append((i * step, j * step, z + 4))
    if not samples:
        return []
    points = np.array(samples)
    sun = world.parallel(toward)
    _, sky = sun.hits(points)
    lit = points[sky]
    if not len(lit):
        return []
    roof, roof_sky = world.parallel((0, 0, 1)).hits(lit)
    lit = lit[(roof < spec["roof"]) & ~roof_sky]
    rep.found["otwor_probki"] += len(lit)
    # Clusters of neighbouring samples.
    cells = {(int(round(p[0] / step)), int(round(p[1] / step)), int(round(p[2] / 48))): n for n, p in enumerate(lit)}
    done, clusters = set(), []
    for key in cells:
        if key in done:
            continue
        stack, members = [key], []
        done.add(key)
        while stack:
            i, j, k = stack.pop()
            members.append(cells[(i, j, k)])
            for di in (-1, 0, 1):
                for dj in (-1, 0, 1):
                    for dk in (-1, 0, 1):
                        n = (i + di, j + dj, k + dk)
                        if n in cells and n not in done:
                            done.add(n)
                            stack.append(n)
        clusters.append(lit[members])
    side = sun.frame[:2]
    out = []
    for c in clusters:
        rep.found["otwor"] += 1
        if len(c) < spec["samples"][0]:
            rep.skip("otwor", "za mała plama (szczelina)")
            continue
        if len(c) > spec["samples"][1]:
            rep.skip("otwor", "duża otwarta przestrzeń, nie otwór")
            continue
        centre = c.mean(axis=0)
        flat = (c - centre) @ side.T
        half = np.ptp(flat, axis=0) / 2 + step / 2
        radius = float(np.hypot(*half))
        ring = np.array([centre + (side[0] * math.cos(t) * (half[0] + step) + side[1] * math.sin(t) * (half[1] + step))
                         for t in np.linspace(0, 2 * math.pi, 12, endpoint=False)])
        dist, sky = sun.hits(ring)
        wall = dist[np.isfinite(dist) & ~sky]
        if len(wall) < spec["ring"]:
            rep.skip("otwor", "plama bez obramowania (skraj dachu, nie otwór)")
            continue
        depth = float(np.median(wall))
        depth = min(depth, spec["length"])
        if depth < spec["depth"]:
            rep.skip("otwor", "przeszkoda tuż nad podłogą")
            continue
        top = centre + toward * depth
        # The middle of the opening has to reach the sky.
        free, is_sky = world.ray(centre + (0, 0, 4), toward)
        if not is_sky:
            rep.skip("otwor", "środek plamy nie widzi nieba")
            continue
        if any(np.linalg.norm(np.cross(s + d * np.clip((centre - s) @ d, 0, l) - centre, (0, 0, 1))) < spec["same"]
               and abs(float((s + d * l)[2] - centre[2])) < 160 for _, s, d, l in others):
            rep.skip("otwor", "w tym miejscu jest już snop z encji")
            continue
        width = min(max(2 * float(min(half)) * 2.54, 60.0), 260.0)
        out.append((row("otwor", top, centre, width, width * 1.15, hue(sun_rgb), min(.6 + depth / 900, 1.3), -len(out) - 1),
                    top, sun_travel, depth, len(c) * min(depth, 600)))
    out.sort(key=lambda r: -r[4])
    kept = []
    for item in out:
        end = item[1] + item[2] * item[3]
        if any(np.linalg.norm(end - (k[1] + k[2] * k[3])) < spec["same"] for k in kept):
            rep.skip("otwor", "drugi taki sam tuż obok")
            continue
        if len(kept) >= spec["count"]:
            rep.skip("otwor", "ponad limit otworów na mapę")
            continue
        kept.append(item)
    return [k[:4] for k in kept]


def mdl_points(path):
    """Vertices of a model (.vvd), model space."""
    try:
        data = dane_lib.vpk().get("mm/" + path[:-4] + ".vvd")
    except KeyError:
        return None
    count, start = struct.unpack_from("<i", data, 16)[0], struct.unpack_from("<i", data, 56)[0]
    return np.frombuffer(data, "<f4", count=count * 12, offset=start).reshape(-1, 12)[:, 4:7].astype(float)


def rotation(angles):
    pitch, yaw, roll = np.radians(angles)
    rz = np.array([[np.cos(yaw), -np.sin(yaw), 0], [np.sin(yaw), np.cos(yaw), 0], [0, 0, 1]])
    ry = np.array([[np.cos(pitch), 0, np.sin(pitch)], [0, 1, 0], [-np.sin(pitch), 0, np.cos(pitch)]])
    rx = np.array([[1, 0, 0], [0, np.cos(roll), -np.sin(roll)], [0, np.sin(roll), np.cos(roll)]])
    return rz @ ry @ rx


def shaft_list(world):
    """(model, origin, angles) of every ray_of_lux of the map."""
    out = [(m, p, a) for m, p, a in world.static if m.startswith("models/fx/ray_of_lux/")]
    for e in world.entities:
        m = e.get("model", "").lower().replace("\\", "/")
        if e.get("classname", "").startswith("prop_") and m.startswith("models/fx/ray_of_lux/") and e.get("StartDisabled") != "1":
            out.append((m, vec(e, "origin"), vec(e, "angles")))
    return out


def shafts(world, rep, cfg, frozen, sun_rgb, others):
    out = []
    listed = shaft_list(world)
    rep.found["promien"] += len(listed)
    if not frozen:
        if listed:
            rep.skipped["promien"]["rysuje AshenLightFx (oryginalna siatka)"] += len(listed)
        return out
    for index, (model, origin, angles) in enumerate(listed):
        points = mdl_points(model)
        if points is None:
            rep.skip("promien", "brak modelu w VPK")
            continue
        # The shaft meshes are slanted: a box axis lies flat. The highest
        # vertices are the window, the lowest the light on the floor.
        points = origin + points @ rotation(angles).T
        low, high = points[:, 2].min(), points[:, 2].max()
        upper = points[points[:, 2] >= high - (high - low) * .15]
        lower = points[points[:, 2] <= low + (high - low) * .15]
        top, bottom = upper.mean(0), lower.mean(0)
        way = bottom - top
        length = float(np.linalg.norm(way))
        if length < cfg["min_length"]:
            rep.skip("promien", "za krótki model")
            continue
        way /= length
        if any(np.linalg.norm(top - s) < 96 and float(way @ d) > .8 for _, s, d, _ in others):
            rep.skip("promien", "ten sam snop ma point_spotlight")
            continue
        wide = lambda cloud: float(np.ptp(cloud[:, :2], axis=0).max()) * 2.54
        w = min(max(wide(lower) * .6, 80.0), 260.0)
        narrow = min(max(wide(upper), 50.0), w)
        colour = hue(sun_rgb) if sun_rgb is not None else [1.0, .93, .8]
        out.append((row("promien", top, bottom, narrow, w, colour, 1.0, -1000 - index), top, way, length))
    return out


def build(name, private, cfg, patterns):
    tag = tag_of(name.upper())
    world = beams_bsp.Map(name)
    rep = Report()
    sun_travel = sun_rgb = None
    env = next((e for e in world.entities if e.get("classname") == "light_environment"), None)
    if env:
        a = vec(env, "angles")
        sun_travel = forward(num(env, "pitch", a[0]) or a[0], a[1])
        sun_rgb, _ = light_value(env)
    fixes = cfg.get("maps", {}).get(name.upper(), {})
    off = set(fixes.get("off", ()))
    spots = spotlights(world, rep, cfg)
    lux = [p for _, p, _ in shaft_list(world)]
    frozen = name.upper() in patterns["frozen"] and name != "l00"
    rays = shafts(world, rep, cfg, frozen, sun_rgb, spots)
    lamps = spot_lights(world, rep, cfg, sun_rgb, spots + rays, lux)
    holes = sun_openings(world, rep, cfg, sun_travel, sun_rgb, spots + rays + lamps)
    rows = []
    for item in spots + rays + lamps + holes:
        r = land(world, *item[:4], cfg)
        if r["id"] in off:
            rep.skip(r["t"], "wyłączony wyjątkiem w beams.json")
            continue
        rows.append(r)
        rep.drawn[r["t"]] += 1
    doc = dict(version=1, map=name.upper(), beams=rows)
    folder = private / f"{tag}Beams"
    folder.mkdir(parents=True, exist_ok=True)
    if folder.is_symlink() and private.resolve() != folder.resolve().parent:
        sys.exit(f"{folder} to dowiązanie: zapis trafiłby do innego drzewa")
    part = folder / "beams.json.part"
    part.write_text(json.dumps(doc, ensure_ascii=False))
    os.replace(part, folder / "beams.json")
    rep.found["w powietrzu"] = sum(not r["h"] for r in rows)
    return dict(map=name.upper(), found=rep.found, drawn=rep.drawn,
                skipped={k: dict(v) for k, v in rep.skipped.items()}, total=len(rows))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("maps", nargs="+")
    ap.add_argument("--private", default=str(ROOT / "Private"))
    ap.add_argument("--report")
    a = ap.parse_args()
    cfg = json.loads(CONFIG.read_text(encoding="utf-8"))
    patterns = json.loads(PATTERNS.read_text(encoding="utf-8"))
    report = []
    for m in MAPS if a.maps == ["all"] else [m.lower() for m in a.maps]:
        if m not in MAPS:
            sys.exit(f"nieznana mapa {m}")
        r = build(m, Path(a.private), cfg, patterns)
        report.append(r)
        print(f"{r['map']}: snopy {r['total']} {dict(r['drawn'])} znalezione {dict(r['found'])} pominięte "
              f"{ {k: sum(v.values()) for k, v in r['skipped'].items()} }", flush=True)
    if a.report:
        Path(a.report).write_text(json.dumps(report, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
