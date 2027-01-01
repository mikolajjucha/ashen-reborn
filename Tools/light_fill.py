#!/usr/bin/env python3
"""Wypełnienie światłem odbitym z lightmap dla każdej mapy -> Private/<Tag>Lights/fill.bin (czyta AshenSky.h, RB_FILL=0 wyłącza).

Ta sama siatka i ten sam materiał co ulice L01/L02 (l01_street.py), ale także we wnętrzach i nocą:
  cel       = lightmapa × min(0,75 × L^-0,55, limit); limit = największe SetAutoExposureMax mapy (co najmniej 4),
              bo oryginał rozjaśnia ciemne miejsca ekspozycją, a UE ma ją stałą
  siatka    = cel minus światło, które w tym miejscu dają już lampy (lib.json) i słońce UE, z zasłanianiem przez ściany;
              najmniej 25% celu, żeby cień mebla pod lampą nie był czarny;
              słabe światło jest podniesione (do ×5,5), bo krzywa obrazu UE ścina je do około 1/5;
              gdzie nie dochodzi światło nieba, podniesienie liczy się z samej krzywej i odbicia ściany (ciemny kamień
              wymaga go więcej), bo tam siatka jest jedynym światłem rozproszonym
Barwa pochodzi z lightmapy. Światła gaszone przez skrypt (styl inny niż 0) są pomijane. Wymaga lib.json i sky.json mapy.

Użycie: python3 -I Tools/light_fill.py <mapa>...|all [--private katalog] [--out katalog] [--samples katalog]
        (przed L02_B1 itd.: Tools/light_lib.py; kilka map po kolei, każda w osobnym procesie)
"""
import argparse, json, math, os, struct, subprocess, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KEEP = .25        # najmniejsza część celu obok lamp
VOXEL = 24        # kostka zasłony, jednostki Source
LIMIT = 2.0
LIFT = (2.0, .06, 2.5, .02)   # podniesienie ciemnych miejsc: 1 + a / (1 + cel / b) + c / (1 + (cel / d)^2); zmierzone na kadrach L02_B1
LOUD = 5.7        # przyjęty stosunek światła lampy do celu: mediana zaakceptowanych lamp L02_A (L01_A 1,5)
DARKEST = .05     # najmniejsze odbicie ściany brane do podniesienia (czarne drewno zostaje ciemne)
TOE = .55         # wspólny FilmToe; klasa mapy może mieć własny ("toe" w patterns.json)
MOST = 8.0        # największe podniesienie
SHARE = .8        # część celu, którą na ekranie ma dać sama siatka; resztę dokładają odbicia Lumen i poświata (kadry L08, L12)
FROZEN = ("l00", "l01_a", "l02_a")


def film(x, toe):
    """Krzywa obrazu UE dla szarości, z wartościami AshenGrade.h (ekspozycja -0,5; slope .84, shoulder .42; toe z klasy mapy)."""
    import numpy as np
    slope, shoulder, white = .84, .42, .04
    x = np.log10(np.maximum(x, 1e-9) * 2 ** -.5)
    low, high = 1 - toe, 1 + white - shoulder
    b = .18 / low - 1
    t0 = math.log10(.18) - .5 * math.log((1 + b) / (1 - b)) * low / slope
    mid = (1 - toe) / slope - t0
    t1 = shoulder / slope - mid
    line = slope * (x + mid)
    a = np.where(x < t0, 2 * low / (1 + np.exp(-2 * slope / low * (x - t0))), line)
    c = np.where(x > t1, 1 + white - 2 * high / (1 + np.exp(2 * slope / high * (x - t1))), line)
    t = np.clip((x - t0) / (t1 - t0), 0, 1)
    t = 1 - t if t1 < t0 else t
    return a + (c - a) * (3 - 2 * t) * t * t


def unfilm(y, toe):
    """Jasność sceny, która na ekranie daje y."""
    import numpy as np
    x = np.geomspace(1e-5, 20, 4000)
    return np.interp(y, np.maximum.accumulate(film(x, toe)), x)


