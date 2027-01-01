"""Data for weapon marks on L00 (AshenImpacts.h), from the marked RB_HOST copy.

Writes Private/L00Impacts:
  impacts.json  game material letter of every imported mesh, the decals of
                decals_subrect.txt and the strike moment of the player's
                attack animations (events of first_basic.mdl)
  world.bin     triangles of the BSP world with their material letter, so a
                hit on a merged UE sector mesh still finds its surface
  *.png         the decal textures

  RB_HOST=<marked copy> RB_PBR=<dir> python3 Tools/l00_impacts.py

With RB_MAP=l01_a (Tools/maps.py) only the surfaces of that map are written,
to Private/L01Impacts/{impacts.json,world.bin}. Swings, decals and the UE
import stay those of L00, so a later map needs no editor run.
"""
import collections
import json
import os
import re
import struct
from pathlib import Path

import numpy as np
from PIL import Image

import mesh
from entities_export import Bsp
from l00_shards import solid, surfaces

PRIVATE = Path(__file__).resolve().parents[1] / "Private"
OUT = PRIVATE / "L00Impacts"
# decals_subrect.txt: material letter -> group. Bloody flesh (bone) is its own.
GROUPS = {"C": "Impact.Concrete", "M": "Impact.Metal", "W": "Impact.Wood", "Y": "Impact.Glass"}
# Long axis of each mark in its own picture, degrees from the horizontal.
# Counter-clockwise, picture seen upright.
AXIS = {"shot1": -73, "shot2": -79, "shot3": 89, "shot4": 80, "shot5": 68,
        "limestone": -14, "metal_tiny_1": 20}
RANGE = 100.0  # sword_short.qct "rangeattack"; mm_player_maxdist_for_kick is 100 too


def game(points):
    p = np.asarray(points, float)
    return (p - (1408, 320, -416)) * (2.54, -2.54, 2.54)


def letters():
    table = surfaces()
    return lambda name: table.get(name.lower(), table["default"]).get("gamematerial", "C").upper()


def texture_letter(name, letter, cache):
    if name not in cache:
        params = mesh._vmt_params(mesh._cleanpath(mesh.original_name(name))) or {}
        prop = params.get("$surfaceprop")
        cache[name] = letter(prop if isinstance(prop, str) else "default")
    return cache[name]


def faces(bsp, index, letter, cache):
    """(triangle in Source units, letter) of one brush model."""
    row = bsp.models[index]
    for p, side, start, num, tid, di, off, area in bsp.faces[row[11]:row[11] + row[12]]:
        *uvs, flags, j = bsp.infos[tid]
        name = bsp.tex[j][0]
        if flags & (0x80 | 4 | 2) or num < 3 or name.startswith(("tools/", "effects/", "decals/")):
            continue
        pts = bsp.surf[start:start + num].astype(float)
        kind = texture_letter(name, letter, cache)
        for k in range(1, len(pts) - 1):
            yield pts[[0, k, k + 1]], kind


def model_letter(path, letter):
    return letter(solid(path).get("surfaceprop", "default"))


def unmodulate(image):
    """Source DecalModulate (grey = untouched) as colour plus coverage."""
    data = np.asarray(image).astype(np.float32)
    lum = data[..., :3] @ np.array([.299, .587, .114], np.float32)
    neutral = float(np.median(np.concatenate((lum[0], lum[-1], lum[:, 0], lum[:, -1]))))
    dark = np.clip((neutral - 4 - lum) / (neutral * .7), 0, 1)
    light = np.clip((lum - neutral - 4) / (255 - neutral), 0, 1)
    out = np.zeros_like(data)
    out[..., :3] = np.where((lum > neutral)[..., None], np.minimum(data[..., :3], 210), data[..., :3] * .3)
    out[..., 3] = np.maximum(dark, light * .8) * data[..., 3]
    return Image.fromarray(np.clip(out, 0, 255).astype(np.uint8), "RGBA")


def decals():
    text = re.sub(r"//[^\n]*", "", mesh.get("mm/scripts/decals_subrect.txt").decode("latin1"))
    out = {}
    for code, group in GROUPS.items():
        body = re.search(r'"%s"\s*\{([^}]*)\}' % re.escape(group), text)
        rows = []
        for name in re.findall(r'"(decals/[^"]+)"', body[1]) if body else ():
            params = mesh._vmt_params(name.lower()) or {}
            texture = mesh._cleanpath(params.get("$basetexture"))
            image, why = mesh._tex(texture)
            if image is None:
                print("fallback", name, why)
                continue
            stem = "_".join(texture.split("/")[-2:])  # wood and glass both own shot1..5
            unmodulate(image.convert("RGBA")).save(OUT / (stem + ".png"))
            size = max(image.size) * float(params.get("$decalscale", .1)) * 2.54
            rows.append(dict(texture=stem, size=round(size, 2), axis=AXIS.get(texture.rsplit("/", 1)[-1], 0) if code != "Y" else 0))
        if rows:
            out[code] = rows
    return out


