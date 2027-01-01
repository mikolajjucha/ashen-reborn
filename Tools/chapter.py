"""Export the BSP of RB_MAP (L01_A by default) selected by gameinfo.txt for later UE integration."""
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import re
import struct

import numpy as np
import mesh
from maps import MAP, NAME, TAG


ROOT = Path(os.environ["RB_HOST"]) / "game"
CAMPAIGN = ROOT / f"ashen_campaign/maps/{MAP}.bsp"
SCENERY = ROOT / f"ashen_scenery/maps/{MAP}.bsp"
OUT = Path("Private") / NAME
ORIGIN = np.array([1408.0, 320.0, -416.0])


def select_maps(gameinfo):
    config = re.sub(r"//[^\n]*", "", gameinfo.read_text(encoding="latin1"))
    paths = re.search(r'(?i)"?SearchPaths"?\s*\{([^{}]*)\}', config)
    if not paths:
        raise SystemExit("Brak SearchPaths w gameinfo.txt")
    for entry in re.findall(r'(?im)^\s*"?Game"?[ \t]+"?([^"\s]+)', paths[1]):
        directory = entry.replace("\\", "/").replace("|gameinfo_path|", "mm/")
        candidate = ROOT / directory / f"maps/{MAP}.bsp"
        if candidate == SCENERY and candidate.is_file():
            return SCENERY, CAMPAIGN
        if candidate == CAMPAIGN:
            return CAMPAIGN, SCENERY
        if candidate.is_file():
            raise SystemExit(f"Nieporównana kopia {NAME} ma pierwszeństwo: {candidate}")
    raise SystemExit(f"Brak ścieżki Game do {NAME} w gameinfo.txt")


def lumps(data):
    if len(data) < 8 + 64 * 16:
        raise ValueError("Niepoprawny lub ucięty nagłówek BSP")
    ident, version = struct.unpack_from("<ii", data)
    if ident != 0x50534256:
        raise ValueError("Nieobsługiwany identyfikator BSP")
    result = []
    for i in range(64):
        offset, size = struct.unpack_from("<ii", data, 8 + i * 16)
        if offset < 0 or size < 0 or offset + size > len(data):
            raise ValueError(f"Nieprawidłowy lump {i}")
        result.append(data[offset:offset + size])
    return version, result


def parse_entities(raw):
    blocks = re.findall(rb"\{([^{}]*)\}", raw)
    entities = []
    for block in blocks:
        pairs = re.findall(rb'"([^"\\]*)"\s*"([^"\\]*)"', block)
        entities.append({k.decode("latin1"): v.decode("latin1") for k, v in pairs})
    return entities


def vector(value):
    try:
        parts = np.asarray([float(x) for x in value.split()], dtype=float)
        return parts if parts.shape == (3,) and np.isfinite(parts).all() else None
    except (AttributeError, ValueError):
        return None


def ue_position(value):
    p = vector(value)
    if p is None:
        return None
    return (p - ORIGIN) * [2.54, -2.54, 2.54]


