"""Export the three L00 entrance meshes from the marked local RB_HOST copy."""
from __future__ import annotations

import hashlib
import json
import math
import os
from pathlib import Path
import re

import actors
import mesh
import model


ROOT = Path(os.environ["RB_HOST"]).expanduser().resolve() / "game"
OUT = Path("Private/L00Entrance")
ANCHOR = (1408.0, 320.0, -416.0)
OBJECTS = (
    ("Key", "spiderkey.mdl", "Key"),
    ("Key_start", "spiderlight.mdl", "Key_start"),
    ("door01.door.MDL", "l05_magicdoor.mdl", "door01_door_MDL"),
)


def entities():
    """Return the L00 entity dictionary and its BSP fingerprint."""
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
    for targetname, expected_model, _ in OBJECTS:
        matches = [e for e in all_entities if e.get("targetname") == targetname]
        if len(matches) != 1:
            raise ValueError(f"Oczekiwano jednej encji {targetname}, znaleziono {len(matches)}")
        entity = matches[0]
        actual = Path(entity.get("model", "")).name.lower()
        if actual != expected_model:
            raise ValueError(f"Model encji {targetname} nie zgadza się z oczekiwanym typem")
        selected.append((targetname, entity.get("model", "").replace("\\", "/").lower(),
                         source_transform(entity)))
    return selected


def export():
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "assets").mkdir(exist_ok=True)
    chosen = select_entities()
    f = actors.init()
    f.j["asset"]["generator"] = "Ashen Reborn L00 entrance props (local RB_HOST)"
    material_cache = {}
    for (targetname, expected_model, node_name), (_, model_path, _) in zip(OBJECTS, chosen):
        if Path(model_path).name != expected_model:
            raise ValueError(f"Model encji {targetname} nie zgadza się z oczekiwanym typem")
        _, _, vertices, parts, dirs = model.data(model_path)
        if not parts or any(len(faces) == 0 for _, faces in parts):
            raise ValueError(f"Brak kompletnej geometrii modelu {model_path}")
        actors.new(f, node_name)
        for label, faces in parts:
            material, reason = actors.dress(
                f, label, dirs, model_path, material_cache, "Entrance_")
            if reason:
                print(f"Zamiennik: {model_path} | {label} | {reason}", flush=True)
            f.part(mesh.gl(vertices[:, 4:7], (0, 0, 0)), vertices[:, 10:12],
                   faces, material)
        if not f.j["meshes"][-1]["primitives"]:
            raise ValueError(f"Brak prymitywów GLB dla {model_path}")

    glb = OUT / "assets/Entrance.glb"
    f.save(glb)
    # UE GLB import uses the node names as StaticMesh asset names.
    object_paths = [
        "/Game/L00Entrance/Entrance/StaticMeshes/{}.{}".format(node, node)
        for _, _, node in OBJECTS
    ]
    rows = [[path, *transform] for path, (_, _, transform) in zip(object_paths, chosen)]
    if len(rows) != 3 or [r[0] for r in rows] != object_paths:
        raise AssertionError("Niepoprawna kolejność wierszy wejścia L00")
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
    (OUT / "entrance.json").write_text(
        json.dumps(metadata, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8")
    print("L00 entrance • 3 modele • {} materiałów • Private/L00Entrance".format(
        len(material_cache)), flush=True)


if __name__ == "__main__":
    export()
