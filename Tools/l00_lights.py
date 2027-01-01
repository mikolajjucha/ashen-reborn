#!/usr/bin/env python3
"""Prawdziwe kolory i jasności świateł L00 z BSP, bez wypalania przy ścianach.

Czyta encje `light`/`light_spot` z l00.bsp (kopia RB_HOST oznaczona
`.ashen-l00-sandbox`) oraz bieżące wiersze `lights` z Private/scene.json
i zapisuje OSOBNY plik Private/L00Lights/lights.json w tym samym układzie
[ x, y, z, r, g, b, kandele, zasięg, cień ] i tej samej kolejności wierszy.
scene.json ani mesh.py nie są dotykane; wpięcie to podmiana samej listy
`lights` w kopii scene.json (patrz raport etapu).

Zasady przeliczenia wierszy prawdziwych (dopasowanych do encji BSP po
pozycji, tolerancja 2 jednostki Source):
- kolor: `_light` R G B jest autorskim kolorem w gamma Source (sRGB);
  konwersja do liniowego UE (EOTF sRGB), potem normalizacja tak, by
  najjaśniejszy kanał = 1. Odcień i nasycenie zostają, a jasność niesie
  wyłącznie kolumna kandeli (jak w UE: kolor x natężenie).
- jasność: kandele = max(12, 0.12 * jasność `_light`) — dotychczasowa
  kalibracja UE, ale BEZ sufitu 108 (mapa ma jasności do 1200, czyli
  do 144 cd), więc ciemne miejsca zachowują podłogę 12 cd.
- zasięg: `_zero_percent_distance` (jednostki Source = cale) * 2.54,
  ograniczony do [300, 2500] cm; brak/zero -> 4 * `_fifty_percent_distance`.
- cień: z `castShadow` encji (brak pola = 0), nie z heurystyki jasności.
- bezpiecznik ścienny (miękki): natężenie na najbliższej geometrii BSP
  (odległość punkt-trójkąt po ścianach BSP, bez displacement) powyżej
  E_WALL luksów jest ścinane, ale nigdy poniżej 25% jasności z mapy:
  cd <= max(E_WALL * d_m^2, 0.25 * cd_z_mapy). Lampy dotykające ścian
  nie wypalają kadru na biało, a reszta sceny nie gaśnie.

Wiersze sztuczne (21 pozycji spoza BSP, dodane w Bridge/channel.py jako
wypełnienia: m.in. 380 cd / zasięg 1660 bez cienia, 130 cd w cysternie
i przy kracie, odbicia 15-18 cd) zostają na miejscu z tą samą jasnością,
zasięgiem i cieniem. Zmienia się tylko odcień: przyjmują znormalizowany
kolor liniowy najbliższego prawdziwego światła, żeby wypełnienie nie
wprowadzało obcego odcienia. Bezpiecznik ścienny działa też dla nich,
bo to właśnie sztuczne 130 cd przy kracie wypalały kadr.

Użycie: python3 Tools/l00_lights.py [--scene X] [--out Y] [--bsp Z]
Domyślnie: RB_HOST z .local.sh (wymagany znacznik .ashen-l00-sandbox),
Private/scene.json -> Private/L00Lights/lights.json.
"""
import argparse, json, math, re, struct, sys
from pathlib import Path

import numpy as np

E_WALL = 800.0      # próg luksów na najbliższej ścianie (miękki bezpiecznik)
CD_SCALE = 0.12     # dotychczasowa kalibracja jasności Source -> kandele UE
CD_FLOOR = 12.0     # podłoga czytelności ciemnych miejsc
MATCH_TOL = 2.0     # jednostki Source


def srgb_to_linear(c):
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def true_color(rgb):
    lin = [srgb_to_linear(v / 255.0) for v in rgb]
    m = max(lin) or 1.0
    return [round(v / m, 4) for v in lin]


