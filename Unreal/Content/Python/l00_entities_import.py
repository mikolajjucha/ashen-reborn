"""Import the private L00 brush/prop entity meshes and enable Nanite usage."""
import json
import os
import traceback
from pathlib import Path

import unreal as u

base = Path(os.environ["RB_BASE"]).resolve()
if Path(u.Paths.convert_relative_path_to_full(u.Paths.project_dir())).resolve() != Path(__file__).resolve().parents[2]:
    raise RuntimeError("wrong project")

try:
    ready = base / "ready.json"
    ready.unlink(missing_ok=True)
    doc = json.loads((base / "entities.json").read_text(encoding="utf-8"))
    expected = {"/Game/L00Entities/Entities/StaticMeshes/{0}.{0}".format(name) for name in doc["models"]}
    task = u.AssetImportTask()
    task.filename = str(base / "Entities.glb")
    task.destination_path = "/Game/L00Entities"
    task.automated = True
    task.replace_existing = True
    task.save = True
    u.AssetToolsHelpers.get_asset_tools().import_asset_tasks([task])
    imported = {a.get_path_name() for a in task.get_objects() if isinstance(a, u.StaticMesh)}
    missing = sorted(expected - imported)
    if missing:
        raise RuntimeError("Missing imported meshes: " + repr(missing[:5]))
    library = u.EditorAssetLibrary
    fixed = 0
    for path in library.list_assets("/Game/L00Entities", recursive=True, include_folder=False):
        if "/Materials/" not in path:
            continue
        asset = library.load_asset(path)
        if isinstance(asset, (u.Material, u.MaterialInstanceConstant)):
            if not u.AshenMaterialLibrary.ensure_nanite_usage(asset):
                raise RuntimeError("Could not set Nanite usage: " + path)
            if not library.save_loaded_asset(asset, True):
                raise RuntimeError("Could not save material: " + path)
            fixed += 1
    if not fixed:
        raise RuntimeError("No materials imported")
    # Written last and atomically: the game reads it as "meshes are complete".
    tmp = base / "ready.json.tmp"
    tmp.write_text(json.dumps(dict(meshes=len(expected), materials=fixed)))
    tmp.replace(ready)
    u.log("L00Entities imported meshes=%d materials=%d" % (len(expected), fixed))
except Exception:
    u.log_error(traceback.format_exc())
    raise
