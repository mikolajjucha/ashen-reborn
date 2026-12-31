"""Import the private L00 Plank01 GLB and enable Nanite material usage."""
import json
import os
import traceback
from pathlib import Path

import unreal as u


base = Path(os.environ["RB_BASE"]).resolve()
glb = base / "assets/Planks.glb"
doc = json.loads((base / "planks.json").read_text(encoding="utf-8"))
expected = ["/Game/L00Planks/Planks/StaticMeshes/Planks.Planks"]
rows = doc.get("rows", [])
if [row[0] for row in rows] != expected * 4 or any(len(row) != 7 for row in rows):
    raise RuntimeError("Invalid L00 planks transforms")
if doc.get("targetnames") != ["tuto_physics.break.planks01." + letter for letter in "abcd"] or not glb.is_file():
    raise RuntimeError("Invalid L00 planks export")

try:
    task = u.AssetImportTask()
    task.filename = str(glb)
    task.destination_path = "/Game/L00Planks"
    task.automated = True
    task.replace_existing = True
    task.save = True
    u.AssetToolsHelpers.get_asset_tools().import_asset_tasks([task])
    loaded = {asset.get_path_name(): asset for asset in task.get_objects()
              if isinstance(asset, u.StaticMesh)}
    missing = [path for path in expected if path not in loaded]
    if missing:
        raise RuntimeError("Imported StaticMesh paths differ from planks.json: " + repr(missing))

    library = u.EditorAssetLibrary
    fixed = 0
    for path in library.list_assets("/Game/L00Planks", recursive=True, include_folder=False):
        if "/Materials/" not in path:
            continue
        asset = library.load_asset(path)
        if isinstance(asset, (u.Material, u.MaterialInstanceConstant)):
            if not u.AshenMaterialLibrary.ensure_nanite_usage(asset):
                raise RuntimeError("Could not set Nanite usage: " + path)
            if not library.save_loaded_asset(asset, True):
                raise RuntimeError("Could not save material: " + path)
            fixed += 1
    u.log("L00Planks imported Planks (GLB node Plank01); Nanite materials " + str(fixed))
except Exception:
    u.log_error(traceback.format_exc())
    raise
