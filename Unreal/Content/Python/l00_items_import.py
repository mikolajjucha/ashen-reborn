"""Import the private L00 item_crate pieces and contents and enable Nanite usage."""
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
    doc = json.loads((base / "items.json").read_text(encoding="utf-8"))
    expected = {"/Game/L00Items/Items/StaticMeshes/{0}.{0}".format(name) for name in doc["models"]}
    task = u.AssetImportTask()
    task.filename = str(base / "Items.glb")
    task.destination_path = "/Game/L00Items"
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
    for path in library.list_assets("/Game/L00Items", recursive=True, include_folder=False):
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
    # The pieces wear the material of the whole crate, so nothing changes at the break.
    crate = library.load_asset("/Game/L00Extras/Extras/StaticMeshes/Crate_00")
    for name in doc["pieces"]:
        piece = library.load_asset("/Game/L00Items/Items/StaticMeshes/" + name)
        if crate and len(piece.static_materials) == len(crate.static_materials) == 1:
            piece.set_material(0, crate.get_material(0))
            library.save_loaded_asset(piece, True)
    # Written last and atomically: the game reads it as "meshes are complete".
    tmp = base / "ready.json.tmp"
    tmp.write_text(json.dumps(dict(meshes=len(expected), materials=fixed)))
    tmp.replace(ready)
    u.log("L00Items imported meshes=%d materials=%d" % (len(expected), fixed))
except Exception:
    u.log_error(traceback.format_exc())
    raise