def in_sky_room(b, P, N):
    """Próbki w komorze nieba. Liczy się obszar (area) liścia BSP ze sky_camera: prostopadłościan room_ue bywa
    dużo większy i zachodzi na grywalną mapę (L11_C)."""
    import numpy as np
    from dane_lib import ed
    planes = np.frombuffer(b.lump(1), "<f4").reshape(-1, 5)
    nodes = np.frombuffer(b.lump(5), "<i4").reshape(-1, 8)
    area = np.frombuffer(b.lump(10), np.dtype([("c", "<i4"), ("k", "<i2"), ("a", "<u2"), ("r", "V24")]))["a"] & 0x1FF

    def find(Q):
        at = np.zeros(len(Q), "i4")
        while (i := np.flatnonzero(at >= 0)).size:
            n = nodes[at[i]]; p = planes[n[:, 0]]
            at[i] = np.where(np.einsum("ij,ij->i", Q[i], p[:, :3]) >= p[:, 3], n[:, 1], n[:, 2])
        return area[-1 - at]
    camera = next((e for e in map(ed, b.entities()) if e.get("classname") == "sky_camera"), None)
    if camera is None:
        return np.zeros(len(P), bool)
    at, sky = find(P + N * 4), find(np.array([[float(v) for v in camera["origin"].split()]]))[0]
    # próbka w bryle (obszar 0) należy do mapy tylko obok próbki z obszaru gry
    cube = (np.floor(P / 128).astype("i8") + 1024) @ np.array([1 << 24, 1 << 12, 1])
    return (at == sky) | (at == 0) & ~np.isin(cube, np.unique(cube[(at != sky) & (at != 0)]))


def sky_share(s, P, Q):
    """Część nieba widoczna z punktów (wagi jak dla poziomej powierzchni, 9 kierunków)."""
    import numpy as np
    total, full = np.zeros(len(Q), "f4"), 0
    for z, turns in ((.95, 1), (.75, 4), (.4, 4)):
        for k in range(turns):
            a = 2 * math.pi * (k + .25) / turns; r = math.sqrt(1 - z * z)
            total += z * s.visible(P, Q, np.array([r * math.cos(a), r * math.sin(a), z])); full += z
    return total / full


def lamps(lib, patterns):
    """Lampy tak, jak je ustawia AshenLightLib.h: punkt Source, kandele RGB, zasięg, stożek."""
    import numpy as np
    k, gamma = patterns["rule"]["k"], patterns["rule"]["gamma"]
    for r in lib["lights"]:
        if r.get("off"):
            continue
        p = patterns["lights"].get(r["w"]) or patterns["lights"][patterns["default_light"]]
        cd = min(p["cd"][1], max(p["cd"][0], k * r["x"] ** gamma * p["level"] * r.get("k", 1)))   # bez "fit"
        reach = min(p["reach"][1], max(p["reach"][0], r["r"]))
        x, y, z = (v / 2.54 for v in r["p"])
        way = np.array(r["dir"]) * [1, -1, 1] if "dir" in r else None
        yield np.array([x + 1408, 320 - y, z - 416]), cd * np.array(r["c"]), reach / 2.54, way, r.get("cone"), r


def tame(rows, best, have, want, lum):
    """Lampa dużo mocniejsza niż w lightmapie dostaje w lib.json "fit" < 1 (barwa bez zmian). Zwraca liczbę takich lamp."""
    import numpy as np
    order = np.argsort(best, kind="stable"); ends = np.searchsorted(best[order], np.arange(len(rows) + 1))
    count = 0
    for n, row in enumerate(rows):
        row[5].pop("fit", None)
        if row[5].get("even"):
            continue
        i = order[ends[n]:ends[n + 1]]
        i = i[lum[i] > .0015]
        if len(i) < 60:
            continue
        i = i[have[i] > np.median(have[i])]
        ratio = float(np.median(have[i] / want[i])) if len(i) else 0
        if ratio > LOUD:
            row[5]["fit"] = round(max((LOUD / ratio) ** .5, .4), 3); count += 1
    return count


