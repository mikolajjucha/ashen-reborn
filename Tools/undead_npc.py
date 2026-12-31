"""Export a single calibration pose of L00 npc_undead from the marked local RB_HOST copy."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import struct

import numpy as np

import actors
import codec
import mesh
import model
import rig


ROOT = Path(os.environ["RB_HOST"]).expanduser().resolve() / "game"
OUT = Path("Private/L00Undead")
NODE_NAME = "UndeadIdle"
MODEL_PATH = "models/npc/undead/npc_undead.mdl"
ANIM_PATH = "mm/models/npc/undead/npc_undead_animations.mdl"
ANIM_NAME = "@combatidle"
ANIM_INDEX = 2
ANIM_FRAME = 0
ASSET_PATH = f"/Game/L00Undead/{NODE_NAME}/StaticMeshes/{NODE_NAME}.{NODE_NAME}"


def verify_source():
    marker = ROOT.parent / ".ashen-l00-sandbox"
    bsp = ROOT / "ashen_r2/maps/l00.bsp"
    if not marker.is_file():
        raise ValueError("RB_HOST nie wskazuje oznaczonej lokalnej kopii")
    if not bsp.is_file():
        raise ValueError("Brak L00 BSP w oznaczonej kopii RB_HOST")
    if hashlib.sha256(bsp.read_bytes()).digest() != hashlib.sha256(mesh.b).digest():
        raise ValueError("Parser L00 nie używa BSP wskazanego przez RB_HOST")


def read_bones(mdl_bytes: bytes) -> list[tuple[str, int]]:
    if mdl_bytes[:4] != b"IDST" or model.I(mdl_bytes, 4) != 44:
        raise ValueError("Niepoprawny nagłówek MDL")
    count = model.I(mdl_bytes, 156)
    offset = model.I(mdl_bytes, 160)
    bones = []
    for x in range(offset, offset + count * 216, 216):
        bones.append((model.st(mdl_bytes, x + model.I(mdl_bytes, x)), model.I(mdl_bytes, x + 4)))
    return bones


def verify_animation(anim_bytes: bytes, mdl_bones: list[tuple[str, int]]) -> dict:
    anim_bones = read_bones(anim_bytes)
    if mdl_bones != anim_bones:
        raise ValueError(
            f"Niezgodność kości MDL ({len(mdl_bones)}) vs animacje ({len(anim_bones)})"
        )
    anim_count = model.I(anim_bytes, 180)
    if not (0 <= ANIM_INDEX < anim_count):
        raise ValueError(f"Brak animacji idx={ANIM_INDEX} (dostępne: {anim_count})")
    header = model.I(anim_bytes, 184) + 100 * ANIM_INDEX
    name = model.st(anim_bytes, header + model.I(anim_bytes, header + 4))
    fps = float(struct.unpack_from("<f", anim_bytes, header + 8)[0])
    frames = model.I(anim_bytes, header + 16)
    sections = model.I(anim_bytes, header + 52)
    if name != ANIM_NAME:
        raise ValueError(f"Oczekiwano animacji {ANIM_NAME!r} pod idx={ANIM_INDEX}, jest {name!r}")
    if not (0 <= ANIM_FRAME < frames) or sections:
        raise ValueError(f"Nieobsługiwana klatka {ANIM_FRAME}/{frames} (sections={sections})")
    return {
        "name": name,
        "index": ANIM_INDEX,
        "frame": ANIM_FRAME,
        "fps": round(fps, 3),
        "frames": frames,
    }


def _vmt_param(vmt_text: str, key: str) -> str | None:
    match = re.search(rf'"{re.escape(key)}"\s+"([^"]+)"', vmt_text, flags=re.IGNORECASE)
    if not match:
        return None
    rel = match.group(1).strip().replace("\\", "/").lstrip("/").lower()
    if not rel.endswith(".vtf"):
        rel += ".vtf"
    return "mm/materials/" + rel


def load_local_material(label: str, dirs: list[str]):
    key = label.lower()
    base_path = None
    normal_path = None
    for d in dirs:
        folder = d.lower().replace("\\", "/").strip("/")
        vmt_key = f"mm/materials/{folder}/{key}.vmt"
        if vmt_key in codec.files:
            vmt_text = codec.get(vmt_key).decode("latin1", errors="replace")
            base_path = _vmt_param(vmt_text, "$baseTexture")
            normal_path = _vmt_param(vmt_text, "$bumpmap")
            break
    if not base_path:
        for d in dirs:
            folder = d.lower().replace("\\", "/").strip("/")
            candidate = f"mm/materials/{folder}/{key}.vtf"
            if candidate in codec.files:
                base_path = candidate
                norm_candidate = f"mm/materials/{folder}/{key}_normal.vtf"
                if norm_candidate in codec.files:
                    normal_path = norm_candidate
                break
    if not base_path or base_path not in codec.files:
        raise ValueError(f"Brak lokalnej tekstury albedo dla materiału {label!r}")
    base_img = codec.decode(codec.get(base_path))
    normal_img = None
    if normal_path and normal_path in codec.files:
        normal_img = codec.decode(codec.get(normal_path))
    else:
        normal_path = None
    return base_img, normal_img, {"base": base_path, "normal": normal_path}


def verify_glb(path: Path, node_name: str, expected_feet_m: float):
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
    if not doc.get("materials") or not doc.get("images"):
        raise ValueError(f"Brak osadzonych materiałów/tekstur w {path.name}")
    min_y = float("inf")
    max_y = float("-inf")
    for primitive in doc["meshes"][0]["primitives"]:
        attrs = primitive.get("attributes", {})
        if primitive.get("mode", 4) != 4 or not all(
                key in attrs for key in ("POSITION", "NORMAL", "TEXCOORD_0")):
            raise ValueError(f"Niekompletna geometria w {path.name}")
        accessor = doc["accessors"][attrs["POSITION"]]
        if (accessor.get("count", 0) < 3 or len(accessor.get("min", [])) != 3
                or len(accessor.get("max", [])) != 3):
            raise ValueError(f"Niepoprawne bounds w {path.name}")
        min_y = min(min_y, float(accessor["min"][1]))
        max_y = max(max_y, float(accessor["max"][1]))
    if abs(min_y - expected_feet_m) > 0.002:
        raise ValueError(
            f"Niezgodna wysokość stóp w GLB: {min_y:.4f} m vs {expected_feet_m:.4f} m"
        )
    height_m = max_y - min_y
    if not (1.4 <= height_m <= 2.2):
        raise ValueError(f"Nieoczekiwana wysokość modelu w GLB: {height_m:.3f} m")


def export():
    verify_source()
    OUT.mkdir(parents=True, exist_ok=True)

    obj = rig.data(MODEL_PATH)
    _, bones, vertices, parts, dirs = obj
    if not parts or any(len(faces) == 0 for _, faces in parts):
        raise ValueError(f"Brak kompletnej geometrii modelu {MODEL_PATH}")

    anim_bytes = rig.get(ANIM_PATH)
    pose_info = verify_animation(anim_bytes, bones)

    mats = rig.pose(anim_bytes, ANIM_INDEX, ANIM_FRAME)
    posed = rig.skin(obj, mats)
    if not np.isfinite(posed).all():
        raise ValueError("Nieskończone lub NaN współrzędne po skinningu")

    min_in = posed.min(axis=0)
    max_in = posed.max(axis=0)
    feet_z_cm = float(min_in[2]) * 2.54
    if abs(feet_z_cm) > 3.0:
        raise ValueError(f"Pozycja stóp poza zakresem kalibracji: {feet_z_cm:+.2f} cm")

    bone_index = {name: idx for idx, (name, _) in enumerate(bones)}
    toe_z_cm = {}
    for toe in ("SK_L_Toe", "SK_R_Toe"):
        if toe not in bone_index:
            raise ValueError(f"Brak kości stopy {toe}")
        z_cm = float(mats[bone_index[toe], 2, 3]) * 2.54
        if not (0.0 <= z_cm <= 10.0):
            raise ValueError(f"Nieoczekiwana wysokość kości {toe}: {z_cm:.2f} cm")
        toe_z_cm[toe] = round(z_cm, 3)

    f = actors.init()
    f.j["asset"]["generator"] = "Ashen Reborn L00 npc_undead calibration (local RB_HOST)"
    actors.new(f, NODE_NAME)

    material_cache = {}
    texture_info = {}
    triangles = 0
    for label, faces in parts:
        if (faces.ndim != 2 or faces.shape[1] != 3 or faces.min() < 0
                or faces.max() >= len(vertices)):
            raise ValueError(f"Niepoprawne indeksy geometrii modelu {MODEL_PATH}")
        if label not in material_cache:
            base_img, normal_img, info = load_local_material(label, dirs)
            texture_info[label] = info
            material_cache[label] = mesh.bake(
                f, f"Local_{label}", base_img, normal_img, n=1024, substrate="brown_leather"
            )
        f.part(mesh.gl(posed, (0, 0, 0)), vertices[:, 10:12], faces, material_cache[label])
        triangles += int(len(faces))

    if not f.j["meshes"][-1]["primitives"]:
        raise ValueError(f"Brak prymitywów GLB dla {MODEL_PATH}")

    glb = OUT / f"{NODE_NAME}.glb"
    f.save(glb)
    verify_glb(glb, NODE_NAME, float(min_in[2]) * 0.0254)

    metadata = {
        "chapter": "L00",
        "asset": ASSET_PATH,
        "node": NODE_NAME,
        "calibration_only": True,
        "animation_sync": False,
        "model": MODEL_PATH,
        "animations": ANIM_PATH,
        "pose": pose_info,
        "bones": {"count": len(bones), "matched": True},
        "textures": texture_info,
        "vertices": int(len(vertices)),
        "triangles": triangles,
        "bounds_source_in": {
            "min": [round(float(v), 3) for v in min_in],
            "max": [round(float(v), 3) for v in max_in],
        },
        "bounds_ue_cm": {
            "min": [round(float(v) * 2.54, 3) for v in min_in],
            "max": [round(float(v) * 2.54, 3) for v in max_in],
        },
        "feet_z_cm": round(feet_z_cm, 3),
        "toe_bones_z_cm": toe_z_cm,
    }
    (OUT / "undead.json").write_text(
        json.dumps(metadata, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(
        f"{NODE_NAME}: {len(bones)} kości (zgodne), {len(vertices)} wierzchołków, "
        f"{triangles} trójkątów, stopy Z={feet_z_cm:+.3f} cm, "
        f"wysokość={(float(max_in[2] - min_in[2]) * 2.54):.1f} cm • Private/L00Undead",
        flush=True,
    )


if __name__ == "__main__":
    export()
