"""Export the L00 gate grid and lever from the marked local RB_HOST copy."""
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
OUT = Path("Private/L00Gate")
ANCHOR = (1408.0, 320.0, -416.0)
OBJECTS = (
    ("GateGrid", "door02.door", "Spider_grid.mdl"),
    ("GateLever", "door02.lever.rot_button", "leverGeneric_M.mdl"),
)


def entities():
    """Return the L00 entity dictionary after validating the marked host BSP."""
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
        raise ValueError(f"Niepoprawna transformacja encji {entity.get('parentname', '?')}")
    if len(p) != 3 or len(a) != 3 or not all(math.isfinite(v) for v in p + a):
        raise ValueError(f"Niepoprawna transformacja encji {entity.get('parentname', '?')}")
    x, y, z = p
    pitch, yaw, roll = a
    return ((x - ANCHOR[0]) * 2.54, (ANCHOR[1] - y) * 2.54,
            (z - ANCHOR[2]) * 2.54, roll, -pitch, -yaw)


def select_entities():
    all_entities = entities()
    selected = []
    for node_name, parentname, expected_model in OBJECTS:
        matches = [e for e in all_entities
                   if e.get("classname") == "prop_dynamic"
                   and e.get("parentname") == parentname
                   and Path(e.get("model", "").replace("\\", "/")).name.lower()
                   == expected_model.lower()]
        if len(matches) != 1:
            raise ValueError(f"Oczekiwano jednej encji {parentname}/{expected_model}, znaleziono {len(matches)}")
        entity = matches[0]
        if entity.get("targetname"):
            raise ValueError(f"Encja {parentname} nie jest bez targetname")
        selected.append((node_name, entity.get("model", "").replace("\\", "/").lower(),
                         source_transform(entity)))
    return selected


def verify_glb(path, node_names):
    raw = path.read_bytes()
    magic, version, total, json_size, chunk_type = struct.unpack_from("<4sIIII", raw)
    if magic != b"glTF" or version != 2 or total != len(raw) or chunk_type != int.from_bytes(b"JSON", "little"):
        raise ValueError("Niepoprawny kontener Gate.glb")
    doc = json.loads(raw[20:20 + json_size])
    if [node.get("name") for node in doc.get("nodes", [])] != node_names:
        raise ValueError("Niepoprawna kolejność węzłów Gate.glb")
    if len(doc.get("meshes", [])) != 2 or any(not m.get("primitives") for m in doc["meshes"]):
        raise ValueError("GLB musi zawierać geometrię obu modeli")
    for item in doc["meshes"]:
        for primitive in item["primitives"]:
            if primitive.get("mode", 4) != 4 or not all(k in primitive.get("attributes", {}) for k in ("POSITION", "NORMAL", "TEXCOORD_0")):
                raise ValueError(f"Niekompletna geometria GLB: {item['name']}")
            accessor = doc["accessors"][primitive["attributes"]["POSITION"]]
            if accessor.get("count", 0) < 3 or len(accessor.get("min", [])) != 3 or len(accessor.get("max", [])) != 3:
                raise ValueError(f"Niepoprawne bounds geometrii: {item['name']}")


def export():
    (OUT / "assets").mkdir(parents=True, exist_ok=True)
    chosen = select_entities()
    f = actors.init()
    f.j["asset"]["generator"] = "Ashen Reborn L00 gate props (local RB_HOST)"
    material_cache = {}
    triangle_counts = []
    for (node_name, _, expected_model), (_, model_path, _) in zip(OBJECTS, chosen):
        if Path(model_path).name != expected_model.lower():
            raise ValueError(f"Model encji {node_name} nie zgadza się z oczekiwanym typem")
        _, _, vertices, parts, dirs = model.data(model_path)
        if not parts or any(len(faces) == 0 for _, faces in parts):
            raise ValueError(f"Brak kompletnej geometrii modelu {model_path}")
        actors.new(f, node_name)
        triangle_counts.append(sum(len(faces) for _, faces in parts))
        for label, faces in parts:
            if faces.ndim != 2 or faces.shape[1] != 3 or faces.min() < 0 or faces.max() >= len(vertices):
                raise ValueError(f"Niepoprawne indeksy geometrii modelu {model_path}")
            material, reason = actors.dress(
                f, label, dirs, model_path, material_cache, "Gate_")
            if reason:
                print(f"Zamiennik: {model_path} | {label} | {reason}", flush=True)
            f.part(mesh.gl(vertices[:, 4:7], (0, 0, 0)), vertices[:, 10:12],
                   faces, material)
        if not f.j["meshes"][-1]["primitives"]:
            raise ValueError(f"Brak prymitywów GLB dla {model_path}")

    glb = OUT / "assets/Gate.glb"
    f.save(glb)
    object_paths = [
        "/Game/L00Gate/Gate/StaticMeshes/{}.{}".format(node, node)
        for node, _, _ in OBJECTS
    ]
    rows = [[path, *transform] for path, (_, _, transform) in zip(object_paths, chosen)]
    if len(rows) != 2 or [r[0] for r in rows] != object_paths or any(len(r) != 7 for r in rows):
        raise AssertionError("Niepoprawna kolejność wierszy bramy L00")
    verify_glb(glb, [item[0] for item in OBJECTS])
    metadata = {
        "chapter": "L00",
        "coordinate_conversion": {
            "origin_source": list(ANCHOR),
            "source_units_to_centimeters": 2.54,
            "ue_axes_from_source": ["+X", "-Y", "+Z"],
            "angles": "roll, -pitch, -yaw",
        },
        "rows": rows,
    }
    (OUT / "gate.json").write_text(
        json.dumps(metadata, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8")
    print("L00 gate • GateGrid {} trójkątów • GateLever {} trójkątów • {} materiałów • Private/L00Gate".format(
        triangle_counts[0], triangle_counts[1], len(material_cache)), flush=True)
    for row in rows:
        print("{}: {}".format(row[0], ", ".join(f"{v:.3f}" for v in row[1:])), flush=True)


if __name__ == "__main__":
    export()
