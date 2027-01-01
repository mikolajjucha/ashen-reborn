#!/usr/bin/env python3
"""Lampy tuż przy ścianie: Private/LampWalls/<Tag>.json dla AshenLightLib.h (FLampWalls).

Dla każdej lampy mapy, bez względu na to, skąd ją bierzemy, liczy z geometrii mapy kierunek od
najbliższych ścian i wolną odległość po przesunięciu o kolejne kroki. Ile lampa naprawdę się
odsunie, decyduje silnik (moc lampy / odległość² do progu z patterns.json "walls"), więc strojenie nie
wymaga ponownego liczenia. Rekwizyty (uchwyt pochodni) nie są ścianą.
Użycie: python3 -I Tools/lamp_walls.py <mapa>...|all [--private Private]
"""
import argparse, json, math, os, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "Tools"), str(ROOT / "Tools/oryginal")]
import numpy as np
import beams_bsp
from light_lib import MAPS, tag_of, ue, src

STEP, STEPS, NEAR = 10.0, 9, 160.0   # cm


def lamps(private, name):
    """Położenia lamp w cm UE z pliku, z którego gra je czyta."""
    folder = private / f"{tag_of(name)}Lights"
    lib = folder / "lib.json"
    if name not in ("L00", "L01_A", "L02_A") and lib.is_file():
        return [r["p"] for r in json.loads(lib.read_text())["lights"] if not r.get("dir")]
    rows = json.loads((folder / "lights.json").read_text())
    if name == "L00":
        return [r[:3] for r in rows]
    return [r["p"] for r in rows if not r.get("dir")]


def closest(p, a, b, c):
    """Najbliższe punkty trójkątów (Ericson, wektorowo)."""
    ab, ac, ap = b - a, c - a, p - a
    dot = lambda x, y: np.einsum("ij,ij->i", x, y)
    d1, d2 = dot(ab, ap), dot(ac, ap)
    d3, d4 = dot(ab, p - b), dot(ac, p - b)
    d5, d6 = dot(ab, p - c), dot(ac, p - c)
    va, vb, vc = d3 * d6 - d5 * d4, d5 * d2 - d1 * d6, d1 * d4 - d3 * d2
    safe = lambda x: np.where(np.abs(x) < 1e-12, 1e-12, x)
    whole = safe(va + vb + vc)
    out = a + ab * (vb / whole)[:, None] + ac * (vc / whole)[:, None]
    t = (d4 - d3) / safe((d4 - d3) + (d5 - d6))
    for mask, q in (((va <= 0) & (d4 - d3 >= 0) & (d5 - d6 >= 0), b + (c - b) * t[:, None]),
                    ((vb <= 0) & (d2 >= 0) & (d6 <= 0), a + ac * (d2 / safe(d2 - d6))[:, None]),
                    ((vc <= 0) & (d1 >= 0) & (d3 <= 0), a + ab * (d1 / safe(d1 - d3))[:, None]),
                    ((d6 >= 0) & (d5 <= d6), c), ((d3 >= 0) & (d4 <= d3), b), ((d1 <= 0) & (d2 <= 0), a)):
        out = np.where(mask[:, None], q, out)
    return out


def near(p, tris, normals):
    """Ściany zwrócone do lampy: odległości i kierunki od nich (jednostki Source)."""
    front = np.einsum("ij,ij->i", p - tris[:, 0], normals) > .05
    q = closest(p, tris[front, 0], tris[front, 1], tris[front, 2])
    way = p - q
    d = np.linalg.norm(way, axis=1)
    return d, way / np.maximum(d, 1e-6)[:, None]


def build(name, private):
    world = beams_bsp.Map(name.lower())
    solid = ~world.sky
    tris, normals = world.tris[solid], world.normals[solid]
    low, high = tris.min(1), tris.max(1)
    rows = []
    for at in lamps(private, name):
        p = np.array(src(at))
        pad = (NEAR + STEP * STEPS) / 2.54
        box = ((low < p + pad) & (high > p - pad)).all(1)
        if not box.any():
            continue
        t, n = tris[box], normals[box]
        d, way = near(p, t, n)
        if not len(d) or d.min() * 2.54 > NEAR:
            continue
        # Away from every surface almost as near as the nearest one: out of corners too.
        part = d < d.min() * 1.5 + 2
        seen = {}
        for w, dist in zip(way[part], d[part]):
            key = tuple(np.round(w, 1))
            if key not in seen or dist < seen[key][1]:
                seen[key] = (w, dist)
        out = sum(w / max(dist, 1) ** 2 for w, dist in seen.values())
        size = np.linalg.norm(out)
        if size < 1e-9:
            continue
        out /= size
        free, _ = world.ray(p, out, pad + 40, skip=.1)
        clear = []
        for k in range(STEPS + 1):
            s = k * STEP / 2.54
            if free is not None and s > free * .5:
                break
            clear.append(round(float(near(p + out * s, t, n)[0].min()) * 2.54, 1))
        rows.append(dict(p=[round(float(v), 2) for v in at], out=[round(float(out[0]), 4), round(float(-out[1]), 4), round(float(out[2]), 4)], clear=clear))
    path = private / f"LampWalls/{tag_of(name)}.json"
    path.parent.mkdir(exist_ok=True)
    if path.parent.is_symlink():
        sys.exit(f"{path.parent} to dowiązanie: zapis trafiłby do innego drzewa")
    part = path.with_suffix(".json.part")
    part.write_text(json.dumps(dict(version=1, map=name, step=STEP, lamps=rows)))
    os.replace(part, path)
    return rows


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("maps", nargs="+")
    ap.add_argument("--private", default=str(ROOT / "Private"))
    a = ap.parse_args()
    for m in MAPS if a.maps == ["all"] else [m.lower() for m in a.maps]:
        if m not in MAPS:
            sys.exit(f"nieznana mapa {m}")
        rows = build(m.upper(), Path(a.private))
        print(f"{m.upper()}: przy ścianie {len(rows)}, bliżej niż 60 cm {sum(r['clear'][0] < 60 for r in rows)}", flush=True)


if __name__ == "__main__":
    main()
