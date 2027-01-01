"""UE step "sloty" of Tools/map_import.py.

Exporters run with --wspolne leave empty materials named MI_... where the
shared library has the real one: point those mesh slots at /Game/SharedMats,
and turn Nanite off where the shared material is not opaque or masked. Lists
every slot still holding a default or missing material.
"""
import json
import os
import traceback
from pathlib import Path

import unreal as u

tag = os.environ["RB_TAG"]
out = Path(os.environ["RB_OUT"])
if Path(u.Paths.convert_relative_path_to_full(u.Paths.project_dir())).resolve() != Path(__file__).resolve().parents[1] / "Unreal":
    raise RuntimeError("wrong project")
lib = u.EditorAssetLibrary
BLEND = (u.BlendMode.BLEND_OPAQUE, u.BlendMode.BLEND_MASKED)

try:
    meshes = slots = moved = flat = 0
    missing, shared = set(), {}
    for part in ("Materials", "Entities", "Items", "Break"):
        folder = f"/Game/{tag}{part}"
        if not lib.does_directory_exist(folder):
            continue
        for path in lib.list_assets(folder, recursive=True, include_folder=False):
            if "/StaticMeshes/" not in path:
                continue
            mesh = lib.load_asset(path)
            if not isinstance(mesh, u.StaticMesh):
                continue
            meshes += 1
            changed = solid = False
            for index, slot in enumerate(mesh.get_editor_property("static_materials")):
                slots += 1
                current = slot.get_editor_property("material_interface")
                name = current.get_name() if current else ""
                if name.startswith("MI_"):
                    if name not in shared:
                        wanted = f"/Game/SharedMats/{name}"
                        shared[name] = lib.load_asset(wanted) if lib.does_asset_exist(wanted) else None
                    real = shared[name]
                    if real is None:
                        missing.add(f"{mesh.get_name()}: brak /Game/SharedMats/{name}")
                        continue
                    if current.get_path_name() != real.get_path_name():
                        mesh.set_material(index, real)
                        moved += 1
                        changed = True
                    solid |= real.get_blend_mode() not in BLEND
                elif name in ("", "DefaultMaterial", "WorldGridMaterial"):
                    missing.add(f"{mesh.get_path_name()}: slot {index} bez materiału")
            if solid:
                nanite = mesh.get_editor_property("nanite_settings")
                if nanite.enabled:
                    nanite.enabled = False
                    mesh.set_editor_property("nanite_settings", nanite)
                    flat += 1
                    changed = True
            if changed and not lib.save_loaded_asset(mesh, False):
                raise RuntimeError("Could not save " + path)
    summary = dict(meshes=meshes, slots=slots, shared=moved, nanite_off=flat, missing=sorted(missing))
    (out / "slots.json").write_text(json.dumps(summary, indent=1))
    u.log(f"{tag}Slots {dict(summary, missing=len(missing))}")
    (out / "ready").touch()
except Exception:
    u.log_error(traceback.format_exc())
    raise
