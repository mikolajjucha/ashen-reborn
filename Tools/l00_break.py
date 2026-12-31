"""CPU part of the web and break fixes. Run from Private/.

Writes only L00Break/break.json (or the directory given as argument):
where each original break piece sits inside its parent model, and which
imported materials were $additive cobwebs in the game's VMTs.
"""
import json
import struct
import sys
from pathlib import Path

import numpy as np
from PIL import Image
import io

import mesh
import model

out = Path(sys.argv[1] if len(sys.argv) > 1 else "L00Break")


def pieces():
    names = json.loads(Path("L00Gibs/gibs.json").read_text())["models"]
    result = {}
    for name, path in names.items():
        if not name.startswith(("Barrel", "CrateD", "CrateA", "Plank")):
            continue
        xyz = model.data(path)[2][:, 4:7]
        x, y, z = (xyz.min(0) + xyz.max(0)) * .5
        yaw = 0
        # plank01b1 is authored a quarter turn away from its parent plank.
        if path.endswith("plank01b1.mdl"):
            x, y, yaw = -y, x, 90
        # Source model units to UE centimetres in the parent's frame.
        result[name] = [round(float(x) * 2.54, 2), round(float(-y) * 2.54, 2), round(float(z) * 2.54, 2), -yaw]
    return result


def webs():
    """{imported material name: mean linear luminance of its threads}."""
    props = json.loads(Path("L00Materials/props.json").read_text())["paths"]
    data = Path("L00Materials/Details.glb").read_bytes()
    size = struct.unpack_from("<I", data, 12)[0]
    doc = json.loads(data[20:20 + size])
    blob = data[28 + size:]
    meshes = {n["name"]: doc["meshes"][n["mesh"]] for n in doc["nodes"] if "mesh" in n}
    result = {}
    for path, node in props.items():
        try:
            _, _, _, parts, dirs = model.data(path)
        except Exception:
            continue
        primitives = meshes.get(node, {}).get("primitives", [])
        for index, (label, _) in enumerate(parts):
            for folder in dirs:
                params = mesh._vmt_params(mesh._cleanpath(folder + label))
                if params is None:
                    continue
                web = "web" in label.lower() or "toile" in label.lower()
                if web and params.get("$additive") and index < len(primitives):
                    material = doc["materials"][primitives[index]["material"]]
                    texture = material["pbrMetallicRoughness"]["baseColorTexture"]["index"]
                    view = doc["bufferViews"][doc["images"][doc["textures"][texture]["source"]]["bufferView"]]
                    start = view.get("byteOffset", 0)
                    image = np.asarray(Image.open(io.BytesIO(blob[start:start + view["byteLength"]]))
                                       .convert("RGBA"), float) / 255
                    linear = image[..., :3] ** 2.2 @ [.2126, .7152, .0722]
                    weight = image[..., 3]
                    result[material["name"]] = round(float((linear * weight).sum() / weight.sum()), 4)
                break
    return result


out.mkdir(parents=True, exist_ok=True)
spec = dict(pieces=pieces(), webs=webs())
(out / "break.json").write_text(json.dumps(spec))
print("l00-break pieces", len(spec["pieces"]), "webs", spec["webs"])
