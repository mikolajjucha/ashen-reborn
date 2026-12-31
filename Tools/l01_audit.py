"""Read-only audit of L01_A against what L00 already does in UE.

Counts what the L01_A BSP (marked RB_HOST copy) and the existing
Private/L01_A exports contain, then writes Private/L01_A/audit.json.
Nothing else is written; no UE import, no render, no game launch.
Sounds (ambient_generic, env_soundscape) are intentionally skipped.

Run from the repo root:
  RB_HOST=<marked copy> python3 Tools/l01_audit.py
"""
from __future__ import annotations

import collections
import hashlib
import json
import os
import re
import struct
import sys
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
CHAPTER = PROJECT / "Private" / "L01_A"
BRUSH_CLASSES = ("func_breakable", "func_physbox", "func_brush", "func_door",
                 "func_door_rotating", "func_rotating", "func_button",
                 "func_rot_button", "func_movelinear", "func_tracktrain")
PROP_CLASSES = ("prop_dynamic", "prop_physics", "prop_ragdoll",
                "prop_dynamic_ornament", "prop_trap",
                "prop_door_free_rotating")
PARTICLE_CLASSES = ("env_smokestack", "env_fire", "env_dustpuff",
                    "env_explosion", "env_ar2explosion", "env_physexplosion",
                    "env_physimpact", "env_shooter", "env_shooter_arrow",
                    "env_sprite", "env_torch", "env_particlelight",
                    "spider_web_base", "spider_web_keyframe")
_MAPVARIANT = re.compile(r"^maps/[^/]+/(.+?)(?:_wvt_patch)?(?:_-?\d+_-?\d+_-?\d+)?$")


def original_name(name):
    m = _MAPVARIANT.match(name)
    return m.group(1) if m else name


def lumps(data):
    if len(data) < 8 + 64 * 16:
        raise ValueError("Niepoprawny naglowek BSP")
    ident, version = struct.unpack_from("<ii", data)
    if ident != 0x50534256:
        raise ValueError("Nieobsługiwany identyfikator BSP")
    out = []
    for i in range(64):
        off, size = struct.unpack_from("<ii", data, 8 + i * 16)
        if off < 0 or size < 0 or off + size > len(data):
            raise ValueError(f"Nieprawidlowy lump {i}")
        out.append(data[off:off + size])
    return version, out


def items(lump, fmt):
    return list(struct.iter_unpack("<" + fmt, lump))


def parse_entities(raw):
    text = raw.decode("latin1")
    return [dict(re.findall(r'"([^"]*)"\s*"([^"]*)"', block))
            for block in re.findall(r"\{([^{}]*)\}", text)]


def select_bsp(host):
    """First L01_A BSP in Game search order from mm/gameinfo.txt."""
    root = host / "game"
    config = re.sub(r"//[^\n]*", "", (root / "mm/gameinfo.txt").read_text(encoding="latin1"))
    paths = re.search(r'(?i)"?SearchPaths"?\s*\{([^{}]*)\}', config)
    if not paths:
        raise SystemExit("Brak SearchPaths w gameinfo.txt")
    for entry in re.findall(r'(?im)^\s*"?Game"?[ \t]+"?([^"\s]+)', paths[1]):
        candidate = root / entry.replace("\\", "/").replace("|gameinfo_path|", "mm/") / "maps/l01_a.bsp"
        if candidate.is_file():
            return candidate
    raise SystemExit("Brak L01_A BSP w kolejnosci wyszukiwania gameinfo.txt")


def exact_materials(names, bsp_bytes):
    """(resolved, unresolved, method) via Tools/mesh.py, or method=None."""
    try:
        sys.path.insert(0, str(PROJECT / "Tools"))
        import mesh
        mesh.b = bsp_bytes
        mesh._pakcache = (None, {})
        mesh._loosefiles = None
        mesh._readmatcache, mesh._problems = {}, {}
        mesh._vmtcache, mesh._paircache, mesh._vtfcache = {}, {}, {}
        resolved, unresolved = {}, {}
        for name in names:
            pair = mesh._exact(name)
            if pair is None:
                unresolved[name] = mesh.problem(name) or "brak tekstury"
            else:
                resolved[name] = mesh.matkey(original_name(name))
        return resolved, unresolved, "mesh._exact (VMT/VTF z RB_HOST i pakietu BSP)"
    except Exception as exc:  # audit musi policzyc reszte nawet bez tekstur
        return {}, {n: f"metoda niedostepna: {exc}" for n in names}, None