def read_local_sh(root):
    env = {}
    for line in (root / ".local.sh").read_text().splitlines():
        m = re.match(r'(\w+)="([^"]*)"', line.strip())
        if m:
            env[m.group(1)] = m.group(2)
    return env


def bsp_lumps(path):
    b = path.read_bytes()
    if b[:4] != b"VBSP":
        raise SystemExit(f"nie BSP: {path}")

    def lump(i):
        p, n = struct.unpack_from("<ii", b, 8 + i * 16)
        return b[p:p + n]

    return b, lump


def bsp_entities(lump):
    text = lump(0).decode("latin1")
    return [dict(re.findall(r'"([^"]+)"\s*"([^"]*)"', x))
            for x in re.findall(r"\{[^{}]*\}", text)]


def bsp_triangles(lump):
    def items(i, fmt):
        return list(struct.iter_unpack("<" + fmt, lump(i)))

    vertices = np.frombuffer(lump(3), "<f4").reshape(-1, 3)
    edges = np.frombuffer(lump(12), "<u2").reshape(-1, 2)
    se = np.frombuffer(lump(13), "<i4")
    surf = vertices[edges[abs(se), (se < 0).astype(int)]]
    faces = items(7, "HBxihhh2x4xif28x")
    count = items(14, "9f4i")[0][-1]
    tris = []
    for _p, _side, start, num, *_rest in faces[:count]:
        if num < 3:
            continue
        pts = surf[start:start + num].astype(float)
        for k in range(1, num - 1):
            tris.append((pts[0], pts[k], pts[k + 1]))
    return np.array(tris)


def wall_distance(point, tris):
    """Odległość punkt-najbliższy trójkąt BSP (jednostki Source)."""
    p = np.asarray(point, dtype=float)
    a, b, c = tris[:, 0], tris[:, 1], tris[:, 2]
    # kandydaci: rzut na płaszczyznę ograniczony do trójkąta (barycentrycznie)
    ab, ac, ap = b - a, c - a, p - a
    n = np.cross(ab, ac)
    nl = np.linalg.norm(n, axis=1)
    ok = nl > 0
    d = np.einsum("ij,ij->i", ap[ok], n[ok]) / nl[ok]
    proj = p - (d / nl[ok])[:, None] * n[ok]
    v0, v1, v2 = ab[ok], ac[ok], proj - a[ok]
    d00 = np.einsum("ij,ij->i", v0, v0)
    d01 = np.einsum("ij,ij->i", v0, v1)
    d11 = np.einsum("ij,ij->i", v1, v1)
    d20 = np.einsum("ij,ij->i", v2, v0)
    d21 = np.einsum("ij,ij->i", v2, v1)
    den = d00 * d11 - d01 * d01
    den[den == 0] = 1.0
    vv = (d11 * d20 - d01 * d21) / den
    ww = (d00 * d21 - d01 * d20) / den
    inside = (vv >= 0) & (ww >= 0) & (vv + ww <= 1)
    best = np.full(len(tris), np.inf)
    best[np.where(ok)[0][inside]] = np.abs(d[inside])
    # reszta: odległość do krawędzi (segmentów) trójkątów
    for x, y in ((a, b), (b, c), (c, a)):
        seg = y - x
        t = np.einsum("ij,ij->i", p - x, seg) / np.maximum(
            np.einsum("ij,ij->i", seg, seg), 1e-12)
        t = np.clip(t, 0.0, 1.0)
        best = np.minimum(best, np.linalg.norm(p - (x + t[:, None] * seg), axis=1))
    return float(best.min())


def wall_cap(cd, dist_units):
    d_m = dist_units * 0.0254
    return min(cd, max(E_WALL * d_m * d_m, 0.25 * cd))


