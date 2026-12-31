"""Import Private/L00Combat/L00Combat.glb and write clips.json atomically.

Only /Game/L00Combat is created or replaced.  A clip whose meshes do not
all arrive is omitted while the others still import; when no clip imports,
clips.json is left untouched and the script raises.  The summary written
to RB_OUT/report contains only per-clip frame counts.
"""
import json
import os
import traceback
from pathlib import Path

import unreal as u


base = Path(os.environ["RB_BASE"]).resolve()
out = Path(os.environ["RB_OUT"]).resolve() if os.environ.get("RB_OUT") else None
manifest = json.loads((base / "manifest.json").read_text(encoding="utf-8"))
glb = base / "L00Combat.glb"
if not glb.is_file():
    raise RuntimeError("Missing L00 combat GLB")

try:
    task = u.AssetImportTask()
    task.filename = str(glb)
    task.destination_path = "/Game/L00Combat"
    task.automated = True
    task.replace_existing = True
    task.save = True
    u.AssetToolsHelpers.get_asset_tools().import_asset_tasks([task])
    loaded = {}
    for asset in task.get_objects():
        if isinstance(asset, u.StaticMesh):
            loaded.setdefault(asset.get_name(), asset.get_path_name())

    clips = {}
    failed = 0
    for clip, info in sorted(manifest.get("clips", {}).items()):
        frames = [loaded.get(node) for node in info["nodes"]]
        if frames and all(frames):
            clips[clip] = {"fps": info["fps"], "frames": frames}
        else:
            failed += 1
    if not clips:
        raise RuntimeError("No L00 combat clip imported completely")

    library = u.EditorAssetLibrary
    fixed = 0
    for path in library.list_assets("/Game/L00Combat", recursive=True, include_folder=False):
        if "/Materials/" not in path:
            continue
        asset = library.load_asset(path)
        if isinstance(asset, (u.Material, u.MaterialInstanceConstant)):
            if not u.AshenMaterialLibrary.ensure_nanite_usage(asset):
                raise RuntimeError("Could not set Nanite usage: " + path)
            if not library.save_loaded_asset(asset, True):
                raise RuntimeError("Could not save material: " + path)
            fixed += 1

    # These meshes are vertex-interpolated at runtime, so their geometry
    # must stay readable on the CPU after import.
    for info in clips.values():
        for path in info["frames"]:
            asset = library.load_asset(path)
            if isinstance(asset, u.StaticMesh) \
                    and not asset.get_editor_property("allow_cpu_access"):
                asset.set_editor_property("allow_cpu_access", True)
                if not library.save_loaded_asset(asset, True):
                    raise RuntimeError("Could not save mesh: " + path)

    # Atomic publish: only real imported paths, only after a good import.
    target = base / "clips.json"
    temporary = base / "clips.json.tmp"
    temporary.write_text(
        json.dumps(clips, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8")
    os.replace(temporary, target)

    if out:
        lines = [f"{clip} frames={len(info['frames'])}" for clip, info in sorted(clips.items())]
        lines.append(f"failed={failed + len(manifest.get('errors', {}))}")
        (out / "report").write_text("\n".join(lines) + "\n", encoding="utf-8")
    u.log("L00Combat imported " + str(sum(len(c["frames"]) for c in clips.values()))
          + " meshes; Nanite materials " + str(fixed))
except Exception:
    u.log_error(traceback.format_exc())
    raise
