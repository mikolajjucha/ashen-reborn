"""What the shared library already has (map_all.py --wspolne).

RB_SHARED is the path of Private/SharedMeta/manifest.json (Tools/shared_lib.py).
An exporter leaves those materials and models out: a shared material becomes an
empty glTF material carrying the library name (MI_...), a shared model is only
referred to (/Game/SharedProps/SM_...). Without RB_SHARED nothing changes.
"""
import json
import os
import re

import mesh
from maps import MAP

_path = os.environ.get("RB_SHARED")
_data = json.loads(open(_path).read()) if _path else {}
_materials = {**_data.get("materials", {}), **_data.get("overrides", {}).get(MAP, {})}
_models = _data.get("models", {})


def material(path):
    """Library name of a material path (as in the BSP or a model), or None."""
    path = mesh._cleanpath(path) if _materials else None
    return _materials.get(mesh.original_name(path)) if path else None


def model(path):
    path = re.sub("/+", "/", path.replace("\\", "/").lower())
    name = _models.get(re.sub(r"^(\./|/)+", "", path))
    # Round stones and the like also exist smoothed, with the same slots.
    smooth = _data.get("assets", {}).get(name, {}).get("smooth") if name else None
    return smooth["asset"] if smooth else name


def asset(name):
    return "/Game/SharedProps/%s.%s" % (name, name)


def stub(f, name):
    """Index of the placeholder material ``name`` in the glTF file ``f``."""
    made = f.__dict__.setdefault("shared_materials", {})
    if name not in made:
        made[name] = f.material("shared", None)
        f.j["materials"][made[name]]["name"] = name
    return made[name]