class Walls:
    """Kostki zajęte przez ściany mapy; prosta odpowiedź, czy odcinek jest zasłonięty."""
    def __init__(self, P):
        import numpy as np
        self.lo = P.min(0) - VOXEL
        self.size = ((P.max(0) - self.lo) / VOXEL).astype(int) + 2
        self.full = np.zeros(int(np.prod(self.size)), bool)
        self.full[self.index(P)] = True

    def index(self, p):
        import numpy as np
        c = np.clip((p - self.lo) / VOXEL, 0, self.size - 1).astype("i4")
        return (c[:, 0].astype("i8") * self.size[1] + c[:, 1]) * self.size[2] + c[:, 2]

    def clear(self, Q, at):
        import numpy as np
        ok = np.ones(len(Q), bool)
        d = at - Q
        far = np.linalg.norm(d, axis=1)
        d = d / far[:, None]
        # przy samej ścianie i przy samej lampie (uchwyt na murze) nie sprawdzamy
        for s in np.arange(VOXEL * 1.5, far.max() - VOXEL * 1.5, VOXEL * .8):
            i = np.flatnonzero(ok & (s < far - VOXEL * 1.5))
            if len(i):
                ok[i] = ~self.full[self.index(Q[i] + d[i] * s)]
        return ok


def lamp_light(P, N, walls, rows):
    """Światło lamp UE w próbkach, w jednostkach lightmapy (natężenie / pi), i numer najmocniejszej lampy."""
    import numpy as np
    total = np.zeros(P.shape, "f4"); best = np.full(len(P), -1); most = np.zeros(len(P), "f4")
    order = np.argsort(P[:, 0]); xs = P[order, 0]
    for n, (at, cd, reach, way, cone, row) in enumerate(rows):
        i = order[np.searchsorted(xs, at[0] - reach):np.searchsorted(xs, at[0] + reach)]
        d = at - P[i]
        far = np.linalg.norm(d, axis=1)
        face = np.einsum("ij,ij->i", d, N[i]) / np.maximum(far, 1)
        on = (far < reach) & (face > .02)
        i, far, face, d = i[on], far[on], face[on], d[on]
        if not len(i):
            continue
        half = row.get("even")
        if half:   # jak w AshenLightLib.h: stała moc do połowy, potem szybki koniec
            power = math.log(.5) / math.log(1 - min(half / 2.54 / reach, .97) ** 2)
            e = face * 2 / (half / 100) ** 2 * (1 - (far / reach) ** 2) ** power / math.pi
        else:
            e = face / np.maximum((far * .0254) ** 2, .05) * (1 - (far / reach) ** 4) ** 2 / math.pi
        if way is not None and cone:
            c = -(d @ way) / np.maximum(far, 1)
            out, inn = math.cos(math.radians(cone[1])), math.cos(math.radians(cone[0]))
            e = e * np.clip((c - out) / max(inn - out, 1e-3), 0, 1) ** 2
        on = e * cd.max() > 1e-4
        i, e = i[on], e[on]
        if not len(i):
            continue
        on = walls.clear((P[i] + N[i] * VOXEL).astype("f4"), at.astype("f4"))
        i, e = i[on], e[on]
        total[i] += e[:, None] * cd
        new = e * cd.max() > most[i]
        most[i[new]] = (e * cd.max())[new]; best[i[new]] = n
    return total, best


