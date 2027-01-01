#!/usr/bin/env python3
"""Świecące okna mapy w grupach: Private/WindowGlow/<Tag>.json (AshenLightLib.h, Windows).

Okno świeci, gdy jego materiał ma w nazwie "window" i "illum" (w oryginale $selfillum, nazwy z mapy).
Użycie: python3 -I Tools/window_glow.py <mapa>...|all [--private Private]   (ok. 1 s na mapę)
"""
import argparse, json, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "Tools"), str(ROOT / "Tools/oryginal")]
import numpy as np
import beams_bsp
from light_lib import MAPS, tag_of, ue

NEAR, AWAY = 150.0, 28.0     # jednostki Source: okna jednej grupy, odsunięcie światła od muru


def panes(world):
    """(środek, normalna, pole m²) szyb."""
    for name, tri, n in zip(world.textures, world.tris, world.normals):
        if "window" in name and "illum" in name:
            area = np.linalg.norm(np.cross(tri[1] - tri[0], tri[2] - tri[0])) / 2 * .0254 ** 2
            if area > .01:
                yield tri.mean(0), n, area


def groups(world):
    out = []
    for p, n, a in panes(world):
        g = next((g for g in out if float(g[1] @ n) > .9 and np.linalg.norm(g[0] / g[2] - p) < NEAR), None)
        if g is None:
            out.append([p * a, n, a])
        else:
            g[0] = g[0] + p * a
            g[2] += a
    return [(s / a, n, a) for s, n, a in out]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("maps", nargs="+")
    ap.add_argument("--private", default=str(ROOT / "Private"))
    a = ap.parse_args()
    folder = Path(a.private) / "WindowGlow"
    if folder.is_symlink():
        sys.exit("WindowGlow to dowiązanie: zapis trafiłby do innego drzewa")
    folder.mkdir(exist_ok=True)
    for m in MAPS if a.maps == ["all"] else [m.lower() for m in a.maps]:
        rows = []
        for p, n, area in groups(beams_bsp.Map(m, windows=True)):
            rows.append(dict(p=ue(p + n * AWAY), c=[1.0, .62, .26], s=round(float(np.clip(area / 3, .3, 2.5)), 2)))
        (folder / f"{tag_of(m.upper())}.json").write_text(json.dumps(dict(version=1, map=m.upper(), groups=rows)))
        print(m.upper(), "grup", len(rows), flush=True)


if __name__ == "__main__":
    main()
