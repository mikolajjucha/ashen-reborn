"""Export the env_smokestack emitters of RB_MAP (L01_A by default) to
Private/<Tag>Smoke/smoke.json (Tools/maps.py).

Same format as Tools/l00_smoke.py (which stays untouched), read from the
L01_A BSP chosen by gameinfo.txt. L00 marks event-driven emitters by
hardcoded targetnames; L01_A has none of those names, so here
enabled = (InitialState == 1) and every other emitter is event_driven
(it waits for a map TurnOn/Bridge signal). env_fire is exported as data
plus a proposal in fire.json only — no UE side in this step.

Run from the repo root:  RB_HOST=<marked copy> python3 Tools/l01_smoke.py
"""
from __future__ import annotations

import json
import math
import os
import re
import struct
import sys
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT / "Tools"))
import entlump
from maps import NAME, TAG

OUT = PROJECT / "Private" / f"{TAG}Smoke"

WANTED = ("InitialState", "BaseSpread", "SpreadSpeed", "Speed", "StartSize",
          "EndSize", "Rate", "JetLength", "WindAngle", "WindSpeed",
          "SmokeMaterial", "rendercolor", "renderamt", "twist", "roll")


def read_entities(bsp_bytes):
    text = entlump.text(bsp_bytes).decode("latin1")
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
        raise SystemExit("RB_HOST nie wskazuje oznaczonej lokalnej kopii (brak .ashen-l00-sandbox)")
    os.environ.setdefault("RB_HOST", str(host.resolve()))
    import chapter
    import mesh
    chosen, _alt = chapter.select_maps(chapter.ROOT / "mm/gameinfo.txt")
    raw = chosen.read_bytes()
    mesh.b = raw
    mesh._pakcache = (None, {})
    mesh._loosefiles = None
    mesh._readmatcache, mesh._problems = {}, {}
    mesh._vmtcache, mesh._paircache, mesh._vtfcache = {}, {}, {}
    entities = read_entities(raw)
    emitters = [e for e in entities if e.get("classname") == "env_smokestack"]
    if not emitters:
        raise SystemExit(f"brak env_smokestack w {NAME}")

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
        key, suffix = stem, 2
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
                ue_texture=f"/Game/{TAG}Smoke/Textures/{key}.{key}",
                ue_material=f"/Game/{TAG}Smoke/Materials/M_{key}.M_{key}")
        enabled = int(number(entity, "InitialState")) == 1
        colour = vector(entity, "rendercolor")
        rows.append(dict(
            index=index, id=entity.get("id", ""), name=name,
            parent=entity.get("parentname", ""),
            origin=vector(entity, "origin"), angles=vector(entity, "angles"),
            initial_state=int(number(entity, "InitialState")),
            enabled=enabled, event_driven=not enabled,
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

    fires = [dict(index=i, name=e.get("targetname", ""),
                  origin=vector(e, "origin"), angles=vector(e, "angles"), raw=e)
             for i, e in enumerate(entities) if e.get("classname") == "env_fire"]
    (OUT / "fire.json").write_text(json.dumps(dict(
        count=len(fires), emitters=fires,
        proposal=("env_fire nie ma odpowiednika w AshenSmoke (billboardy dymu). "
                  "Propozycja: osobny maly modul instancjonowanych plaszczyzn "
                  "z materialem addytywnym ognia (tekstura z VMT env_fire), "
                  "skala z firesize/startsize, bez Tick fizyki czastek; "
                  "wlaczanie stale, migotanie w materiale (czas + szum). "
                  "Wymaga wlasnego importu tekstur i jednej kamery kontrolnej.")),
        ensure_ascii=False, indent=1) + "\n")
    print(f"{TAG}Smoke emitery={len(rows)} wlaczone={doc['enabled_count']} "
          f"zdarzeniowe={doc['disabled_count']} materialy={len(materials)} "
          f"nierozwiazane={len(unresolved)} env_fire={len(fires)}")


if __name__ == "__main__":
    main()
