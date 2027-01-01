#!/usr/bin/env python3
"""Światło ulic mapy RB_MAP (domyślnie L01_A): lightmapy BSP -> Private/<tag>Lights/street.bin (czyta je AshenSky.h).

UE nie daje w cieniu ulic tyle światła odbitego, ile zapisano w lightmapach. Zamiast mocniejszego nieba
(zalewa wnętrza) powstaje siatka 3D z 6 kierunkami normalnej: średnia lightmapa HDR powierzchni zwróconych
w daną stronę, tylko tam, gdzie widać niebo. Wnętrza wchodzą do siatki z zerem, więc światło kończy się na ścianie.
Miejsca w słońcu są pomijane (słońce ma już UE), dziury wypełnia średnia z sąsiadów.

Użycie: [RB_MAP=l02_a] python3 -I Tools/l01_street.py [--out plik]
"""
import argparse, json, math, struct, sys
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "Tools/oryginal"), str(ROOT / "Tools")]
from maps import MAP, TAG
import disp_grid

CELL = 64          # bok komórki, jednostki Source
STEP = 18          # odstęp próbek na powierzchniach
PIXEL = 20         # piksel map głębi
OPEN = (.03, .09)  # udział widocznego nieba: od zera do pełnego światła
LIMIT = 2.0        # największa wartość zapisana w siatce
CURVE = (.75, .45, 4)    # E' = .75*E^.45, najwyżej 4*E: rola ekspozycji oryginału (cień jaśniej, otwarte place ciemniej)
DAY = .45          # typowe światło cienia na L01_A; ciemniejsza mapa jest rozjaśniana, najwyżej 1,6 raza (bruku nie)
FLOOR = 1.4        # bruk i trawa: w lightmapie dostają najwięcej światła
Y = np.array([.2126, .7152, .0722])


