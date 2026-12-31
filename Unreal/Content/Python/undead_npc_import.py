"""Import the private L00 npc_undead calibration mesh and enable Nanite material usage."""
import json
import os
import traceback
from pathlib import Path

import unreal as u


base = Path(os.environ["RB_BASE"]).resolve()
doc = json.loads((base / "undead.json").read_text(encoding="utf-8"))
expected = "/Game/L00Undead/UndeadIdle/StaticMeshes/UndeadIdle.UndeadIdle"
if doc.get("asset") != expected:
    raise RuntimeError("Invalid L00 undead asset path")
glb = base / "UndeadIdle.glb"
if not glb.is_file():
    raise RuntimeError("Missing L00 undead GLB")

try:
    task = u.AssetImportTask()
    task.filename = str(glb)
    task.destination_path = "/Game/L00Undead"
    task.automated = True
    task.replace_existing = True
    task.save = True
    u.AssetToolsHelpers.get_asset_tools().import_asset_tasks([task])
    loaded = {asset.get_path_name(): asset
              for asset in task.get_objects()
              if isinstance(asset, u.StaticMesh)}
    if expected not in loaded:
        raise RuntimeError("Imported StaticMesh path differs from undead.json: " + repr(sorted(loaded)))

    library = u.EditorAssetLibrary
    fixed = 0
    for path in library.list_assets("/Game/L00Undead", recursive=True, include_folder=False):
        if "/Materials/" not in path:
            continue
        asset = library.load_asset(path)
        if isinstance(asset, (u.Material, u.MaterialInstanceConstant)):
            if not u.AshenMaterialLibrary.ensure_nanite_usage(asset):
                raise RuntimeError("Could not set Nanite usage: " + path)
            if not library.save_loaded_asset(asset, True):
                raise RuntimeError("Could not save material: " + path)
            fixed += 1
    u.log("L00Undead imported UndeadIdle calibration mesh; Nanite materials " + str(fixed))
except Exception:
    u.log_error(traceback.format_exc())
    raise
