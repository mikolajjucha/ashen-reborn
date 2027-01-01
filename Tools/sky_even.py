#!/usr/bin/env python3
"""Jednolite niebo: Private/SkyEven/<Folder>/<tekstura>.png dla AshenSky.h (RB_SKY_EVEN=0 wyłącza).

Ściany nieba oryginału bywają z jednej strony błękitne, z drugiej burzowe. Chmury zostają, a wolno
zmienna barwa i jasność (rozmycie na sferze) zbliża się do średniej na tej samej wysokości nad horyzontem.
Użycie: python3 -I Tools/sky_even.py <mapa>...|all [--private Private] [--force]   (ok. 3 s na niebo)
"""
import argparse, json, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "Tools"), str(ROOT / "Tools/oryginal")]
import numpy as np
from PIL import Image
from light_lib import MAPS, tag_of

AXES = {
    "rt": ((1, 0, 0), (0, -1, 0), (0, 0, 1)),
    "lf": ((-1, 0, 0), (0, 1, 0), (0, 0, 1)),
    "bk": ((0, 1, 0), (1, 0, 0), (0, 0, 1)),
    "ft": ((0, -1, 0), (-1, 0, 0), (0, 0, 1)),
    "up": ((0, 0, 1), (0, -1, 0), (-1, 0, 0)),
    "dn": ((0, 0, -1), (0, -1, 0), (1, 0, 0)),
}
GRID, SPREAD, PULL, HUE = 24, 26.0, .9, .8  # próbki ściany, stopnie rozmycia, siła wyrównania jasności i barwy


def directions(face, size):
    c, r, u = (np.array(v, float) for v in AXES[face])
    t = (np.arange(size) + .5) / size * 2 - 1
    d = c + r * t[None, :, None] - u * t[:, None, None]
    return d / np.linalg.norm(d, axis=-1, keepdims=True)


def even(folder, out, textures, force):
    names = {f: textures[f] for f in AXES if f in textures}
    if not names or (not force and all((out / (n + ".png")).is_file() for n in names.values())):
        return "gotowe"
    pictures = {}
    for f, n in names.items():
        a = np.asarray(Image.open(folder / (n + ".png")).convert("RGB")).astype(np.float32) / 255
        pictures[f] = a ** 2.2
    way, colour, weight = [], [], []
    for f, a in pictures.items():
        small = np.stack([np.asarray(Image.fromarray(a[..., k]).resize((GRID, GRID), Image.BOX)) for k in range(3)], -1)
        d = directions(f, GRID)
        way.append(d.reshape(-1, 3)); colour.append(small.reshape(-1, 3))
        t = (np.arange(GRID) + .5) / GRID * 2 - 1
        weight.append(((1 + t[None] ** 2 + t[:, None] ** 2) ** -1.5).ravel())
    way, colour, weight = map(np.concatenate, (way, colour, weight))
    k = 1 / np.radians(SPREAD) ** 2

    def blur(d):
        w = np.exp(k * (d @ way.T - 1)) * weight
        return w @ colour / w.sum(1, keepdims=True)

    low = blur(way)
    # Średnia na wysokości: pasma kąta nad horyzontem.
    height = np.linspace(-1, 1, 25)
    band = np.stack([np.average(low, axis=0, weights=weight * np.exp(-((way[:, 2] - h) / .15) ** 2) + 1e-9) for h in height])
    for f, a in pictures.items():
        d = directions(f, 32).reshape(-1, 3)
        aim = np.stack([np.interp(d[:, 2], height, band[:, c]) for c in range(3)], -1)
        near, lum = blur(d) + .002, np.array([.2126, .7152, .0722])
        level = (((aim + .002) @ lum) / (near @ lum))[:, None]
        gain = np.clip(level, .3, 3.5) ** PULL * np.clip((aim + .002) / near / level, .5, 2) ** HUE
        h, w = a.shape[:2]
        gain = np.stack([np.asarray(Image.fromarray(gain[:, c].reshape(32, 32).astype(np.float32)).resize((w, h), Image.BICUBIC)) for c in range(3)], -1)
        # Biel chmur nie może się wypalić.
        v = a * gain
        v = np.where(v > .7, .7 + .3 * (1 - np.exp(-(v - .7) / .3)), v)
        out.mkdir(parents=True, exist_ok=True)
        Image.fromarray((np.clip(v, 0, 1) ** (1 / 2.2) * 255 + .5).astype(np.uint8)).save(out / (names[f] + ".png"))
    return "zapisane"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("maps", nargs="+")
    ap.add_argument("--private", default=str(ROOT / "Private"))
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args()
    private = Path(a.private)
    for m in MAPS if a.maps == ["all"] else [m.lower() for m in a.maps]:
        tag = tag_of(m.upper())
        name = "Sky" if m in ("l00", "l01_a") else tag + "Sky"
        file = private / name / "sky.json"
        if not file.is_file():
            print(m, "bez nieba"); continue
        rows = json.loads(file.read_text())["maps"]
        row = rows[1] if m == "l01_a" else rows[0]
        out = private / "SkyEven" / name
        if (private / "SkyEven").is_symlink():
            sys.exit("SkyEven to dowiązanie: zapis trafiłby do innego drzewa")
        print(m, row["skyname"], even(private / name, out, row.get("textures", {}), a.force), flush=True)


if __name__ == "__main__":
    main()