def build(name, private, out, samples):
    os.environ["RB_MAP"] = name
    sys.path[:0] = [str(ROOT / "Tools/oryginal"), str(ROOT / "Tools")]
    import numpy as np
    import l01_street as s
    from dane_lib import Bsp, GAME
    t0 = time.time()
    tag = s.TAG
    path = next(p for p in (GAME / f"{d}/maps/{name}.bsp" for d in ("ashen_scenery", "ashen_campaign")) if p.is_file())
    lib = json.loads((private / f"{tag}Lights/lib.json").read_text())
    patterns = json.loads((ROOT / "Unreal/Config/LightLib/patterns.json").read_text())
    stats = json.loads((ROOT / "Docs/Oryginal/tabele/dane-swiatlo.json").read_text())[name]
    b = Bsp(path.read_bytes())
    P, N, L, R = s.surfaces(b, steady=True)
    file = private / ("Sky" if tag == "L01" else tag + "Sky") / "sky.json"
    sky = json.loads(file.read_text())["maps"][-1] if file.is_file() else {}
    if sky.get("room_ue"):
        room = np.sort(np.array(sky["room_ue"]) / [2.54, -2.54, 2.54] + [1408, 320, -416], axis=0)
        keep = ~(((P > room[0] - 32) & (P < room[1] + 32)).all(1) & in_sky_room(b, P, N))
        P, N, L, R = (v[keep] for v in (P, N, L, R))
    walls = Walls(P)
    rows = list(lamps(lib, patterns))
    direct, best = lamp_light(P, N, walls, rows)
    day = patterns["classes"][lib["class"]].get("day", 0) > 0
    gamma = patterns["rule"]["gamma"]
    lit, opened = np.zeros(len(P), bool), np.zeros(len(P), "f4")
    if sky.get("light") and lib["sky"].get("sky", 0) > 0:
        opened = sky_share(s, P, P + N * 10)
    sun = np.zeros(P.shape, "f4")
    if sky.get("light") and "sun" in lib["sky"]:
        way = np.array(sky["light"]["travel_ue"]) * [-1, 1, -1]
        face = N @ way.astype("f4")
        on = np.flatnonzero(face > .02)
        lit[on] = s.visible(P, P[on] + N[on] * 10, way)
        colour = (np.array(sky["light"]["color"]) / 255) ** 2.2
        level = (3 if day else 2.5) * lib["sky"]["sun"] ** gamma / math.pi
        sun[lit] = (face[lit, None] * level * colour)
    good = np.isfinite(L).all(1)
    P, N, L, R, direct, best, lit, sun, opened = (v[good] for v in (P, N, L, R, direct, best, lit, sun, opened))
    Y = s.Y.astype("f4")
    lum = L @ Y
    inputs = [r for r in stats.get("tonemap_wejscia", []) if r[3] == "SetAutoExposureMax"]
    cap = max([s.CURVE[2]] + [float(r[4]) for r in inputs]) if inputs else 12   # mapy bez wartości są nocą albo lochem
    gain = np.minimum(s.CURVE[0] * np.maximum(lum, 1e-5) ** (s.CURVE[1] - 1), cap)
    want = L * gain[:, None]
    quiet = tame(rows, best, direct @ Y, want @ Y, lum)
    fit = np.array([r[5].get("fit", 1) for r in rows] + [1], "f4")
    direct = direct * fit[best][:, None]   # best = -1 trafia w ostatnią jedynkę
    have = (direct + sun) @ Y
    part = np.maximum(1 - have / np.maximum(want @ Y, 1e-6), KEEP)
    lift = 1 + LIFT[0] / (1 + (want @ Y) / LIFT[1]) + LIFT[2] / (1 + ((want @ Y) / LIFT[3]) ** 2)
    # bez nieba: tyle światła, żeby po krzywej obrazu ściana miała jasność cel × odbicie
    toe = patterns["classes"][lib["class"]].get("toe", TOE)
    wall = np.clip(R @ Y, DARKEST, .5)
    need = np.minimum(unfilm(SHARE * (want @ Y) * wall, toe) / np.maximum((want @ Y) * wall, 1e-9), MOST)
    inside = np.maximum(need - have / np.maximum(want @ Y, 1e-6), KEEP)
    closed = np.clip(1 - opened * 4, 0, 1)
    gain = np.maximum(part * lift, inside * closed) if toe == TOE else inside   # LIFT zmierzono przy wspólnym toe
    value = (want * gain[:, None]).astype("f4")
    # komórka 64 jak na L01; większa tylko, gdy mapa nie mieści się w teksturze
    cell = s.CELL
    while True:
        lo = np.floor(P.min(0) / cell) * cell - cell
        size = np.ceil((P.max(0) - lo) / cell).astype(int) + 2
        if size.max() <= 512 and size[2] * 6 <= 2048 and np.prod(size) * 24 <= 64e6:
            break
        cell *= 1.125
    grid = np.zeros((6, size[2], size[1], size[0], 3), "f4")
    at = ((P + N * 4 - lo) / cell).astype(int)
    index = (at[:, 2] * size[1] + at[:, 1]) * size[0] + at[:, 0]
    count = int(np.prod(size))
    dark = 1 / (value @ Y + .1 * float(np.median(want @ Y)) + .002)   # ciemne przeważa: światło nie wchodzi przez próg i ścianę
    for side in range(6):
        w = np.clip(N[:, side // 2] * (1 if side % 2 == 0 else -1), 0, 1) ** 2 * dark
        weight = np.bincount(index, w, count)
        a = np.stack([np.bincount(index, w * value[:, c], count) for c in range(3)] + [weight], -1).reshape(size[2], size[1], size[0], 4).astype("f4")
        known = a[..., 3] > 1e-4
        a = np.where(known[..., None], a / np.maximum(a[..., 3:4], 1e-9), 0).astype("f4")
        for _ in range(4):
            t = np.zeros_like(a)
            for ax in range(3):
                for d in (1, -1):
                    t += np.roll(a, d, ax)
            new = ~known & (t[..., 3] > 0)
            a[new] = t[new] / t[new][:, 3:4]
            known |= new
        grid[side] = a[..., :3]
    if samples:
        names = np.array([r[5]["w"] for r in rows] + ["-"])
        np.savez(Path(samples) / f"{name}.npz", P=P, N=N, L=L, R=R, direct=direct, sun=sun, want=want, value=value, best=best, names=names, lo=lo, cell=cell, grid=grid)
    rgb = np.sqrt(np.clip(grid.reshape(-1, 3) / LIMIT, 0, 1))
    data = np.full((len(rgb), 4), 255, "u1"); data[:, :3] = (rgb[:, ::-1] * 255 + .5).astype("u1")
    target = (out / f"{tag}Lights") if out else private / f"{tag}Lights"
    target.mkdir(parents=True, exist_ok=True)
    (target / "fill.part").write_bytes(b"AST1" + struct.pack("<3i5f", *map(int, size), cell, *lo, LIMIT) + data.tobytes())
    os.replace(target / "fill.part", target / "fill.bin")
    (target / "lib.part").write_text(json.dumps(lib, ensure_ascii=False))
    os.replace(target / "lib.part", target / "lib.json")
    m = best >= 0
    ratio = np.quantile((direct[m] @ Y) / np.maximum(want[m] @ Y, 1e-5), (.25, .5, .75)).round(2) if m.any() else "-"
    print(f"{name.upper()}: próbki {len(P)}, siatka {'x'.join(map(str, size))} po {cell:.0f}, {24 * count / 1e6:.0f} MB, limit ×{cap:g}, "
          f"lightmapa mediana {np.median(lum):.4f}, cel {np.median(want @ Y):.3f}, w siatce {np.median(value @ Y):.3f}, lampy/cel {ratio}, ściszone lampy {quiet} z {len(rows)}, {time.time() - t0:.0f} s", flush=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("maps", nargs="+"); ap.add_argument("--private", type=Path, default=ROOT / "Private")
    ap.add_argument("--out", type=Path, help="katalog zamiast Private"); ap.add_argument("--samples")
    a = ap.parse_args()
    names = [m.lower() for m in a.maps]
    if names == ["all"]:
        sys.path.insert(0, str(ROOT / "Bridge"))
        from levels import LEVELS
        names = [m.name.lower() for m in LEVELS if m.name.lower() not in FROZEN]
    if len(names) == 1:
        return build(names[0], a.private, a.out, a.samples)
    bad = 0
    for name in names:   # osobny proces: pamięć wraca po każdej mapie
        extra = [v for k in ("private", "out", "samples") if (x := getattr(a, k)) for v in (f"--{k}", str(x))]
        bad += subprocess.run([sys.executable, "-I", __file__, name, *extra]).returncode != 0
    sys.exit(bad > 0)


if __name__ == "__main__":
    main()
