"""Export the L00 chest lid and sword from the marked local RB_HOST copy."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import struct

import actors
import mesh
import model


ROOT = Path(os.environ["RB_HOST"]).expanduser().resolve() / "game"
OUT = Path("Private/L00Chest")
MODELS = (
    ("ChestLid", "models/props/furnitures/humans/chests/big_chest_metal_cov01.mdl"),
    ("ChestSword", "models/items/weapons/sword_short/sword_short.mdl"),
)
ASSETS = {
    name: f"/Game/L00Chest/{name}/StaticMeshes/{name}.{name}"
    for name, _ in MODELS
}


def verify_source():
    marker = ROOT.parent / ".ashen-l00-sandbox"
    bsp = ROOT / "ashen_r2/maps/l00.bsp"
    if not marker.is_file():
        raise ValueError("RB_HOST nie wskazuje oznaczonej lokalnej kopii")
    if not bsp.is_file():
        raise ValueError("Brak L00 BSP w oznaczonej kopii RB_HOST")
    if hashlib.sha256(bsp.read_bytes()).digest() != hashlib.sha256(mesh.b).digest():
        raise ValueError("Parser L00 nie używa BSP wskazanego przez RB_HOST")


def verify_glb(path: Path, node_name: str):
    raw = path.read_bytes()
    if len(raw) < 20:
        raise ValueError(f"Niekompletny GLB {path.name}")
    magic, version, total, json_size, chunk_type = struct.unpack_from("<4sIIII", raw)
    if (magic != b"glTF" or version != 2 or total != len(raw)
            or chunk_type != int.from_bytes(b"JSON", "little")
            or 20 + json_size > len(raw)):
        raise ValueError(f"Niepoprawny kontener GLB {path.name}")
    doc = json.loads(raw[20:20 + json_size])
    if [node.get("name") for node in doc.get("nodes", [])] != [node_name]:
        raise ValueError(f"{path.name} musi zawierać węzeł {node_name}")
    if len(doc.get("meshes", [])) != 1 or not doc["meshes"][0].get("primitives"):
        raise ValueError(f"Brak geometrii w {path.name}")
    for primitive in doc["meshes"][0]["primitives"]:
        attrs = primitive.get("attributes", {})
        if primitive.get("mode", 4) != 4 or not all(
                key in attrs for key in ("POSITION", "NORMAL", "TEXCOORD_0")):
            raise ValueError(f"Niekompletna geometria w {path.name}")
        accessor = doc["accessors"][attrs["POSITION"]]
        if (accessor.get("count", 0) < 3 or len(accessor.get("min", [])) != 3
                or len(accessor.get("max", [])) != 3):
            raise ValueError(f"Niepoprawne bounds w {path.name}")


def export():
    verify_source()
    OUT.mkdir(parents=True, exist_ok=True)
    metadata = {"chapter": "L00", "lid_asset": ASSETS["ChestLid"],
                "sword_asset": ASSETS["ChestSword"]}
    for node_name, model_path in MODELS:
        f = actors.init()
        f.j["asset"]["generator"] = "Ashen Reborn L00 chest props (local RB_HOST)"
        _, _, vertices, parts, dirs = model.data(model_path)
        if not parts or any(len(faces) == 0 for _, faces in parts):
            raise ValueError(f"Brak kompletnej geometrii modelu {model_path}")
        actors.new(f, node_name)
        material_cache = {}
        fallback_cache = {}
        for label, faces in parts:
            if (faces.ndim != 2 or faces.shape[1] != 3 or faces.min() < 0
                    or faces.max() >= len(vertices)):
                raise ValueError(f"Niepoprawne indeksy geometrii modelu {model_path}")
            substrate = mesh.matkey(label + " " + model_path)
            try:
                pair = actors.original(label, dirs)
            except Exception:
                pair = None
            if pair:
                exact_key = (label, tuple(dirs or ()))
                if exact_key not in material_cache:
                    material_cache[exact_key] = mesh.bake(
                        f, "ChestMaterial%02d" % len(material_cache), *pair,
                        exact=True, n=2048, substrate=substrate)
                material = material_cache[exact_key]
            else:
                if substrate not in fallback_cache:
                    fallback_cache[substrate] = mesh.bake(
                        f, "ChestFallback%02d" % len(fallback_cache),
                        n=512, substrate=substrate)
                material = fallback_cache[substrate]
            f.part(mesh.gl(vertices[:, 4:7], (0, 0, 0)), vertices[:, 10:12],
                   faces, material)
        if not f.j["meshes"][-1]["primitives"]:
            raise ValueError(f"Brak prymitywów GLB dla {model_path}")
        glb = OUT / f"{node_name}.glb"
        f.save(glb)
        verify_glb(glb, node_name)
        print(f"{node_name}: {len(parts)} części, {len(material_cache)} dokładnych, "
              f"{len(fallback_cache)} zastępczych materiałów")
    (OUT / "chest.json").write_text(
        json.dumps(metadata, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8")
    print("L00 chest • 2 modele • Private/L00Chest", flush=True)


if __name__ == "__main__":
    export()