def swings():
    """{layer label: strike cycle, blade angle, range, kick}."""
    m = mesh.get("mm/models/npc/player/first_basic.mdl")

    def i32(b, at):
        return struct.unpack_from("<i", b, at)[0]

    def text(b, at):
        return b[at:b.index(b"\0", at)].decode("latin1")

    out = {}
    for g in range(i32(m, 336)):
        at = i32(m, 340) + g * 8
        anim = mesh.get("mm/" + text(m, at + i32(m, at + 4)).replace("\\", "/").lower())
        for i in range(i32(anim, 188)):
            s = i32(anim, 192) + i * 212
            label = text(anim, s + i32(anim, s + 4))
            low = label.lower()
            kick = "kick" in low and low.startswith("layer_")
            strike = low.startswith("layer_fastattack_") or \
                low.startswith("layer_bigslash_") and low.endswith("_out")
            if not (kick or strike) or low.endswith("_end") or "bow" in low or "spell" in low:
                continue
            events = {}
            for j in range(i32(anim, s + 24)):
                e = s + i32(anim, s + 28) + j * 80
                events.setdefault(i32(anim, e + 4), (struct.unpack_from("<f", anim, e)[0],
                                                     anim[e + 12:e + 76].split(b"\0")[0].decode("latin1")))
            # 2186 carries the strike and the angle of the cut; 2102 otherwise.
            cycle, option = events.get(2186) or events.get(2102) or (.35, "")
            try:
                angle = float(option)
            except ValueError:
                angle = 90.0 if "_t_out" in low else 0.0
            sword = "_sword" in low or "dagger" in low
            if kick:
                out[label] = dict(cycle=.35, angle=0, range=RANGE * 2.54, kick=True, sharp=False)
            else:
                out[label] = dict(cycle=round(max(cycle, .02), 3), angle=angle, range=RANGE * 2.54,
                                  kick=False, sharp=sword)
    return out


def export():
    if not (Path(os.environ["RB_HOST"]).expanduser() / ".ashen-l00-sandbox").is_file():
        raise SystemExit("RB_HOST nie wskazuje oznaczonej lokalnej kopii")
    OUT.mkdir(exist_ok=True)
    letter, cache, bsp = letters(), {}, Bsp()
    triangles = list(faces(bsp, 0, letter, cache))
    with open(OUT / "world.bin", "wb") as f:
        f.write(struct.pack("<4sI", b"IMW1", len(triangles)))
        for points, kind in triangles:
            f.write(struct.pack("<9fI", *game(points).ravel(), ord(kind)))
    meshes = {}
    # Engine static props and the scene details share model names.
    for path, node in json.loads((PRIVATE / "L00Materials/props.json").read_text())["paths"].items():
        meshes[node] = model_letter(path, letter)
    for row in json.loads((PRIVATE / "L00Entities/entities.json").read_text())["slots"]:
        if not row["mesh"]:
            continue
        if row["model"].startswith("*"):
            count = collections.Counter(k for _, k in faces(bsp, int(row["model"][1:]), letter, cache))
            if count:
                meshes[row["mesh"]] = count.most_common(1)[0][0]
        else:
            meshes[row["mesh"]] = model_letter(row["model"], letter)
    for part in json.loads((PRIVATE / "L00Extras/extras.json").read_text())["parts"]:
        if part["kind"] == "prop":
            meshes[part["mesh"]] = model_letter(part["source"].lower(), letter)
    meshes["Planks"] = model_letter("models/props/debris/planks/plank01.mdl", letter)
    meshes["TunnelCrate"] = model_letter("models/props/tools/humans/crates/cratea_small4.mdl", letter)
    out = dict(version=1, meshes=meshes, decals=decals(), swings=swings())
    (OUT / "impacts.json").write_text(json.dumps(out, indent=1))
    print("L00Impacts tris=%d" % len(triangles), collections.Counter(k for _, k in triangles),
          "meshes=%d" % len(meshes), collections.Counter(meshes.values()),
          "decals=" + str({k: len(v) for k, v in out["decals"].items()}), "swings=%d" % len(out["swings"]))
    for label, s in sorted(out["swings"].items()):
        if "sword_noshield" in label:
            print(" ", label, s["cycle"], s["angle"])


def export_later():
    """Material letters of the world and meshes of RB_MAP."""
    import model
    from l01_entities import map_file
    from maps import NAME, TAG

    if not (Path(os.environ["RB_HOST"]).expanduser() / ".ashen-l00-sandbox").is_file():
        raise SystemExit("RB_HOST nie wskazuje oznaczonej lokalnej kopii")
    mesh.b = model.b = map_file().read_bytes()
    mesh._pakcache = (None, {})
    letter, cache, bsp = letters(), {}, Bsp()
    triangles = list(faces(bsp, 0, letter, cache))
    out = PRIVATE / (TAG + "Impacts")
    out.mkdir(exist_ok=True)
    with open(out / "world.bin", "wb") as f:
        f.write(struct.pack("<4sI", b"IMW1", len(triangles)))
        for points, kind in triangles:
            f.write(struct.pack("<9fI", *game(points).ravel(), ord(kind)))
    meshes = {node: model_letter(path, letter) for path, node in
              json.loads((PRIVATE / NAME / "props.json").read_text())["paths"].items()}
    for row in json.loads((PRIVATE / (TAG + "Entities/entities.json")).read_text())["slots"]:
        if not row["mesh"]:
            continue
        if row["model"].startswith("*"):
            count = collections.Counter(k for _, k in faces(bsp, int(row["model"][1:]), letter, cache))
            if count:
                meshes[row["mesh"]] = count.most_common(1)[0][0]
        else:
            meshes[row["mesh"]] = model_letter(row["model"], letter)
    (out / "impacts.json").write_text(json.dumps(dict(version=1, meshes=meshes), indent=1))
    print("%sImpacts tris=%d" % (TAG, len(triangles)), collections.Counter(k for _, k in triangles),
          "meshes=%d" % len(meshes), collections.Counter(meshes.values()))


if __name__ == "__main__":
    export_later() if os.environ.get("RB_MAP") else export()
