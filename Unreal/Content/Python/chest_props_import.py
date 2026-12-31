"""Import the private L00 chest meshes and enable Nanite material usage."""
import json
import os
import traceback
from pathlib import Path

import unreal as u


base = Path(os.environ["RB_BASE"]).resolve()
doc = json.loads((base / "chest.json").read_text(encoding="utf-8"))
expected = {
    "ChestLid": "/Game/L00Chest/ChestLid/StaticMeshes/ChestLid.ChestLid",
    "ChestSword": "/Game/L00Chest/ChestSword/StaticMeshes/ChestSword.ChestSword",
}
if doc.get("lid_asset") != expected["ChestLid"] or doc.get("sword_asset") != expected["ChestSword"]:
    raise RuntimeError("Invalid L00 chest asset paths")
glbs = {name: base / (name + ".glb") for name in expected}
if any(not path.is_file() for path in glbs.values()):
    raise RuntimeError("Missing L00 chest GLB")

try:
    tasks = []
    for name, glb in glbs.items():
        task = u.AssetImportTask()
        task.filename = str(glb)
        task.destination_path = "/Game/L00Chest"
        task.automated = True
        task.replace_existing = True
        task.save = True
        tasks.append(task)
    u.AssetToolsHelpers.get_asset_tools().import_asset_tasks(tasks)
    loaded = {asset.get_path_name(): asset
              for task in tasks for asset in task.get_objects()
              if isinstance(asset, u.StaticMesh)}
    missing = [path for path in expected.values() if path not in loaded]
    if missing:
        raise RuntimeError("Imported StaticMesh paths differ from chest.json: " + repr(missing))

    library = u.EditorAssetLibrary
    fixed = 0
    for path in library.list_assets("/Game/L00Chest", recursive=True, include_folder=False):
        if "/Materials/" not in path:
            continue
        asset = library.load_asset(path)
        if isinstance(asset, (u.Material, u.MaterialInstanceConstant)):
            if not u.AshenMaterialLibrary.ensure_nanite_usage(asset):
                raise RuntimeError("Could not set Nanite usage: " + path)
            if not library.save_loaded_asset(asset, True):
                raise RuntimeError("Could not save material: " + path)
            fixed += 1
    u.log("L00Chest imported lid and sword; Nanite materials " + str(fixed))
except Exception:
    u.log_error(traceback.format_exc())
    raise
