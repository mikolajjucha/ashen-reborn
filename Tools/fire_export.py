"""Export the fires of L00, L01_A and L02_A to Private/Fire (flipbooks + fire.json).

Reads the entity lumps of the marked local RB_HOST copy. Dark Messiah draws
fire in code, not with map models, so the rows are:
  env_fire   -> animated sprites/fire1 flame (sprites/flames1/flame)
  env_torch  -> its TorchMaterial flame (default fx/flames/env_torch_yellow)
  env_sprite -> the lamp/torch glows glow09 and glow_torch
Smoke, ash and spark stacks belong to Tools/l00_smoke.py. Game data stays in
Private/; nothing here is committed.

Run from the repo root:  Tools/fire_export.sh
"""
from __future__ import annotations

import json
import math
import os
import re
import struct
import sys
from collections import Counter
from pathlib import Path

import entlump

PROJECT = Path(__file__).resolve().parents[1]
OUT = PROJECT / "Private" / "Fire"
# map index used by the bridge -> (label, BSP under RB_HOST/game)
MAPS = ((0, "L00", "ashen_r2/maps/l00.bsp"),
        (1, "L01_A", "ashen_campaign/maps/l01_a.bsp"),
        (2, "L02_A", "ashen_scenery/maps/l02_a.bsp"))
# key -> (VTF, frames per second). 30 for fire1 (no proxy in its VMT), 25 as
# the AnimatedTexture proxy of the yellow flame, 30 as the white one.
FLAMES = {"fire": ("sprites/flames1/flame", 30.0),
          "torch_yellow": ("fx/flames/yellowflames_", 25.0),
          "torch_white": ("fx/flames/whiteflames_", 30.0)}
GLOWS = {"sprites/glow09": "glow09", "sprites/glow_torch": "glow_torch"}
GLOW_TEXTURE = {"glow09": "ashen2/glow09", "glow_torch": "sprites/glow_torch"}
SF_START_ON = 4
ATLAS_MAX = 2048


def fail(message):
    print("fire-export:", message, flush=True)
    raise SystemExit(1)


def entities(path):
    text = entlump.text(path.read_bytes(), path.stem).decode("latin1")
    return [dict(re.findall(r'"([^"]*)"\s*"([^"]*)"', block))
            for block in re.findall(r"\{([^{}]*)\}", text)]


def number(entity, key, default):
    try:
        value = float(entity.get(key, default))
    except ValueError:
        return default
    return value if math.isfinite(value) else default


def vector(entity, key, default=(0.0, 0.0, 0.0)):
    try:
        value = [float(x) for x in entity.get(key, "").split()]
    except ValueError:
        value = []
    return value if len(value) == 3 and all(map(math.isfinite, value)) else list(default)


def read_frames(mesh, codec, path):
    from PIL import Image
    raw = mesh._material_file(path + ".vtf")
    if raw is None:
        fail(f"brak {path}.vtf")
    w, h, fmt, _mips = codec.info(raw)
    count = max(1, struct.unpack_from("<H", raw, 24)[0])
    if fmt not in codec._BLOCK:
        fail(f"{path}: nieobsługiwany format {fmt}")
    size = codec._size(w, h, fmt)
    start = len(raw) - size * count  # the largest mip is stored last
    return [Image.frombytes("RGBA", (w, h), raw[start + i * size:start + (i + 1) * size],
                            "bcn", (codec._BLOCK[fmt][1],)) for i in range(count)]