def main():
    host = Path(os.environ.get("RB_HOST", "")).expanduser()
    if not (host / ".ashen-l00-sandbox").is_file():
        raise SystemExit("RB_HOST nie wskazuje oznaczonej lokalnej kopii (brak .ashen-l00-sandbox)")
    bsp_path = select_bsp(host.resolve())
    data = bsp_path.read_bytes()
    _, lump = lumps(data)
    entities = parse_entities(lump[0])
    by_class = collections.Counter(e.get("classname", "") for e in entities)

    # --- swiat: materialy i sciany (lumpy 2, 6, 7, 14, 43, 44) ---
    strings = lump[43]
    tex_names = [strings[i:].split(b"\0")[0].decode("latin1").lower()
                 for i, in items(lump[44], "i")]
    tex = [(tex_names[i], w, h) for i, w, h in items(lump[2], "12xiii8x")]
    infos = items(lump[6], "8f56xii")
    faces = items(lump[7], "HBxihhh2x4xif28x")
    world_face_count = items(lump[14], "9f4i")[0][-1]
    world_faces = collections.Counter()
    brush_faces = collections.Counter()
    water = []
    for i, (_, _, _, num, tid, _, _, _) in enumerate(faces):
        *_, flags, j = infos[tid]
        if flags & (0x80 | 4 | 2) or num < 3:
            continue
        name = tex[j][0]
        (world_faces if i < world_face_count else brush_faces)[name] += 1
        if original_name(name).startswith("nature/water"):
            water.append({"face": i, "material": name,
                          "brush": i >= world_face_count})
    distinct_world = sorted(world_faces)
    resolved, unresolved, method = exact_materials(distinct_world, data)
    world_sub_faces = sum(world_faces[n] for n in unresolved)
    # L01Stone.glb uzywa tylko 5 substratow (mesh._SURFACES) - porownanie:
    glb_materials = []
    stone_glb = CHAPTER / "assets/L01Stone.glb"
    if stone_glb.is_file():
        raw = stone_glb.read_bytes()
        doc = json.loads(raw[20:20 + struct.unpack_from("<I", raw, 12)[0]])
        glb_materials = [m.get("name", "") for m in doc.get("materials", [])]

    # --- modele statyczne (lump 35 przez eksport chapter_props) ---
    props_doc = json.loads((CHAPTER / "props.json").read_text())
    details_doc = json.loads((CHAPTER / "details_index.json").read_text())

    # --- encje ruchome / niszczone ---
    movable = {}
    for cls in BRUSH_CLASSES + PROP_CLASSES:
        rows = [e for e in entities if e.get("classname") == cls]
        if not rows:
            continue
        breakable = sum(1 for e in rows
                         if float(e.get("health", 0) or 0) > 0
                         or int(float(e.get("propdata", 0) or 0)) > 0
                         or any(",break," in v.lower() for v in e.values())
                         or "OnBreak" in e)
        movable[cls] = {"count": len(rows), "breakable_candidates": breakable,
                        "models": dict(collections.Counter(
                            e.get("model", "") for e in rows))}
    prop_models = sorted({e.get("model", "").lower() for cls in PROP_CLASSES
                          for e in entities if e.get("classname") == cls
                          and e.get("model", "").lower().endswith(".mdl")})

    # --- liny ---
    ropes = {}
    for cls in ("move_rope", "keyframe_rope", "move_ropeserver"):
        rows = [e for e in entities if e.get("classname") == cls]
        ropes[cls] = {"count": len(rows),
                      "materials": dict(collections.Counter(
                          e.get("RopeMaterial", "") for e in rows)),
                      "next_keys": sorted({e.get("NextKey", "") for e in rows})}

    # --- czastki (dzwiek pominiety celowo) ---
    particles = {}
    for cls in PARTICLE_CLASSES:
        rows = [e for e in entities if e.get("classname") == cls]
        if rows:
            particles[cls] = {"count": len(rows),
                              "smoke_materials": dict(collections.Counter(
                                  e.get("SmokeMaterial", "") for e in rows
                                  if e.get("SmokeMaterial")))}
    smoke = particles.get("env_smokestack", {})
    smoke_states = collections.Counter(
        e.get("InitialState", "") for e in entities
        if e.get("classname") == "env_smokestack")

    # --- NPC: klasa, model, bron (additionalequipment) ---
    npcs = [e for e in entities if e.get("classname", "").startswith("npc_")]
    npc_rows = [{"classname": e.get("classname", ""),
                 "targetname": e.get("targetname", ""),
                 "model": e.get("model", ""),
                 "weapon": e.get("additionalequipment", ""),
                 "helmet": e.get("additionalhelmet", ""),
                 "shield": e.get("additionalshield", "")} for e in npcs]
    npc_by_model = dict(collections.Counter(r["model"] for r in npc_rows))

    # --- swiatla ---
    lights = [e for e in entities
              if e.get("classname") in ("light", "light_spot", "light_environment")]
    lights_json = json.loads((CHAPTER / "lights.json").read_text())
    scene = json.loads((CHAPTER / "scene.json").read_text())
    manifest = json.loads((CHAPTER / "manifest.json").read_text())
    index = json.loads((CHAPTER / "index.json").read_text())

    # --- odniesienie L00 (policzone z istniejacych eksportow, jesli sa) ---
    priv = PROJECT / "Private"
    l00 = {}
    for key, path in (("substitutes", priv / "L00Materials/substitutes.json"),
                      ("smoke", priv / "L00Smoke/smoke.json"),
                      ("water_faces", priv / "L00Water/faces.json"),
                      ("entities", priv / "L00Entities/entities.json")):
        if path.is_file():
            doc = json.loads(path.read_text())
            l00[key] = ({"world_faces": doc.get("world_faces"),
                         "substituted_faces": doc.get("substituted_faces")}
                        if key == "substitutes" else
                        {"count": doc.get("count")} if key == "smoke" else
                        {"faces": len(doc)} if key == "water_faces" else
                        {"slots": len(doc.get("slots", [])),
                         "models": len(doc.get("models", []))})

    audit = {
        "map": "L01_A",
        "source_bsp": str(bsp_path.relative_to(host / "game")),
        "source_sha256": hashlib.sha256(data).hexdigest(),
        "manifest_sha256_match": manifest.get("source_sha256") == hashlib.sha256(data).hexdigest(),
        "policzone": {
            "entities_total": len(entities),
            "class_counts": dict(sorted(by_class.items())),
            "world": {
                "faces_drawable": sum(world_faces.values()),
                "distinct_materials": len(distinct_world),
                "materials_exact": len(resolved),
                "materials_substitute": len(unresolved),
                "faces_on_substitute": world_sub_faces,
                "exact_method": method,
                "substitutes": [{"name": n, "faces": world_faces[n],
                                 "reason": unresolved[n]} for n in sorted(unresolved)],
                "glb_substrate_materials": glb_materials,
                "top_materials": world_faces.most_common(10),
            },
            "static_props": {
                "source_count": props_doc.get("source_count"),
                "instances_exported": len(props_doc.get("inst", [])),
                "distinct_models": len(props_doc.get("paths", {})),
                "errors": props_doc.get("errors"),
                "skipped_fx": props_doc.get("skipped_fx"),
                "details_index_models": len(details_doc.get("L01Details", [])),
            },
            "water_surfaces": {"faces": len(water),
                               "materials": dict(collections.Counter(w["material"] for w in water)),
                               "brush_faces": sum(1 for w in water if w["brush"])},
            "ropes": ropes,
            "particles": particles,
            "smokestack_initial_states": dict(smoke_states),
            "movable_and_breakable": movable,
            "entity_prop_models_distinct": prop_models,
            "npcs": {"total": len(npc_rows), "by_class": dict(collections.Counter(r["classname"] for r in npc_rows)),
                     "by_model": npc_by_model,
                     "with_weapon": sum(1 for r in npc_rows if r["weapon"] not in ("", "0")),
                     "rows": npc_rows},
            "lights": {"bsp_light": by_class.get("light", 0),
                       "bsp_light_spot": by_class.get("light_spot", 0),
                       "bsp_light_environment": by_class.get("light_environment", 0),
                       "lights_json": len(lights_json),
                       "scene_lights": len(scene.get("lights", []))},
            "scene": {"stone_sectors_index": len(index.get("L01Stone", [])),
                      "scene_rows": len(scene.get("rows", [])),
                      "scene_moving": len(scene.get("moving", []))},
            "l00_reference": l00,
        },
        "przypuszczenia": [
            "exact/substitute dla swiata zalezy od mesh._exact na zywej kopii RB_HOST; przy braku metody liczby exact=0 nie oznaczaja braku tekstur w grze",
            "breakable_candidates to heurystyka (health/propdata/OnBreak), nie dowod fizyki w UE",
            "NPC z point_template/npc_template_maker pojawia sie dopiero w grze; BSP liczy tylko encje statyczne",
            "smoke InitialState nie rozstrzyga emiterow sterowanych zdarzeniami (TurnOn) - wymaga sladu z Bridge",
        ],
        "pominiete": ["dzwieki: ambient_generic, env_soundscape (na polecenie)"],
    }
    out = CHAPTER / "audit.json"
    part = CHAPTER / "audit.json.part"
    part.write_text(json.dumps(audit, ensure_ascii=False, indent=1) + "\n")
    os.replace(part, out)
    p = audit["policzone"]
    print(f"L01_A audit: encje={p['entities_total']} swiat materialy={p['world']['distinct_materials']} "
          f"exact={p['world']['materials_exact']} zamiennik={p['world']['materials_substitute']} "
          f"(scian {p['world']['faces_on_substitute']}) woda={p['water_surfaces']['faces']} "
          f"smokestack={smoke.get('count', 0)} npc={p['npcs']['total']} "
          f"swiatla={p['lights']['lights_json']} -> {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
