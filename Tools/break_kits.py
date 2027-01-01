"""Richer breakup of ceramic, glass, bone and stone: pieces pre-cut from the
game meshes (format: Runs/rozpad-reszta/FORMAT.md, same layout as
<Tag>Break/break.json).

Export: Private/BreakKitsHard/{Break.glb,break.json} from the marked RB_HOST
copy, one family per breakable of Private/CampaignGibs/catalog.json with one of
these materials (model path, or <Tag>/*N for a brush). Run inside the editor
the same file imports the meshes to /Game/BreakKitsHard. Every part is a
closed solid (checked), nothing is cut at run time. Tools/break_kits.sh does
both.

  ceramic/glass  the surface is split into jagged regions and given thickness
  bone/stone     the same regions closed towards an inner point (rough break)
  brushes        the convex BSP brush is split into stones / radial glass
"""
import io
import json
import math
import os
import struct
import sys
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Tools"))

PRIVATE = ROOT / "Private"
OUT = PRIVATE / "BreakKitsHard"
FOLDER = "/Game/BreakKitsHard"
CM = 2.54
WANTED = {"Ceramic": "ceramic", "Glass": "glass", "Bone": "bone", "Stone": "stone",
          "Produce": "soft", "Flesh": "soft"}          # food and flour bags


def import_assets(u):
    lib = u.EditorAssetLibrary
    doc = json.loads((OUT / "break.json").read_text(encoding="utf-8"))
    (OUT / "ready.json").unlink(missing_ok=True)
    task = u.AssetImportTask()
    task.filename = str(OUT / "Break.glb")
    task.destination_path = FOLDER
    task.automated = task.replace_existing = task.save = True
    u.AssetToolsHelpers.get_asset_tools().import_asset_tasks([task])
    found = {a.get_name(): a for a in task.get_objects() if isinstance(a, u.StaticMesh)}
    missing = sorted(set(doc["meshes"]) - set(found))
    if missing:
        raise RuntimeError("Missing imported meshes: %d %r" % (len(missing), missing[:5]))
    # Translucent surfaces cannot use Nanite.
    glass = {p["mesh"] for f in doc["families"].values() if f["family"] == "glass" for p in f["parts"]}
    plain = 0
    for name in sorted(glass):
        mesh = found[name]
        settings = mesh.get_editor_property("nanite_settings")
        if settings.get_editor_property("enabled"):
            settings.set_editor_property("enabled", False)
            u.get_editor_subsystem(u.StaticMeshEditorSubsystem).set_nanite_settings(mesh, settings, True)
            if not lib.save_loaded_asset(mesh, False):
                raise RuntimeError("mesh " + name)
            plain += 1
    fixed = clear = 0
    for path in lib.list_assets(FOLDER, recursive=True, include_folder=False):
        asset = lib.load_asset(path) if "/Materials/" in path else None
        if not isinstance(asset, (u.Material, u.MaterialInstanceConstant)):
            continue
        if "Glass_" in asset.get_name():
            clear += 1
            continue
        if not u.AshenMaterialLibrary.ensure_nanite_usage(asset) or not lib.save_loaded_asset(asset, False):
            raise RuntimeError("material " + path)
        fixed += 1
    tmp = OUT / "ready.json.tmp"
    tmp.write_text(json.dumps(dict(meshes=len(found), materials=fixed, glass=clear, no_nanite=plain)))
    tmp.replace(OUT / "ready.json")
    u.log("BreakKitsHard imported meshes=%d materials=%d glass=%d" % (len(found), fixed, clear))


def editor():
    try:
        import unreal
    except ImportError:
        return False
    try:
        import_assets(unreal)
    except Exception:
        import traceback
        unreal.log_error(traceback.format_exc())
        raise
    return True


if __name__ == "__main__":
    if not editor():
        import break_kits_cut
        break_kits_cut.export()