def atlas(frames, path):
    """Crop every frame to the common flame box and pack them in one sheet."""
    from PIL import Image
    box = None
    for frame in frames:
        lit = frame.convert("L").point(lambda v: 255 if v > 20 else 0).getbbox()
        if lit:
            box = lit if box is None else (min(box[0], lit[0]), min(box[1], lit[1]),
                                           max(box[2], lit[2]), max(box[3], lit[3]))
    if box is None:
        fail("pusta animacja " + str(path))
    w, h = box[2] - box[0], box[3] - box[1]
    pad = 2
    best = None
    for cols in range(1, len(frames) + 1):
        rows = (len(frames) + cols - 1) // cols
        need = max(cols * (w + 2 * pad), rows * (h + 2 * pad))
        if best is None or need < best[0]:
            best = (need, cols, rows)
    need, cols, rows = best
    scale = min(1.0, ATLAS_MAX / need)
    cw, ch = int(w * scale), int(h * scale)
    size = lambda used: 1 << max(5, math.ceil(math.log2(used)))
    sheet_w, sheet_h = size(cols * (cw + 2 * pad)), size(rows * (ch + 2 * pad))
    sheet = Image.new("RGB", (sheet_w, sheet_h), (0, 0, 0))
    cells = []
    for i, frame in enumerate(frames):
        x = (i % cols) * (cw + 2 * pad) + pad
        y = (i // cols) * (ch + 2 * pad) + pad
        cell = frame.crop(box).convert("RGB")
        if (cw, ch) != cell.size:
            cell = cell.resize((cw, ch), Image.Resampling.LANCZOS)
        sheet.paste(cell, (x, y))
        cells.append([x / sheet_w, y / sheet_h])
    sheet.save(path)
    return dict(tile=[cw / sheet_w, ch / sheet_h], cells=cells, aspect=w / h)


def rows_of(ents, unknown):
    rows = []
    for entity in ents:
        kind = entity.get("classname", "")
        origin = vector(entity, "origin")
        name = entity.get("targetname", "")
        on = bool(int(number(entity, "spawnflags", 0)) & SF_START_ON)
        if kind == "env_fire":
            rows.append(dict(kind="fire", material="fire", name=name, origin=origin,
                             size=number(entity, "firesize", 40.0),
                             enabled=on and number(entity, "StartDisabled", 0) == 0))
        elif kind == "env_torch":
            source = entity.get("TorchMaterial", "").lower()
            rows.append(dict(kind="torch",
                             material="torch_white" if "white" in source else "torch_yellow",
                             name=name, origin=origin,
                             size=number(entity, "firesize", 40.0), enabled=on))
        elif kind == "env_sprite":
            model = entity.get("model", "").lower().replace("\\", "/")
            model = model.removeprefix("materials/").removesuffix(".vmt")
            if model not in GLOWS:
                unknown[model] += 1
                continue
            rows.append(dict(kind="glow", material=GLOWS[model], name=name, origin=origin,
                             size=number(entity, "scale", 1.0),
                             color=vector(entity, "rendercolor", (255.0, 255.0, 255.0)),
                             rendermode=int(number(entity, "rendermode", 0)),
                             enabled=True))
    return rows


def main():
    host = Path(os.environ.get("RB_HOST", "")).expanduser()
    if not (host / ".ashen-l00-sandbox").is_file():
        fail("RB_HOST nie wskazuje oznaczonej lokalnej kopii (brak .ashen-l00-sandbox)")
    global OUT
    sys.path.insert(0, str(PROJECT / "Tools"))
    table, mount = MAPS, "/Game/Fire"
    wanted = os.environ.get("RB_MAP", "").lower()
    if wanted and wanted.upper() not in [label for _, label, _ in MAPS]:
        # A later map alone, in its own folder: Private/Fire stays as it is.
        from maps import TAG
        rel = f"ashen_scenery/maps/{wanted}.bsp"
        if not (host / "game" / rel).is_file():
            rel = f"ashen_campaign/maps/{wanted}.bsp"
        table, OUT = ((-1, wanted.upper(), rel),), PROJECT / "Private" / f"{TAG}Fire"
        mount = f"/Game/{TAG}Fire"
    for _index, _label, rel in table:
        if not (host / "game" / rel).is_file():
            fail(f"brak {rel}")
    import mesh
    import codec

    (OUT / "textures").mkdir(parents=True, exist_ok=True)
    materials = []

    def material(key, extra):
        materials.append(dict(
            key=key, texture=f"textures/{key}.png",
            ue_texture=f"{mount}/Textures/{key}.{key}",
            ue_material=f"{mount}/Materials/M_{key}.M_{key}", **extra))

    for key, (vtf, fps) in FLAMES.items():
        sheet = atlas(read_frames(mesh, codec, vtf), OUT / "textures" / f"{key}.png")
        material(key, dict(source=vtf, fps=fps, **sheet))
    for key, vtf in GLOW_TEXTURE.items():
        image = read_frames(mesh, codec, vtf)[0]
        image.convert("RGB").save(OUT / "textures" / f"{key}.png")
        material(key, dict(source=vtf, fps=0.0, tile=[1.0, 1.0], cells=[[0.0, 0.0]],
                           aspect=image.width / image.height, pixels=image.width))

    maps = []
    for index, label, rel in table:
        unknown = Counter()
        rows = rows_of(entities(host / "game" / rel), unknown)
        maps.append(dict(index=index, name=label, rows=rows))
        count = Counter((r["kind"], r["material"], r["enabled"]) for r in rows)
        print(f"{label}: ogni={len(rows)}")
        for (kind, mat, on), n in sorted(count.items()):
            print(f"  {kind:5} {mat:13} {'wł' if on else 'wył'} {n}")
        if unknown:
            print("  pominięte env_sprite (nie ogień):", dict(unknown))

    part = OUT / "fire.json.part"
    part.write_text(json.dumps(dict(version=1, materials=materials, maps=maps),
                               ensure_ascii=False, indent=1) + "\n")
    os.replace(part, OUT / "fire.json")


if __name__ == "__main__":
    main()