def main():
    root = Path(__file__).resolve().parents[1]
    ap = argparse.ArgumentParser()
    ap.add_argument("--scene", default=str(root / "Private/scene.json"))
    ap.add_argument("--out", default=str(root / "Private/L00Lights/lights.json"))
    ap.add_argument("--bsp", default=None)
    a = ap.parse_args()

    if a.bsp:
        bsp_path = Path(a.bsp)
    else:
        host = Path(read_local_sh(root)["RB_HOST"])
        if not (host / ".ashen-l00-sandbox").exists():
            raise SystemExit(f"RB_HOST bez znacznika .ashen-l00-sandbox: {host}")
        bsp_path = host / "game/ashen_r2/maps/l00.bsp"
    _b, lump = bsp_lumps(bsp_path)
    ents = [e for e in bsp_entities(lump)
            if e.get("classname") in ("light", "light_spot")]
    tris = bsp_triangles(lump)

    raw = []
    for e in ents:
        try:
            pos = tuple(map(float, e["origin"].split()))
            vals = [float(x) for x in e["_light"].split()]
        except (KeyError, ValueError):
            continue
        if len(vals) != 4 or vals[3] <= 0:
            continue
        raw.append((pos, e, vals))
    if not raw:
        raise SystemExit("brak encji light w BSP")

    scene = json.loads(Path(a.scene).read_text())
    rows = scene["lights"]

    def to_source(r):
        return (r[0] / 2.54 + 1408.0, 320.0 - r[1] / 2.54, r[2] / 2.54 - 416.0)

    cache = {}

    def dist_for(src_pos):
        key = tuple(round(v, 1) for v in src_pos)
        if key not in cache:
            cache[key] = wall_distance(src_pos, tris)
        return cache[key]

    out, report = [], []
    for i, r in enumerate(rows):
        src = to_source(r)
        # `light` i `light_spot` bywają w jednym punkcie: bierz tę, której
        # jasność (kalibracja channel.py) zgadza się z wierszem.
        pos, ent, vals = min(raw, key=lambda t: (
            round(math.dist(src, t[0]), 1),
            abs(min(108.0, max(CD_FLOOR, CD_SCALE * t[2][3])) - float(r[6]))))
        d_match = math.dist(src, pos)
        if d_match <= MATCH_TOL:
            color = true_color(vals[:3])
            cd = wall_cap(max(CD_FLOOR, CD_SCALE * vals[3]),
                          dist_for(pos))
            try:
                zero = float(ent.get("_zero_percent_distance") or 0)
            except ValueError:
                zero = 0.0
            if zero <= 0:
                zero = 4.0 * float(ent.get("_fifty_percent_distance") or 200)
            rng = int(round(min(2500.0, max(300.0, zero * 2.54))))
            shadow = 1 if ent.get("castShadow") == "1" else 0
            kind = ent["classname"]
        else:
            # wypełnienie sztuczne: pozycja/jasność/zasięg/cień bez zmian,
            # odcień z najbliższego prawdziwego światła
            color = true_color(vals[:3])
            cd = wall_cap(float(r[6]), dist_for(src))
            rng, shadow, kind = int(r[7]), int(r[8]), "fill"
        new = [r[0], r[1], r[2], *color, round(cd, 2), rng, shadow]
        out.append(new)
        report.append((abs(new[6] - r[6]), i, kind, r, new))

    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(out))
    print(f"wiersze={len(out)} prawdziwe={sum(1 for _,_,k,_,_ in report if k!='fill')} "
          f"wypełnienia={sum(1 for _,_,k,_,_ in report if k=='fill')} -> {a.out}")
    print("największe zmiany kandeli (wiersz, typ, było -> jest):")
    for _d, i, kind, old, new in sorted(report, reverse=True)[:15]:
        print(f"  #{i} {kind}: {old[6]} -> {new[6]} cd, zasięg {old[7]} -> {new[7]}, "
              f"cień {old[8]} -> {new[8]}, kolor {old[3:6]} -> {new[3:6]}")


if __name__ == "__main__":
    main()
