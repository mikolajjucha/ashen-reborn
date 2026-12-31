"""Export L00 env_smokestack emitters to Private/L00Smoke/smoke.json.

Reads the entity lump of the marked local RB_HOST copy of l00.bsp (the
same file mesh.py reads) and the SmokeMaterial VMT/VTF pair of every
emitter through Tools/mesh.py, so a material that cannot be resolved
exactly is reported, never silently replaced. Event-driven emitters
(door-opening dust, the cut-rope burst, the L07 shaft rays) are exported
with enabled=false; AshenSmoke.Burst(name) starts them in UE.

Run from the repo root:  RB_HOST=<marked copy> python3 Tools/l00_smoke.py
"""
from __future__ import annotations

import json
import math
import os
import re
import struct
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
OUT = PROJECT / "Private" / "L00Smoke"

# Keys of env_smokestack in Source; BSP key case varies (endize/startsize).
WANTED = ("InitialState", "BaseSpread", "SpreadSpeed", "Speed", "StartSize",
          "EndSize", "Rate", "JetLength", "WindAngle", "WindSpeed",
          "SmokeMaterial", "rendercolor", "renderamt", "twist", "roll")


def fail(message):
    print("l00-smoke:", message, flush=True)
    raise SystemExit(1)


def read_entities(bsp_bytes):
    off, length = struct.unpack_from("<ii", bsp_bytes, 8)
    text = bsp_bytes[off:off + length].decode("latin1")
    return [dict(re.findall(r'"([^"]*)"\s*"([^"]*)"', block))
            for block in re.findall(r"\{([^{}]*)\}", text)]


def number(entity, key, default=0.0):
    for k, v in entity.items():
        if k.lower() == key.lower():
            try:
                value = float(v)
            except ValueError:
                return default
            return value if math.isfinite(value) else default
    return default


def vector(entity, key):
    try:
        value = [float(x) for x in entity.get(key, "0 0 0").split()]
    except ValueError:
        value = []
    return value if len(value) == 3 and all(map(math.isfinite, value)) else [0.0] * 3


def raw_params(entity):
    """Every wanted parameter, with the exact BSP spelling preserved."""
    out = {}
    for key in WANTED:
        for k, v in entity.items():
            if k.lower() == key.lower():
                out[key] = v
                break
    return out


def stem_of(material):
    clean = material.replace("\\", "/").strip("/")
    if clean.lower().endswith(".vmt"):
        clean = clean[:-4]
    stem = re.sub("[^A-Za-z0-9_]+", "_", clean.rsplit("/", 1)[-1]).strip("_")
    return stem or "smoke"


def main():
    host = Path(os.environ.get("RB_HOST", "")).expanduser()
    if not (host / ".ashen-l00-sandbox").is_file():
        fail("RB_HOST nie wskazuje oznaczonej lokalnej kopii (brak .ashen-l00-sandbox)")
    bsp_path = host / "game" / "ashen_r2" / "maps" / "l00.bsp"
    if not bsp_path.is_file():
        fail(f"brak {bsp_path}")
    entities = read_entities(bsp_path.read_bytes())
    emitters = [e for e in entities if e.get("classname") == "env_smokestack"]
    if not emitters:
        fail("brak env_smokestack w lumpie encji")

    os.environ.setdefault("RB_HOST", str(host))
    import sys
    sys.path.insert(0, str(PROJECT / "Tools"))
    import mesh  # VMT/VTF resolution of the base conversion

    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "textures").mkdir(exist_ok=True)
    materials, unresolved = {}, []
    rows = []
    for index, entity in enumerate(emitters):
        name = entity.get("targetname", "")
        material_path = ""
        for k, v in entity.items():
            if k.lower() == "smokematerial":
                material_path = v
                break
        stem = stem_of(material_path)
        key = stem
        suffix = 2
        # Two different material paths may share a file stem.
        while key in materials and materials[key]["smoke_material"] != material_path:
            key = f"{stem}_{suffix}"
            suffix += 1
        if key not in materials:
            pair = mesh.vmt_pair(material_path) if material_path else None
            params = mesh._vmt_params(mesh._cleanpath(material_path)) or {}
            if pair is None:
                unresolved.append(material_path)
                texture_rel = None
            else:
                png = OUT / "textures" / f"{key}.png"
                pair[0].convert("RGBA").save(png)
                texture_rel = f"textures/{key}.png"
            materials[key] = dict(
                key=key, smoke_material=material_path, texture=texture_rel,
                additive=bool(mesh._switch(params, "$additive")),
                ue_texture=f"/Game/L00Smoke/Textures/{key}.{key}",
                ue_material=f"/Game/L00Smoke/Materials/M_{key}.M_{key}")
        # Turned on only by a map TurnOn output, never constant:
        # door dust, the cut-rope burst and the shaft rays.
        event = (name.startswith("env_smokestack_door_opening_")
                 or name == "tuto_cut_rope.smokestack"
                 or name == "L07_SMOKESTACK_rayParticles")
        colour = vector(entity, "rendercolor")
        rows.append(dict(
            index=index, id=entity.get("id", ""), name=name,
            parent=entity.get("parentname", ""),
            origin=vector(entity, "origin"), angles=vector(entity, "angles"),
            initial_state=int(number(entity, "InitialState")),
            enabled=not event, event_driven=event,
            material=key, smoke_material=material_path,
            rendercolor=[int(round(c)) for c in colour],
            renderamt=number(entity, "renderamt", 255.0),
            start_alpha=number(entity, "StartAlpha"),
            base_spread=number(entity, "BaseSpread"),
            spread_speed=number(entity, "SpreadSpeed"),
            speed=number(entity, "Speed"), start_size=number(entity, "StartSize"),
            end_size=number(entity, "EndSize"), rate=number(entity, "Rate"),
            jet_length=number(entity, "JetLength"),
            wind_angle=number(entity, "WindAngle"), wind_speed=number(entity, "WindSpeed"),
            twist=number(entity, "twist"), roll=number(entity, "roll"),
            max_dist=number(entity, "MaxDistBeforeKill", 2000.0),
            params=raw_params(entity), raw=entity))
    doc = dict(version=1, count=len(rows),
               enabled_count=sum(1 for r in rows if r["enabled"]),
               disabled_count=sum(1 for r in rows if not r["enabled"]),
               materials=[materials[k] for k in sorted(materials)],
               unresolved_materials=unresolved, emitters=rows)
    part = OUT / "smoke.json.part"
    part.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n")
    os.replace(part, OUT / "smoke.json")
    print(f"L00Smoke emitery={len(rows)} wlaczone={doc['enabled_count']} "
          f"wylaczone={doc['disabled_count']} materialy={len(materials)} "
          f"nierozwiazane={len(unresolved)}")
    for row in rows:
        print("  %s %-34s %-28s %s" % ("+" if row["enabled"] else "-",
              row["name"] or "-", row["smoke_material"], row["origin"]))


if __name__ == "__main__":
    main()
