"""Export the L00 tutorial tunnel crate from the marked local RB_HOST copy."""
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
OUT = Path("Private/L00Tunnel")
ANCHOR = (1408.0, 320.0, -416.0)
MODEL = "models/props/tools/humans/crates/cratea_small4.mdl"
TARGET = "tuto_physics.planks"
PLANK_ASSET = "/Game/L00Planks/Planks/StaticMeshes/Planks.Planks"
CRATE_ASSET = "/Game/L00Tunnel/TunnelCrate/TunnelCrate/StaticMeshes/TunnelCrate.TunnelCrate"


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
    return [dict(re.findall(r'"([^"\\]*)"\s*"([^"\\]*)"', block))
            for block in blocks]


def source_transform(entity):
    try:
        p = tuple(float(value) for value in entity["origin"].split())
        a = tuple(float(value) for value in entity.get("angles", "0 0 0").split())
    except (KeyError, ValueError):
        raise ValueError(f"Niepoprawna transformacja encji {TARGET}")
    if len(p) != 3 or len(a) != 3 or not all(math.isfinite(v) for v in p + a):
        raise ValueError(f"Niepoprawna transformacja encji {TARGET}")
    x, y, z = p
    pitch, yaw, roll = a
    return ((x - ANCHOR[0]) * 2.54, (ANCHOR[1] - y) * 2.54,
            (z - ANCHOR[2]) * 2.54, roll, -pitch, -yaw)


def select_entities():
    selected = [entity for entity in entities()
                if entity.get("classname") == "prop_dynamic"
                and entity.get("targetname") == TARGET]
    if len(selected) != 3:
        raise ValueError(f"Oczekiwano trzech encji {TARGET}, znaleziono {len(selected)}")
    for entity in selected:
        path = entity.get("model", "").replace("\\", "/").lower()
        if path != "models/props/debris/planks/plank01.mdl":
            raise ValueError(f"Nieoczekiwany model encji {TARGET}: {path}")
    selected.sort(key=lambda entity: float(entity["origin"].split()[2]))
    return [(source_transform(entity), float(entity["origin"].split()[2]))
            for entity in selected]


def verify_glb(path):
    raw = path.read_bytes()
    magic, version, total, json_size, chunk_type = struct.unpack_from("<4sIIII", raw)
    if (magic != b"glTF" or version != 2 or total != len(raw)
            or chunk_type != int.from_bytes(b"JSON", "little")):
        raise ValueError("Niepoprawny kontener TunnelCrate.glb")
    doc = json.loads(raw[20:20 + json_size])
    if [node.get("name") for node in doc.get("nodes", [])] != ["TunnelCrate"]:
        raise ValueError("TunnelCrate.glb musi zawierać węzeł TunnelCrate")
    if len(doc.get("meshes", [])) != 1 or not doc["meshes"][0].get("primitives"):
        raise ValueError("TunnelCrate.glb musi zawierać geometrię skrzynki")
    for primitive in doc["meshes"][0]["primitives"]:
        if primitive.get("mode", 4) != 4 or not all(
                key in primitive.get("attributes", {})
                for key in ("POSITION", "NORMAL", "TEXCOORD_0")):
            raise ValueError("Niekompletna geometria GLB TunnelCrate")
        accessor = doc["accessors"][primitive["attributes"]["POSITION"]]
        if accessor.get("count", 0) < 3 or len(accessor.get("min", [])) != 3 or len(accessor.get("max", [])) != 3:
            raise ValueError("Niepoprawne bounds geometrii TunnelCrate")


def export():
    OUT.mkdir(parents=True, exist_ok=True)
    chosen = select_entities()
    f = actors.init()
    f.j["asset"]["generator"] = "Ashen Reborn L00 tunnel crate (local RB_HOST)"
    material_cache = {}
    fallback_cache = {}
    _, _, vertices, parts, dirs = model.data(MODEL)
    if not parts or any(len(faces) == 0 for _, faces in parts):
        raise ValueError(f"Brak kompletnej geometrii modelu {MODEL}")
    actors.new(f, "TunnelCrate")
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
                    f, "TunnelCrateMaterial%02d" % len(material_cache), *pair,
                    exact=True, n=2048, substrate=substrate)
            material = material_cache[exact_key]
        else:
            if substrate not in fallback_cache:
                fallback_cache[substrate] = mesh.bake(
                    f, "TunnelCrateFallback%02d" % len(fallback_cache),
                    n=512, substrate=substrate)
            material = fallback_cache[substrate]
        f.part(mesh.gl(vertices[:, 4:7], (0, 0, 0)), vertices[:, 10:12],
               faces, material)
    if not f.j["meshes"][-1]["primitives"]:
        raise ValueError(f"Brak prymitywów GLB dla {MODEL}")

    glb = OUT / "TunnelCrate.glb"
    f.save(glb)
    rows = [[PLANK_ASSET, *transform] for transform, _ in chosen]
    if len(rows) != 3 or any(len(row) != 7 for row in rows):
        raise AssertionError("Oczekiwano trzech wierszy transformacji tunelu L00")
    verify_glb(glb)
    metadata = {
        "chapter": "L00",
        "coordinate_conversion": {
            "origin_source": list(ANCHOR),
            "source_units_to_centimeters": 2.54,
            "ue_axes_from_source": ["+X", "-Y", "+Z"],
            "angles": "roll, -pitch, -yaw",
        },
        "crate_asset": CRATE_ASSET,
        "rows": rows,
        "targetname": TARGET,
    }
    (OUT / "tunnel.json").write_text(
        json.dumps(metadata, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8")
    print(f"L00 TunnelCrate • {triangles} trójkątów • {len(material_cache) + len(fallback_cache)} materiałów • Private/L00Tunnel", flush=True)
    for (_, z), row in zip(chosen, rows):
        print(f"Z Source {z:.3f}: " + ", ".join(f"{v:.3f}" for v in row[1:]), flush=True)


if __name__ == "__main__":
    export()
