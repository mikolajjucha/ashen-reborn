#!/usr/bin/env python3
"""Tone of wooden and straw things on every map, without a UE import.

The game painted fresh, orange planks and some nearly black ones: its lamps were
baked around them. Under real light the first look like plastic and the second
like holes. This reads the colour texture of every Look material (kinds below)
and writes Private/ObjLook/tone.json: asset -> gain, tint, grain and metal
multipliers, which AshenLookMats.h puts on a copy of the material. RB_TONE=0: off.

  python3 Tools/object_tone.py [--list]      about a minute for all maps
"""
import io
import json
import re
import sys
from pathlib import Path

import numpy as np
from PIL import Image

from l00_look_mats import read_glb, image

PRIVATE = Path(__file__).resolve().parents[1] / "Private"
KINDS = {"wood": (.070, .080), "thatch": (.045, .10)}     # mean linear light: lowest, highest
# Carved ridges of the houses: dark wood with a slight shine, taken for metal,
# which has no light of its own and turned black.
NOT_METAL = re.compile("faitiere")
# Bark is not timber: white birches must stay white.
TREES = re.compile("trunk|tree|bouleau|branch|stump|sapin|root|_br[0-9]", re.I)
LUM = np.array([.2126, .7152, .0722])


def stats(im):
    """(mean linear light, mean linear colour) of the drawn part of a picture."""
    im = im.convert("RGBA")
    im.thumbnail((256, 256))
    a = np.asarray(im, np.float32) / 255.
    rgb = a[..., :3] ** 2.2
    used = (a[..., 3] > .3) & (rgb @ LUM > 5e-4)
    mean = rgb[used].mean(0) if used.any() else rgb.mean((0, 1))
    return float(mean @ LUM), mean


def rule(kind, light, mean, gain, tint, texels):
    """Gain, tint and grain multipliers, or None when the picture is fine."""
    low, high = KINDS[kind]
    now = light * gain * float(np.dot(tint, LUM))
    # Only part of the way: planks of one shed still differ.
    want = high * (now / high) ** .22 if now > high else low * (now / low) ** .3 if now < low else now
    # Old wood is grey brown; orange and yellow paint goes half way there.
    hue = mean * np.asarray(tint) / max(float((mean * tint) @ LUM), 1e-6)
    aged = np.array([1.30, .96, .62]) if kind == "wood" else np.array([1.28, .97, .55])
    strong = np.clip((hue[0] - hue[2] - .45) / .5, 0, 1)
    turn = (aged / np.maximum(hue, .05)) ** (.8 * strong)
    turn = np.clip(turn / float((hue * turn) @ LUM), .5, 1.9)
    coarse = float(np.clip(2.5 / max(texels, .2), 1, 1.8))  # blurred picture: more grain
    mult = float(np.clip(want / max(now, 1e-6), .4, 2.4))   # charred wood stays black
    if abs(np.log(mult)) < .08 and strong < .1 and coarse < 1.1:
        return None
    return [round(float(v), 3) for v in (mult, *turn, coarse)]


def ours(kind, name):
    return (kind in KINDS and not TREES.search(name)) or (kind == "metal" and bool(NOT_METAL.search(name)))


def rows():
    """(asset path, kind, picture, gain, tint, texels per cm) of all Look materials."""
    for file in sorted(PRIVATE.glob("*Look/spec.json")):
        spec = json.loads(file.read_text())
        tag = file.parent.name
        if not isinstance(spec.get("materials"), list):
            continue
        glb = {}
        for m in spec["materials"]:
            if not ours(m.get("kind"), m["name"] + str(m.get("source"))):
                continue
            if tag == "ObjLook":
                name = m["colour"] + ".png"
                found = [p for p in (PRIVATE / "ObjLook/SharedTex" / name, PRIVATE / "SharedTex" / name) if p.is_file()]
                if not found:
                    continue
                picture = Image.open(found[0])
            else:
                group = m["group"]
                if group not in glb:
                    path = PRIVATE / (tag[:-4] + "Materials") / (group + ".glb")
                    glb[group] = read_glb(path) if path.is_file() else None
                    if glb[group]:
                        glb[group] += ({x["name"]: x for x in glb[group][0]["materials"]},)
                if not glb[group] or m["name"] not in glb[group][2]:
                    continue
                doc, blob, named = glb[group]
                picture = image(doc, blob, named[m["name"]]["pbrMetallicRoughness"]["baseColorTexture"]["index"])
            texels = picture.width / max((m.get("size") or [300])[0], 1.)
            yield "/Game/%s/Instances/%s" % (tag, m["name"]), m["kind"], picture, m.get("gain", 1.), m.get("tint", [1, 1, 1]), texels
    manifest = json.loads((PRIVATE / "SharedMeta/manifest.json").read_text())["assets"]
    for name, row in manifest.items():
        look = row.get("look") or {}
        file = PRIVATE / "SharedTex" / (row.get("textures", {}).get("D", "-") + ".png")
        if ours(look.get("kind"), name + str(row.get("source"))) and file.is_file():
            picture = Image.open(file)
            yield "/Game/SharedMats/" + name, look["kind"], picture, look["gain"], row["tint"], picture.width / max(look["size"][0], 1.)


def main():
    table, seen = {}, 0
    for path, kind, picture, gain, tint, texels in rows():
        seen += 1
        ridge = kind == "metal"
        kind = "wood" if ridge else kind
        light, mean = stats(picture)
        if light < 1e-3:                    # plain black on purpose
            continue
        made = rule(kind, light, mean, gain, np.asarray(tint, float), texels)
        if "--list" in sys.argv:
            print("%-70s %-6s %.3f %s" % (path[6:], kind, light, made))
        if made or ridge:
            table[path] = (made or [1., 1., 1., 1., 1.]) + [.1 if ridge else 1.]
    (PRIVATE / "ObjLook").mkdir(exist_ok=True)
    (PRIVATE / "ObjLook/tone.json").write_text(json.dumps(table, indent=0, sort_keys=True))
    print("Barwa drewna i strzechy: %d z %d materiałów" % (len(table), seen))


if __name__ == "__main__":
    main()
