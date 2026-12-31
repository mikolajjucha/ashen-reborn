"""Import the private L00 tunnel crate GLB and enable Nanite material usage."""
import json
import os
import traceback
from pathlib import Path

import unreal as u


base = Path(os.environ["RB_BASE"]).resolve()
glb = base / "TunnelCrate.glb"
doc = json.loads((base / "tunnel.json").read_text(encoding="utf-8"))
crate_asset = "/Game/L00Tunnel/TunnelCrate/TunnelCrate/StaticMeshes/TunnelCrate.TunnelCrate"
plank_asset = "/Game/L00Planks/Planks/StaticMeshes/Planks.Planks"
rows = doc.get("rows", [])
if (doc.get("crate_asset") != crate_asset
        or [row[0] for row in rows] != [plank_asset] * 3
        or any(len(row) != 7 for row in rows)
        or doc.get("targetname") != "tuto_physics.planks"
        or not glb.is_file()):
    raise RuntimeError("Invalid L00 tunnel export")

try:
    task = u.AssetImportTask()
    task.filename = str(glb)
    task.destination_path = "/Game/L00Tunnel/TunnelCrate"
    task.automated = True
    task.replace_existing = True
    task.save = True
    u.AssetToolsHelpers.get_asset_tools().import_asset_tasks([task])
    loaded = {asset.get_path_name(): asset for asset in task.get_objects()
              if isinstance(asset, u.StaticMesh)}
    if crate_asset not in loaded:
        raise RuntimeError("Imported StaticMesh path differs from tunnel.json: " + crate_asset)

    library = u.EditorAssetLibrary
    fixed = 0
    for path in library.list_assets("/Game/L00Tunnel", recursive=True, include_folder=False):
        if "/Materials/" not in path:
            continue
        asset = library.load_asset(path)
        if isinstance(asset, (u.Material, u.MaterialInstanceConstant)):
            if not u.AshenMaterialLibrary.ensure_nanite_usage(asset):
                raise RuntimeError("Could not set Nanite usage: " + path)
            if not library.save_loaded_asset(asset, True):
                raise RuntimeError("Could not save material: " + path)
            fixed += 1
    u.log("L00Tunnel imported TunnelCrate; Nanite materials " + str(fixed))
except Exception:
    u.log_error(traceback.format_exc())
    raise
