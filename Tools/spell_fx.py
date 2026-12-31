"""Export the original spell particle textures to Private/SpellFx.

All additive sprites and their animation frames go to one atlas, so the
effects draw in one batch; smoke, the two wall marks and the shield skin stay
separate. Everything is read from the marked local RB_HOST copy and stays in
Private/ (game data, never published).

Run from the repo root:  RB_HOST=<marked copy> python3 Tools/spell_fx.py
"""
from __future__ import annotations

import json
import os
import struct
import sys
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
OUT = PROJECT / "Private" / "SpellFx"
ATLAS, PAD = 2048, 4

# key -> (VTF under materials/, frames kept, cell width, cell height)
SPRITES = {
    "bullet":     ("fx/flamearrow/fa_bullet/fa_bullet_", 16, 128, 128),
    "front":      ("fx/flamearrow/fa_frontflame_", 16, 128, 128),
    "back":       ("fx/flamearrow/fa_backflame_", 16, 64, 128),
    "trail":      ("fx/flamearrow/fa_trail", 1, 128, 128),
    "muzzle":     ("fx/flamearrow/fa_muzzle", 1, 256, 256),
    "ball":       ("fx/fireball/fb_fireball_", 24, 128, 128),
    "cloud":      ("effects/fire_cloud1", 1, 128, 128),
    "cloud_red":  ("effects/fire_cloud2", 1, 128, 128),
    "embers":     ("effects/fire_embers1", 1, 64, 64),
    "spark":      ("effects/spark", 1, 32, 64),
    "halo":       ("sprites/glow09", 1, 128, 128),
    "trap_halo":  ("fx/firetrap/ft_halo", 1, 256, 256),
    "trap_flame": ("fx/firetrap/ft_halo_fire_", 16, 128, 128),
    "vapor":      ("fx/freeze/fz_vapor", 1, 256, 256),
    "ice_flash":  ("fx/freeze/fz_impact_explo", 1, 256, 256),
    "ice_star":   ("fx/freeze/fz_muzzle", 1, 256, 256),
    "ray":        ("fx/freeze/ray_core01", 1, 512, 256),
    "flake":      ("fx/freeze/snowflake", 1, 64, 64),
    "bolt":       ("fx/lightning_bolt/lightning_ray", 1, 64, 128),
    "blue":       ("fx/lightning_bolt/blue_power", 12, 64, 64),
    "ring":       ("fx/lightning_bolt/lb_halo_", 8, 128, 128),
    "web":        ("fx/telekinesis/tkns_halo_", 12, 128, 128),
    "heal":       ("arkane/particles/arkane_healing", 1, 64, 64),
    "heal_big":   ("arkane/particles/arkane_healing_3", 1, 128, 128),
    "poison":     ("fx/poison/3sparks_anim/3sparks_", 8, 128, 128),
}
# key -> (source, keep alpha). Single textures outside the atlas.
SINGLE = {
    "smoke":  ("particle/smoke_white_thick", True),
    "burnt":  ("fx/flamearrow/fa_burnt", True),
    "glow":   ("fx/flamearrow/fa_burnt_glow", False),
    "ice":    ("fx/freeze/fz_muzzle", True),
    "shield": ("fx/magicreflection/mr_add_", False),
}
# Animated materials name their VMT differently from the texture.
VMT = {
    "bullet": "fx/flamearrow/fa_bullet", "front": "fx/flamearrow/fa_frontflame",
    "back": "fx/flamearrow/fa_backflame", "ball": "fx/fireball/fireball_",
    "trap_flame": "fx/firetrap/ft_halo_sprite", "blue": "fx/lightning_bolt/blue_power",
    "ring": "fx/lightning_bolt/big_halo_blue", "web": "fx/telekinesis/tkns_halo",
    "heal_big": "arkane/particles/arkane_healing_2", "poison": "fx/poison/poison_sparks",
    "shield": "fx/repell_staff_shield/repell_staff_shield_add",
}


def fail(message):
    print("spell-fx:", message, flush=True)
    raise SystemExit(1)


