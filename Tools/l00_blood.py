"""Export blood / spark / dust textures to Private/L00Blood/blood.json.

Textures come from the marked local RB_HOST copy through Tools/mesh.py
(the same VMT/VTF resolution as l00_smoke.py); a texture that cannot be
resolved exactly is reported, never silently replaced. Output stays in
Private/ (game data, never published).

Run from the repo root:  RB_HOST=<marked copy> python3 Tools/l00_blood.py
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
OUT = PROJECT / "Private" / "L00Blood"

# key -> (Source material, how the PNG is made, additive, what AshenBlood uses it for)
# "plain": RGBA exactly as decoded.
# "modulate": Source decals with $decal and flat alpha 255 are grey-neutral
#   modulate images; alpha is derived from the darkness against the border
#   grey and colour is set to the stain's own mean (documented, not guessed).
SOURCES = {
    "blood_drop":   ("effects/blood_drop",        "plain",    False, "flying droplet / spatter streak"),
    "blood_mist":   ("effects/blood_core",        "plain",    False, "fine mist at the wound"),
    "blood_blot":   ("effects/blood_part_001",    "plain",    False, "small blot where a droplet lands"),
    "blood_streak": ("decals/flesh/blood1",       "plain",    False, "wall / floor streak"),
    "blood_stain":  ("decals/blood_big_3",        "modulate", False, "large splat on floor and wall"),
    "spark":        ("effects/spark",             "plain",    True,  "spark streak (block, blade on stone/metal)"),
    "spark_flash":  ("effects/yellowflare",       "plain",    True,  "flash at the strike"),
    "dust":         ("particle/smoke_white_thick", "plain",   False, "dust puff (kick against a wall)"),
}


def fail(message):
    print("l00-blood:", message, flush=True)
    raise SystemExit(1)


def modulate_to_rgba(image):
    import numpy as np
    from PIL import Image
    arr = np.asarray(image.convert("RGB")).astype("float32")
    h, w, _ = arr.shape
    border = np.concatenate([arr[0], arr[-1], arr[:, 0], arr[:, -1]])
    ground = border.mean(axis=0)  # the neutral grey of a modulate decal
    lum = arr @ np.array([.299, .587, .114], dtype="float32")
    gl = float(ground @ np.array([.299, .587, .114], dtype="float32"))
    alpha = np.clip((gl - lum) / max(gl * .55, 1.0), 0.0, 1.0)
    alpha = np.clip(alpha * 1.25, 0.0, 1.0) ** .8
    mean = arr[alpha > .5].mean(axis=0) if (alpha > .5).any() else arr.mean(axis=(0, 1))
    out = np.zeros((h, w, 4), dtype="uint8")
    out[..., :3] = np.clip(mean, 0, 255).astype("uint8")
    out[..., 3] = (alpha * 255).astype("uint8")
    return Image.fromarray(out, "RGBA")


def main():
    host = Path(os.environ.get("RB_HOST", "")).expanduser()
    if not (host / ".ashen-l00-sandbox").is_file():
        fail("RB_HOST nie wskazuje oznaczonej lokalnej kopii (brak .ashen-l00-sandbox)")
    if not (host / "game" / "ashen_r2" / "maps" / "l00.bsp").is_file():
        fail("brak l00.bsp w RB_HOST")
    os.environ.setdefault("RB_HOST", str(host))
    sys.path.insert(0, str(PROJECT / "Tools"))
    import mesh  # same resolution as the base conversion

    (OUT / "textures").mkdir(parents=True, exist_ok=True)
    materials, unresolved = [], []
    for key, (vmt, mode, additive, use) in SOURCES.items():
        pair = mesh.vmt_pair(vmt)
        if pair is None:
            unresolved.append(vmt)
            continue
        image = pair[0].convert("RGBA")
        if mode == "modulate":
            image = modulate_to_rgba(image)
        image.save(OUT / "textures" / f"{key}.png")
        materials.append(dict(
            key=key, source_material=vmt, mode=mode, additive=additive, use=use,
            size=list(image.size), texture=f"textures/{key}.png",
            ue_texture=f"/Game/L00Blood/Textures/{key}.{key}",
            ue_material=f"/Game/L00Blood/Materials/M_{key}.M_{key}"))
    doc = dict(version=1, count=len(materials), materials=materials,
               unresolved_materials=unresolved)
    part = OUT / "blood.json.part"
    part.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n")
    os.replace(part, OUT / "blood.json")
    print(f"L00Blood materialy={len(materials)} nierozwiazane={len(unresolved)}")
    for row in materials:
        print("  %-13s %-28s %-8s %s" % (row["key"], row["source_material"], row["mode"], row["size"]))
    for name in unresolved:
        print("  BRAK", name)
    if unresolved:
        raise SystemExit(2)


if __name__ == "__main__":
    main()
