"""Import the private L00 entrance GLB into its C++ loader namespace."""
import json
import os
import traceback
from pathlib import Path

import unreal as u


base = Path(os.environ["RB_BASE"]).resolve()
glb = base / "assets/Entrance.glb"
doc = json.loads((base / "entrance.json").read_text(encoding="utf-8"))
expected = [row[0] for row in doc.get("rows", [])]
if len(expected) != 3 or not glb.is_file():
    raise RuntimeError("Invalid L00 entrance export")
if any(not path.startswith("/Game/L00Entrance/") or "." not in path for path in expected):
    raise RuntimeError("Invalid L00 entrance object path")

try:
    task = u.AssetImportTask()
    task.filename = str(glb)
    task.destination_path = "/Game/L00Entrance"
    task.automated = True
    task.replace_existing = True
    task.save = True
    u.AssetToolsHelpers.get_asset_tools().import_asset_tasks([task])
    loaded = {asset.get_path_name(): asset for asset in task.get_objects()
              if isinstance(asset, u.StaticMesh)}
    missing = [path for path in expected if path not in loaded]
    if missing:
        raise RuntimeError("Imported StaticMesh paths differ from entrance.json: " + repr(missing))

    library = u.EditorAssetLibrary
    fixed = 0
    for path in library.list_assets("/Game/L00Entrance", recursive=True, include_folder=False):
        if "/Materials/" not in path:
            continue
        asset = library.load_asset(path)
        if isinstance(asset, (u.Material, u.MaterialInstanceConstant)):
            if not u.AshenMaterialLibrary.ensure_nanite_usage(asset):
                raise RuntimeError("Could not set Nanite usage: " + path)
            if not library.save_loaded_asset(asset, True):
                raise RuntimeError("Could not save material: " + path)
            fixed += 1
    u.log("L00Entrance imported 3 meshes; Nanite materials " + str(fixed))
except Exception:
    u.log_error(traceback.format_exc())
    raise
