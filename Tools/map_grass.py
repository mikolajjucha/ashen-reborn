"""Grass of a map: the detail props vbsp scattered (game lump dprp).

Run via bash Tools/map_grass.sh [map]. Writes only Private/<tag>Grass/:
grass.bin (positions, scale, baked light, sprite), meta.json (sprite sizes and
atlas rectangles, wind), atlas.png, leaf.png, mist.png and quad.obj.
Nothing here collides or reads anything but the marked RB_HOST copy.

grass.bin: 'GR01', u32 sprites, u32 count, then count records of
<7fI: x y z (UE cm), scale, r g b (map light / median), sprite index.
"""
import json
import math
import os
import struct
import sys
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
import chapter
import mesh
from codec import decode
from maps import NAME, TAG

# Source units, as Game() in Ashen02.cpp.
ORIGIN = (1408.0, 320.0, -416.0)


def ue(x, y, z):
    return (x - ORIGIN[0]) * 2.54, (ORIGIN[1] - y) * 2.54, (z - ORIGIN[2]) * 2.54


def dprp(data):
    """(sprites, objects) of the detail prop lump; both empty when absent."""
    offset, size = struct.unpack_from("<ii", data, 8 + 35 * 16)
    lump = data[offset:offset + size]
    # This engine writes 20 bytes per game lump entry (one extra leading int).
    for i in range(struct.unpack_from("<i", lump)[0]):
        _, ident, _, version, start, length = struct.unpack_from("<I4sHHii", lump, 4 + 20 * i)
        if ident != b"prpd":
            continue
        if version != 4:
            raise SystemExit(f"Nieobsługiwana wersja dprp: {version}")
        raw = data[start:start + length]
        at = 0

        def count():
            nonlocal at
            value = struct.unpack_from("<i", raw, at)[0]
            at += 4
            return value

        names = count()
        at += 128 * names
        sprites = [struct.unpack_from("<8f", raw, at + 32 * k) for k in range(count())]
        at += 32 * len(sprites)
        total = count()
        if len(raw) - at != 52 * total:
            raise SystemExit("Nieznany układ rekordów dprp")
        objects = []
        for k in range(total):
            row = raw[at + 52 * k:at + 52 * k + 52]
            origin = struct.unpack_from("<3f", row, 0)
            sprite = struct.unpack_from("<H", row, 24)[0]
            r, g, b, exp = struct.unpack_from("<3Bb", row, 28)
            kind = row[44]
            scale = struct.unpack_from("<f", row, 48)[0]
            if kind != 1:  # DETAIL_PROP_TYPE_SPRITE; these maps have no detail models
                continue
            light = [c / 255.0 * 2.0 ** exp for c in (r, g, b)]
            objects.append((origin, sprite, light, scale))
        return sprites, objects
    return [], []


def bleed(image):
    """Spread colour into transparent texels so mips do not tint the edges."""
    a = np.array(image.convert("RGBA")).astype(np.float32)
    rgb, alpha = a[..., :3], a[..., 3]
    known = alpha > 96
    rgb = rgb * known[..., None]
    weight = known.astype(np.float32)
    for _ in range(24):
        if weight.min() > 0:
            break
        acc, cnt = np.zeros_like(rgb), np.zeros_like(weight)
        for dy, dx in ((0, 1), (0, -1), (1, 0), (-1, 0)):
            acc += np.roll(rgb * (weight > 0)[..., None], (dy, dx), (0, 1))
            cnt += np.roll((weight > 0).astype(np.float32), (dy, dx), (0, 1))
        grow = (weight == 0) & (cnt > 0)
        rgb[grow] = acc[grow] / cnt[grow][:, None]
        weight[grow] = 1
    if (weight == 0).any():
        rgb[weight == 0] = rgb[weight > 0].mean(0)
    return Image.fromarray(np.dstack([rgb, alpha]).clip(0, 255).astype(np.uint8), "RGBA")