def frames(assets, codec, key, path, limit):
    """Up to `limit` evenly spaced frames of the texture the material names."""
    import re
    from PIL import Image
    vmt = "mm/materials/" + VMT.get(key, path) + ".vmt"
    vtf = "mm/materials/" + path + ".vtf"
    if vmt not in assets.files or vtf not in assets.files:
        fail(f"brak {vmt} albo {vtf}")
    text = assets.get(vmt).decode("latin1").lower().replace("\\", "/")
    found = re.search(r'\$basetexture"?\s+"?([^"\s]+)', text)
    if not found or found[1].removesuffix(".vtf") != path:
        fail(f"{vmt} wskazuje inną teksturę: {found and found[1]}")
    raw = assets.get(vtf)
    w, h, fmt, _mips = codec.info(raw)
    count = max(1, struct.unpack_from("<H", raw, 24)[0])
    if fmt not in codec._BLOCK:
        return [codec.decode(raw).convert("RGBA")]
    size = codec._size(w, h, fmt)
    start = len(raw) - size * count  # the largest mip is stored last
    keep = min(limit, count)
    out = []
    for n in range(keep):
        at = start + (n * count // keep) * size
        out.append(Image.frombytes("RGBA", (w, h), raw[at:at + size], "bcn",
                                   (codec._BLOCK[fmt][1],)))
    return out


def premultiplied(image):
    """Additive sprites hide their padding in alpha; bake it into the colour."""
    from PIL import Image
    black = Image.new("RGB", image.size)
    black.paste(image.convert("RGB"), (0, 0), image.getchannel("A"))
    return black


def main():
    host = Path(os.environ.get("RB_HOST", "")).expanduser()
    if not (host / ".ashen-l00-sandbox").is_file():
        fail("RB_HOST nie wskazuje oznaczonej lokalnej kopii (brak .ashen-l00-sandbox)")
    sys.path.insert(0, str(PROJECT / "Tools"))
    import assets
    import codec
    from PIL import Image

    (OUT / "textures").mkdir(parents=True, exist_ok=True)
    cells = []
    for key, (path, limit, w, h) in SPRITES.items():
        for n, image in enumerate(frames(assets, codec, key, path, limit)):
            image = premultiplied(image)
            if image.size != (w, h):
                image = image.resize((w, h), Image.Resampling.LANCZOS)
            cells.append((h, w, key, n, image))
    cells.sort(key=lambda c: (-c[0], -c[1], c[2], c[3]))
    sheet = Image.new("RGB", (ATLAS, ATLAS))
    sprites = {key: [] for key in SPRITES}
    x = y = row = 0
    for h, w, key, _n, image in cells:
        if x + w + 2 * PAD > ATLAS:
            x, y, row = 0, y + row, 0
        if y + h + 2 * PAD > ATLAS:
            fail("atlas jest za mały")
        sheet.paste(image, (x + PAD, y + PAD))
        sprites[key].append([(x + PAD) / ATLAS, (y + PAD) / ATLAS, w / ATLAS, h / ATLAS])
        x += w + 2 * PAD
        row = max(row, h + 2 * PAD)
    sheet.save(OUT / "textures" / "atlas.png")
    for key, (path, alpha) in SINGLE.items():
        image = frames(assets, codec, key, path, 1)[0]
        if not alpha:
            image = premultiplied(image)
        image.save(OUT / "textures" / f"{key}.png")
    # Colour table of Dark Vision, read as it is by AshenDarkVision.h.
    table = assets.get("mm/materials/correction/wizard_eye.raw")
    if len(table) != 32 ** 3 * 3:
        fail("wizard_eye.raw ma inny rozmiar niż 32x32x32 RGB")
    (OUT / "wizard_eye.raw").write_bytes(table)
    part = OUT / "spells.json.part"
    part.write_text(json.dumps(dict(version=1, textures=["atlas", *SINGLE], sprites=sprites)) + "\n")
    os.replace(part, OUT / "spells.json")
    print(f"SpellFx: {len(cells)} klatek, atlas zajęty do {y + row} z {ATLAS}")


if __name__ == "__main__":
    main()
