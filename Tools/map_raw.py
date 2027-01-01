"""Light, fog, sky and effect entities with the game's own values, unconverted.

Private/<TAG>Lights/raw.json (L00: Private/L00Raw, its Lights folder belongs to
main). Every key of the entity is kept as the string the game reads; positions,
angles, ranges and sizes are Source units. Brush entities also get the bounds of
their brush. Entities come from the lump the engine loads (.lmp files included).

  map_raw.py [map ...]   (without arguments: RB_MAP)
"""
from __future__ import annotations

import json
import os
import re
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "Tools"), str(ROOT / "Tools/oryginal")]

import dane_lib
import entlump

WANTED = re.compile(r"^(light|env_|point_spotlight|func_(dustmotes|smokevolume|precipitation|water_analog)|"
                    r"sky_camera|shadow_control|color_correction|water_lod_control|info_particle|"
                    r"mm_(butterflies|flies|func_fishes|func_leaves))")


def export(name):
    data, bsp = dane_lib.map_bytes(name, original=False)
    found = entlump.loaded(name)
    if found:
        text, source = found
    else:
        at, size = struct.unpack_from("<ii", data, 8)
        text, source = data[at:at + size], bsp
    models = struct.unpack_from("<ii", data, 8 + 14 * 16)[0]
    rows = []
    for index, pairs in enumerate(dane_lib.parse_entities(text.decode("latin1"))):
        keys = dane_lib.ed(pairs)
        cls = keys.get("classname", "")
        if not WANTED.match(cls):
            continue
        row = dict(index=index, classname=cls, targetname=keys.get("targetname", ""),
                   keys={k: v for k, v in keys.items() if not k.startswith("On")})
        if keys.get("model", "").startswith("*"):
            bounds = struct.unpack_from("<6f", data, models + int(keys["model"][1:]) * 52)
            row.update(brush_mins=list(bounds[:3]), brush_maxs=list(bounds[3:]))
        rows.append(row)
    tag = "L00" if name == "l00" else __import__("maps").TAGS[name]
    out = ROOT / "Private" / ("L00Raw" if tag == "L00" else tag + "Lights")
    if out.is_symlink():
        raise SystemExit(f"{out} to dowiązanie do main, nie piszę")
    out.mkdir(parents=True, exist_ok=True)
    (out / "raw.json").write_text(json.dumps(dict(version=1, map=name, bsp=bsp, entities_from=source,
                                                  units="source", entities=rows), ensure_ascii=False, indent=1))
    print(f"{name}: encje={len(rows)} z {source}")


if __name__ == "__main__":
    for argument in sys.argv[1:] or [os.environ["RB_MAP"]]:
        export(argument.lower())