def quad_obj():
    """Two crossed upright quads, 1 m wide and high, pivot at the bottom (Z up,
    which the UE OBJ import keeps, flipping only Y)."""
    lines = []
    for x, y in ((50, 0), (0, 50)):
        lines += [f"v {-x} {-y} 0", f"v {x} {y} 0", f"v {x} {y} 100", f"v {-x} {-y} 100"]
    lines += ["vt 0 0", "vt 1 0", "vt 1 1", "vt 0 1", "vn 0 0 1",
              "f 1/1/1 2/2/1 3/3/1 4/4/1", "f 5/1/1 6/2/1 7/3/1 8/4/1"]
    return "\n".join(lines) + "\n"


def main():
    host = Path(os.environ["RB_HOST"])
    if not (host / ".ashen-l00-sandbox").is_file():
        raise SystemExit("RB_HOST nie wskazuje oznaczonej lokalnej kopii gry")
    chosen, _ = chapter.select_maps(chapter.ROOT / "mm/gameinfo.txt")
    data = chosen.read_bytes()
    mesh.b = data
    sprites, objects = dprp(data)
    if not objects:
        raise SystemExit(f"{NAME}: brak detail props")
    out = Path("Private") / f"{TAG}Grass"
    out.mkdir(parents=True, exist_ok=True)

    lum = [0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2] for _, _, c, _ in objects]
    median = float(np.median(lum)) or 1.0
    blob = bytearray(struct.pack("<4sII", b"GR01", len(sprites), len(objects)))
    for origin, sprite, light, scale in objects:
        rel = [c / median for c in light]
        # Keep the hue; compress the range so sunlit and shaded tufts both stay
        # near the ground that UE lights itself.
        y = max(0.2126 * rel[0] + 0.7152 * rel[1] + 0.0722 * rel[2], 1e-4)
        gain = min(max(y ** 0.55, 0.45), 1.35) / y
        rel = [min(c * gain, 1.8) for c in rel]
        blob += struct.pack("<7fI", *ue(*origin), scale, *rel, sprite)
    (out / "grass.bin").write_bytes(blob)

    vmt = mesh._material_file("detail/detailsprites.vmt")
    _, params = mesh._parse_vmt(vmt.decode("latin1"))
    atlas = decode(mesh._material_file(params["$basetexture"].lower().replace("\\", "/") + ".vtf"))
    bleed(atlas).save(out / "atlas.png")
    for name, path in (("leaf", "models/vegetals/bouleau_leaves01"), ("mist", "particle/fog_l00")):
        image = decode(mesh._material_file(path + ".vtf"))
        (bleed(image) if name == "leaf" else image.convert("RGBA")).save(out / f"{name}.png")
    (out / "quad.obj").write_text(quad_obj())

    ents = chapter.parse_entities(chapter.lumps(data)[1][0])
    wind = next((e for e in ents if e.get("classname") == "env_wind"), {})
    yaw = math.radians(float(wind.get("angles", "0 0 0").split()[1]))
    colour = [float(v) for v in params.get("$color", "[1 1 1]").strip("[]").split()]
    # Source vertical sprite: (ul.x, ul.y) top left, (lr.x, lr.y) bottom right.
    meta = dict(
        sprites=[dict(w=(s[2] - s[0]) * 2.54, h=(s[1] - s[3]) * 2.54, uv=list(s[4:8]))
                 for s in sprites],
        count=len(objects), color=colour,
        wind=[math.cos(yaw), -math.sin(yaw)],
        wind_speed=float(wind.get("maxwind", 30)) * 2.54,
    )
    (out / "meta.json").write_text(json.dumps(meta, indent=1))
    by_sprite = np.bincount([o[1] for o in objects], minlength=len(sprites)).tolist()
    print(f"{NAME} trawa: detail props={len(objects)} rodzaje={len(sprites)} "
          f"na rodzaj={by_sprite} mediana światła={median:.3f}", flush=True)


if __name__ == "__main__":
    main()