def main():
    if not (ROOT / "../.ashen-l00-sandbox").resolve().is_file():
        # RB_HOST itself, rather than game/, carries the opt-in sandbox marker.
        if not (Path(os.environ["RB_HOST"]) / ".ashen-l00-sandbox").is_file():
            raise SystemExit("RB_HOST nie wskazuje oznaczonej lokalnej kopii gry")
    if not CAMPAIGN.is_file() and not SCENERY.is_file():
        raise SystemExit(f"Brak BSP {NAME}")

    chosen, alternative = select_maps(ROOT / "mm/gameinfo.txt")
    chosen_data = chosen.read_bytes()
    # A map with a single copy (l10_b) has nothing to compare with.
    alternative_data = alternative.read_bytes() if alternative.is_file() else chosen_data
    version, chosen_lumps = lumps(chosen_data)
    alternative_version, alternative_lumps = lumps(alternative_data)
    if version != alternative_version:
        raise SystemExit("Wersje BSP campaign i scenery są różne")

    different = [i for i in range(64) if chosen_lumps[i] != alternative_lumps[i]]
    if any(i != 40 for i in different):
        raise SystemExit("BSP campaign i scenery różnią się poza pakietem ZIP (lump 40)")

    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "assets").mkdir(exist_ok=True)
    mesh.b = chosen_data
    stats = mesh.world(output=str(OUT / f"assets/{TAG}Stone.glb"),
                       prefix=NAME + "_", manifest=None)
    glb_bytes = (OUT / f"assets/{TAG}Stone.glb").read_bytes()
    _, _, _, json_size, _ = struct.unpack_from("<4sIIII", glb_bytes)
    glb_json = json.loads(glb_bytes[20:20 + json_size])
    glb_triangles = sum(glb_json["accessors"][p["indices"]]["count"] // 3
                        for m in glb_json["meshes"] for p in m["primitives"])
    lights = mesh.light(output=str(OUT / "lights.json"))

    entities = parse_entities(chosen_lumps[0])
    counts = Counter(e.get("classname", "") for e in entities)
    models = list(struct.iter_unpack("<9f4i", chosen_lumps[14]))
    starts = []
    for e in entities:
        if e.get("classname") == "info_player_start":
            p = vector(e.get("origin", ""))
            if p is not None:
                starts.append({"source": p.tolist(), "ue_cm": ue_position(e["origin"]).tolist(),
                               "angles_source": e.get("angles", "")})
    transitions = []
    for e in entities:
        if e.get("classname") == "trigger_changelevel":
            p = vector(e.get("origin", ""))
            bounds = None
            model_name = e.get("model", "")
            if model_name.startswith("*") and model_name[1:].isdigit():
                model_index = int(model_name[1:])
                if 0 <= model_index < len(models):
                    model = models[model_index]
                    mins, maxs = np.asarray(model[:3]), np.asarray(model[3:6])
                    center = (mins + maxs) * 0.5
                    center_text = " ".join(str(x) for x in center)
                    bounds = {"mins_source": mins.tolist(), "maxs_source": maxs.tolist(),
                              "center_source": center.tolist(),
                              "center_ue_cm": ue_position(center_text).tolist()}
            transitions.append({"target_map": e.get("map", ""),
                                "targetname": e.get("targetname", ""),
                                "model": e.get("model", ""),
                                "brush_bounds": bounds,
                                "source": p.tolist() if p is not None else None,
                                "ue_cm": ue_position(e["origin"]).tolist() if p is not None else None})
    landmarks = []
    for e in entities:
        if e.get("classname") == "info_landmark":
            p = vector(e.get("origin", ""))
            landmarks.append({"targetname": e.get("targetname", ""),
                              "source": p.tolist() if p is not None else None,
                              "ue_cm": ue_position(e["origin"]).tolist() if p is not None else None})
    named_entities = []
    for e in entities:
        cls, name = e.get("classname", ""), e.get("targetname", "")
        if name and (cls.startswith("npc_") or cls in
                     ("func_door", "func_door_rotating", "prop_physics", "trigger_once")):
            p = vector(e.get("origin", ""))
            named_entities.append({"classname": cls, "targetname": name,
                                   "source": p.tolist() if p is not None else None})

    manifest = {
        "chapter": NAME,
        "source_bsp": str(chosen.relative_to(ROOT)),
        "source_sha256": hashlib.sha256(chosen_data).hexdigest(),
        "selection": {
            "chosen": str(chosen.relative_to(ROOT)),
            "alternative": str(alternative.relative_to(ROOT)),
            "reason": f"First {NAME} BSP in Game search order from mm/gameinfo.txt",
            "same_lumps_checked": [i for i in range(64) if i not in different],
            "different_lumps": different,
            "lump_40": "Embedded ZIP archive (PAKFILE)",
            "alternative_sha256": hashlib.sha256(alternative_data).hexdigest(),
        },
        "coordinate_conversion": {
            "origin_source": ORIGIN.tolist(),
            "source_units_to_meters": 0.0254,
            "gltf_axes_from_source": ["+X", "+Z", "-Y"],
            "source_units_to_centimeters": 2.54,
            "ue_axes_from_source": ["+X", "-Y", "+Z"],
            "lights_json_positions": "raw Source XYZ, same convention as Private/lights.json for L00",
        },
        "geometry": stats,
        "glb_triangle_count": glb_triangles,
        "lights": {"count": len(lights), "types": dict(Counter(
            e.get("classname", "") for e in entities
            if e.get("classname") in ("light", "light_spot")))},
        "entities": {
            "total": len(entities),
            "class_counts": dict(sorted(counts.items())),
            "player_start_count": len(starts),
            "player_starts": starts,
            "transitions": transitions,
            "landmarks": landmarks,
            "named_npcs_and_interactables": named_entities,
        },
        "ue_import": {
            "glb": f"assets/{TAG}Stone.glb",
            "mesh_name_prefix": NAME + "_",
            "lights": "lights.json",
            "pending": ["import GLB and PBR textures into UE", "instantiate BSP brush geometry",
                        "create point and spot lights from lights.json", "wire start and transition actors"],
        },
    }
    (OUT / "manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
    print(f"{NAME}: {stats['stats']['faces']} faces, {stats['stats']['tris']} triangles, "
          f"{stats['groups']} sectors, {len(lights)} lights, {len(starts)} starts, "
          f"{len(transitions)} transitions")


if __name__ == "__main__":
    main()
