"""Export the four L00 Plank01 props from the marked local RB_HOST copy."""
from __future__ import annotations

import hashlib
import json
import math
import os
from pathlib import Path
import re
import struct

import actors
import mesh
import model


ROOT = Path(os.environ["RB_HOST"]).expanduser().resolve() / "game"
OUT = Path("Private/L00Planks")
ANCHOR = (1408.0, 320.0, -416.0)
MODEL = "models/props/debris/planks/Plank01.mdl"
TARGETS = tuple("tuto_physics.break.planks01." + letter for letter in "abcd")
ASSET_PATH = "/Game/L00Planks/Planks/StaticMeshes/Planks.Planks"


def entities():
    marker = ROOT.parent / ".ashen-l00-sandbox"
    bsp = ROOT / "ashen_r2/maps/l00.bsp"
    if not marker.is_file():
        raise ValueError("RB_HOST nie wskazuje oznaczonej lokalnej kopii")
    if not bsp.is_file():
        raise ValueError("Brak L00 BSP w oznaczonej kopii RB_HOST")
    raw = bsp.read_bytes()
    if hashlib.sha256(raw).digest() != hashlib.sha256(mesh.b).digest():
        raise ValueError("Parser L00 nie używa BSP wskazanego przez RB_HOST")
    text = mesh.lump(0).decode("latin1")
    blocks = re.findall(r"\{([^{}]*)\}", text)
    return [dict(re.findall(r'"([^"\\]*)"\s*"([^"\\]*)"', b)) for b in blocks]


def source_transform(entity):
    try:
        p = tuple(float(x) for x in entity["origin"].split())
        a = tuple(float(x) for x in entity.get("angles", "0 0 0").split())
    except (KeyError, ValueError):
        raise ValueError(f"Niepoprawna transformacja encji {entity.get('targetname', '?')}")
    if len(p) != 3 or len(a) != 3 or not all(math.isfinite(v) for v in p + a):
        raise ValueError(f"Niepoprawna transformacja encji {entity.get('targetname', '?')}")
    x, y, z = p
    pitch, yaw, roll = a
    return ((x - ANCHOR[0]) * 2.54, (ANCHOR[1] - y) * 2.54,
            (z - ANCHOR[2]) * 2.54, roll, -pitch, -yaw)


def select_entities():
    all_entities = entities()
    selected = []
    for target in TARGETS:
        matches = [e for e in all_entities if e.get("targetname") == target]
        if len(matches) != 1:
            raise ValueError(f"Oczekiwano jednej encji {target}, znaleziono {len(matches)}")
        entity = matches[0]
        path = entity.get("model", "").replace("\\", "/").lower()
        if path != MODEL.lower():
            raise ValueError(f"Nieoczekiwany model dla {target}: {path}")
        selected.append(source_transform(entity))
    return selected


def verify_glb(path):
    raw = path.read_bytes()
    magic, version, total, json_size, chunk_type = struct.unpack_from("<4sIIII", raw)
    if magic != b"glTF" or version != 2 or total != len(raw) or chunk_type != int.from_bytes(b"JSON", "little"):
        raise ValueError("Niepoprawny kontener Planks.glb")
    doc = json.loads(raw[20:20 + json_size])
    if [node.get("name") for node in doc.get("nodes", [])] != ["Plank01"]:
        raise ValueError("Planks.glb musi zawierać węzeł Plank01")
    if len(doc.get("meshes", [])) != 1 or not doc["meshes"][0].get("primitives"):
        raise ValueError("Planks.glb musi zawierać geometrię Plank01")
    for primitive in doc["meshes"][0]["primitives"]:
        if primitive.get("mode", 4) != 4 or not all(k in primitive.get("attributes", {}) for k in ("POSITION", "NORMAL", "TEXCOORD_0")):
            raise ValueError("Niekompletna geometria GLB Plank01")
        accessor = doc["accessors"][primitive["attributes"]["POSITION"]]
        if accessor.get("count", 0) < 3 or len(accessor.get("min", [])) != 3 or len(accessor.get("max", [])) != 3:
            raise ValueError("Niepoprawne bounds geometrii Plank01")


def export():
    (OUT / "assets").mkdir(parents=True, exist_ok=True)
    transforms = select_entities()
    f = actors.init()
    f.j["asset"]["generator"] = "Ashen Reborn L00 Plank01 (local RB_HOST)"
    material_cache = {}
    fallback_cache = {}
    _, _, vertices, parts, dirs = model.data(MODEL.lower())
    if not parts or any(len(faces) == 0 for _, faces in parts):
        raise ValueError(f"Brak kompletnej geometrii modelu {MODEL}")
    actors.new(f, "Plank01")
    triangles = sum(len(faces) for _, faces in parts)
    for label, faces in parts:
        if faces.ndim != 2 or faces.shape[1] != 3 or faces.min() < 0 or faces.max() >= len(vertices):
            raise ValueError(f"Niepoprawne indeksy geometrii modelu {MODEL}")
        substrate = mesh.matkey(label + " " + MODEL)
        try:
            pair = actors.original(label, dirs)
        except Exception:
            pair = None
        if pair:
            exact_key = (label, tuple(dirs or ()))
            if exact_key not in material_cache:
                material_cache[exact_key] = mesh.bake(
                    f, "PlanksMaterial%02d" % len(material_cache), *pair,
                    exact=True, n=2048, substrate=substrate)
            material = material_cache[exact_key]
        else:
            if substrate not in fallback_cache:
                fallback_cache[substrate] = mesh.bake(
                    f, "PlanksFallback%02d" % len(fallback_cache),
                    n=512, substrate=substrate)
            material = fallback_cache[substrate]
        f.part(mesh.gl(vertices[:, 4:7], (0, 0, 0)), vertices[:, 10:12],
               faces, material)
    if not f.j["meshes"][-1]["primitives"]:
        raise ValueError(f"Brak prymitywów GLB dla {MODEL}")

    glb = OUT / "assets/Planks.glb"
    # File.save names the lone mesh and node from the output filename stem.
    named_glb = OUT / "assets/Plank01.glb"
    f.save(named_glb)
    named_glb.replace(glb)
    rows = [[ASSET_PATH, *transform] for transform in transforms]
    if len(rows) != 4 or any(len(row) != 7 for row in rows):
        raise AssertionError("Oczekiwano czterech wierszy transformacji desek L00")
    verify_glb(glb)
    metadata = {
        "chapter": "L00",
        "coordinate_conversion": {
            "origin_source": list(ANCHOR),
            "source_units_to_centimeters": 2.54,
            "ue_axes_from_source": ["+X", "-Y", "+Z"],
            "angles": "roll, -pitch, -yaw",
        },
        "targetnames": list(TARGETS),
        "rows": rows,
    }
    (OUT / "planks.json").write_text(
        json.dumps(metadata, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8")
    print(f"L00 Plank01 • {triangles} trójkątów • {len(material_cache) + len(fallback_cache)} materiałów • Private/L00Planks", flush=True)
    for target, row in zip(TARGETS, rows):
        print(f"{target}: " + ", ".join(f"{v:.3f}" for v in row[1:]), flush=True)


if __name__ == "__main__":
    export()