def surfaces(b, steady=False):
    """Próbki powierzchni świata: punkt, normalna, światło HDR (NaN bez lightmapy), odbicie.
    steady: ściany, które mają tylko światło przełączane przez skrypt, są ciemne."""
    faces = np.frombuffer(b.lump(7), dtype=np.dtype([("plane", "<u2"), ("side", "u1"), ("node", "u1"), ("first", "<i4"),
        ("num", "<i2"), ("info", "<i2"), ("disp", "<i2"), ("fog", "<i2"), ("styles", "u1", 4), ("light", "<i4"), ("area", "<f4"),
        ("lmin", "<i4", 2), ("lsize", "<i4", 2), ("orig", "<i4"), ("x", "V8")]))
    planes = np.frombuffer(b.lump(1), "<f4").reshape(-1, 5)[:, :3]
    verts = np.frombuffer(b.lump(3), "<f4").reshape(-1, 3)
    edges = np.frombuffer(b.lump(12), "<u2").reshape(-1, 2)
    se = np.frombuffer(b.lump(13), "<i4")
    info = np.frombuffer(b.lump(6), "u1").reshape(-1, 96)
    axes = np.frombuffer(info[:, 56:88].tobytes(), "<f4").reshape(-1, 2, 4)   # wektory lightmapy: bajt 56
    flags, data = np.frombuffer(info[:, 88:96].tobytes(), "<i4").reshape(-1, 2).T
    refl = np.frombuffer(b.lump(2), "<f4").reshape(-1, 8)[:, :3]
    lm = np.frombuffer(b.lump(53) or b.lump(8), "u1").reshape(-1, 4)
    dinfo = b.lump(26)
    dverts = np.frombuffer(b.lump(33), "<f4").reshape(-1, 5)
    first, num = struct.unpack_from("<2i", b.lump(14), 44)
    P, N, L, R = [], [], [], []

    def add(tri, uv, f, n):
        e1, e2 = tri[1] - tri[0], tri[2] - tri[0]
        k = max(1, math.ceil(max(np.linalg.norm(e1), np.linalg.norm(e2), np.linalg.norm(e2 - e1)) / STEP))
        i, j = np.mgrid[0:k, 0:k]
        s = np.concatenate([np.stack([i + 1 / 3, j + 1 / 3], -1)[i + j < k], np.stack([i + 2 / 3, j + 2 / 3], -1)[i + j < k - 1]]) / k
        p = tri[0] + s @ np.array([e1, e2])
        c = uv[0] + s @ np.array([uv[1] - uv[0], uv[2] - uv[0]])
        light = np.full((len(p), 3), np.nan)
        if f["light"] >= 0:
            w, h = f["lsize"] + 1
            x, y = np.clip(np.rint(c), 0, (w - 1, h - 1)).astype(int).T
            t = lm[f["light"] // 4 + y * w + x]
            light = t[:, :3] / 255. * np.exp2(t[:, 3].astype("i1").astype(float))[:, None]
            if steady and f["styles"][0] not in (0, 255):
                light = np.zeros_like(light)
        P.append(p); L.append(light); N.append(np.broadcast_to(n, p.shape)); R.append(np.broadcast_to(refl[data[f["info"]]], p.shape))

    for f in faces[first:first + num]:
        if f["info"] < 0 or f["num"] < 3 or flags[f["info"]] & (2 | 4 | 0x80 | 0x200):
            continue
        i = se[f["first"]:f["first"] + f["num"]]
        pts = verts[edges[abs(i), (i < 0).astype(int)]].astype(float)
        n = planes[f["plane"]].astype(float)
        # normalna ze strony widocznej: Source nawija ściany zgodnie z zegarem
        w = np.cross(pts[1:-1] - pts[0], pts[2:] - pts[0]).sum(0)
        if w @ n > 0:
            n = -n
        if f["disp"] >= 0:
            disp = int(f["disp"]) * 176
            start = np.frombuffer(dinfo, "<f4", 3, disp)
            at, _, power = struct.unpack_from("<3i", dinfo, disp + 12)
            c = np.roll(pts, -int(np.argmin(np.linalg.norm(pts - start, axis=1))), axis=0)
            m = (1 << power) + 1
            ty, tx = np.mgrid[0:m, 0:m] / (m - 1)
            a, z = (c[u] + (c[v] - c[u]) * ty[..., None] for u, v in ((0, 1), (3, 2)))
            d = dverts[at:at + m * m].reshape(m, m, 5)
            g = a + (z - a) * tx[..., None] + d[..., :3] * d[..., 3:4]
            uv = np.stack([ty * f["lsize"][0], tx * f["lsize"][1]], -1)
            for ids in disp_grid.triangles(m):
                tri = g.reshape(-1, 3)[ids]
                k = np.cross(tri[1] - tri[0], tri[2] - tri[0])
                k /= np.linalg.norm(k) + 1e-9
                add(tri, uv.reshape(-1, 2)[ids], f, k if k @ n > 0 else -k)
            continue
        uv = pts @ axes[f["info"], :, :3].T + axes[f["info"], :, 3] - f["lmin"]
        for k in range(1, len(pts) - 1):
            add(pts[[0, k, k + 1]], uv[[0, k, k + 1]], f, n)
    return (np.concatenate(v).astype("f4") for v in (P, N, L, R))


def playable(P):
    """Bez makiety nieba (pokój sky_camera), która leży w tej samej mapie."""
    name = "Sky" if TAG == "L01" else TAG + "Sky"
    from dane_lib import ed
    from entlump import map_entities
    if not any(ed(e).get("classname") == "sky_camera" for e in map_entities(MAP)[0]):
        return np.ones(len(P), bool)
    room = np.array(json.loads((ROOT / f"Private/{name}/sky.json").read_text())["maps"][-1]["room_ue"])
    room = np.sort(room / [2.54, -2.54, 2.54] + [1408, 320, -416], axis=0)
    return ~((P > room[0] - 32) & (P < room[1] + 32)).all(1)


def visible(P, Q, d):
    """Czy z punktów Q widać niebo w stronę d: mapa głębi z próbek P patrząca z góry wzdłuż -d."""
    u = np.cross(d, (0, 0, 1) if abs(d[2]) < .9 else (1, 0, 0)); u /= np.linalg.norm(u)
    B = np.stack([u, np.cross(d, u)]).astype("f4"); d = d.astype("f4")
    a = P @ B.T; lo = a.min(0) - PIXEL
    ij = ((a - lo) / PIXEL).astype(int); size = ij.max(0) + 3
    top = np.full(size[0] * size[1], -1e9, "f4")
    np.maximum.at(top, ij[:, 0] * size[1] + ij[:, 1], P @ d)
    q = np.clip(((Q @ B.T - lo) / PIXEL).astype(int), 0, size - 1)
    return top[q[:, 0] * size[1] + q[:, 1]] < Q @ d + PIXEL * 1.5


def bake():
    from dane_lib import Bsp, GAME, ed
    from entlump import map_entities
    ents = map_entities(MAP)[0]
    path = GAME / f"ashen_scenery/maps/{MAP}.bsp"
    if not path.is_file():
        path = GAME / f"ashen_campaign/maps/{MAP}.bsp"
    b = Bsp(path.read_bytes())   # ta sama kopia co w chapter.py
    ents = [ed(e) for e in ents]
    P, N, L, R = surfaces(b)
    keep = playable(P)
    P, N, L, R = (v[keep] for v in (P, N, L, R))
    env = next((e for e in ents if e.get("classname") == "light_environment"), None)
    if env is None:
        raise SystemExit(f"{MAP}: brak light_environment, nie ma siatki ulic")
    yaw = math.radians(float(env["angles"].split()[1])); pitch = math.radians(float(env["pitch"]))
    sun = -np.array([math.cos(pitch) * math.cos(yaw), math.cos(pitch) * math.sin(yaw), math.sin(pitch)])
    Q = P + N * 10
    n = 48   # kierunki na półkuli, równo w kącie bryłowym
    k = np.arange(n) + .5
    z, a = k / n, k * math.pi * (3 - 5 ** .5)
    dirs = np.stack([np.sqrt(1 - z * z) * np.cos(a), np.sqrt(1 - z * z) * np.sin(a), z], -1)
    sky = np.zeros(len(P), "f4")
    high = smooth(z, .25, .65)   # przez okno widać tylko niskie niebo: to wnętrze, nie ulica
    for d, w in zip(dirs, high):
        if w <= 0:
            continue
        facing = N @ d.astype("f4") > .05
        sky[facing] += visible(P, Q[facing], d) * w
    sky /= high.sum()
    lit = np.zeros(len(P), bool)
    facing = N @ sun.astype("f4") > .02
    lit[facing] = visible(P, Q[facing], sun)
    return P, N, L, R, sky, lit


def smooth(x, lo, hi):
    t = np.clip((x - lo) / (hi - lo), 0, 1)
    return t * t * (3 - 2 * t)


def grid(P, N, L, sky, lit):
    good = np.isfinite(L).all(1)
    P, N, L, sky, lit = (v[good] for v in (P, N, L, sky, lit))
    lo = np.floor(P.min(0) / CELL) * CELL - CELL
    size = np.ceil((P.max(0) - lo) / CELL).astype(int) + 2
    lum = L @ Y.astype("f4")
    # Dach z modelu nie zasłania mapy głębi: w słońcu jest tylko to, co jest jasne także w lightmapie.
    lit = lit & (lum > .4 * np.median(lum[lit & (sky > .3)]))
    day = float(np.clip(DAY / np.median(lum[~lit & (sky > OPEN[1])]), 1, 1.6))
    print(f"rozjaśnienie mapy: {day:.2f}")
    gain = np.minimum(day * CURVE[0] * np.maximum(lum, 1e-4) ** (CURVE[1] - 1), CURVE[2])
    gain *= smooth(sky, *OPEN) * np.where(N[:, 2] > .7, FLOOR / day, 1)
    value = L * gain[:, None]
    cell = ((P + N * 4 - lo) / CELL).astype(int)
    index = (cell[:, 2] * size[1] + cell[:, 1]) * size[0] + cell[:, 0]
    out = np.zeros((6, size[2], size[1], size[0], 3), "f4")
    count = int(np.prod(size))
    for side in range(6):
        w = np.clip(N[:, side // 2] * (1 if side % 2 == 0 else -1), 0, 1) ** 2
        w = np.where(lit, 0, w) / (value @ Y + .05)   # ciemne przeważa: na progach światło nie wchodzi do środka
        weight = np.bincount(index, w, count)
        total = np.stack([np.bincount(index, w * value[:, c], count) for c in range(3)], -1)
        # wypełnianie od komórek z danymi na zewnątrz
        a = np.concatenate([total, weight[:, None]], -1).reshape(size[2], size[1], size[0], 4).astype("f4")
        known = a[..., 3] > 1e-4
        a = np.where(known[..., None], a / np.maximum(a[..., 3:4], 1e-9), 0)
        for _ in range(10):
            s = np.zeros_like(a)
            for ax in range(3):
                for d in (1, -1):
                    s += np.roll(a, d, ax)
            new = ~known & (s[..., 3] > 0)
            a[new] = s[new] / s[new][:, 3:4]
            known |= new
        out[side] = a[..., :3]
    return lo, size, out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out"); ap.add_argument("--samples", help="zapis próbek .npz do porównań")
    a = ap.parse_args()
    P, N, L, R, sky, lit = bake()
    lo, size, out = grid(P, N, L, sky, lit)
    if a.samples:
        np.savez(a.samples, P=P, N=N, L=L, R=R, sky=sky, lit=lit, lo=lo, grid=out)
    # AST1: rozmiar xyz, komórka, początek (Source), potem 6 siatek RGBM po kolei wzdłuż z
    rgb = np.sqrt(np.clip(out.reshape(-1, 3) / LIMIT, 0, 1))
    data = np.full((len(rgb), 4), 255, "u1"); data[:, :3] = (rgb[:, ::-1] * 255 + .5).astype("u1")   # BGRA
    path = Path(a.out) if a.out else ROOT / f"Private/{TAG}Lights/street.bin"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"AST1" + struct.pack("<3i5f", *map(int, size), CELL, *lo, LIMIT) + data.tobytes())
    print(f"{MAP}: próbki={len(P)} siatka={'x'.join(map(str, size))}x6 ulice={float((sky > OPEN[1]).mean()):.0%} "
          f"słońce={float(lit.mean()):.0%} -> {path} ({path.stat().st_size / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
