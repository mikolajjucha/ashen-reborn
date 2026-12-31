"""L01_A brush and prop entities: export, then (inside the editor) UE import.

Outside UE (Tools/l01_entities.sh) writes Private/L01Entities/
{Entities.glb,entities.json} with the exporter of L00 (entities_export.py)
pointed at the L01_A BSP. Run by the editor, the same file imports that GLB
into /Game/L01Entities.

The static L01_A scene holds only world faces and static props (lump 35), so
these entities are otherwise missing from it.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import sys

PROJECT = Path(__file__).resolve().parents[1]
OUT = PROJECT / "Private/L01Entities"
CHAPTER = PROJECT / "Private/L01_A"


def import_assets(u):
    base = OUT
    if Path(u.Paths.convert_relative_path_to_full(u.Paths.project_dir())).resolve() != PROJECT / "Unreal":
        raise RuntimeError("wrong project")
    ready = base / "ready.json"
    ready.unlink(missing_ok=True)
    doc = json.loads((base / "entities.json").read_text(encoding="utf-8"))
    expected = {"/Game/L01Entities/Entities/StaticMeshes/{0}.{0}".format(name) for name in doc["models"]}
    task = u.AssetImportTask()
    task.filename = str(base / "Entities.glb")
    task.destination_path = "/Game/L01Entities"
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
    for path in library.list_assets("/Game/L01Entities", recursive=True, include_folder=False):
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
    tmp = base / "ready.json.tmp"
    tmp.write_text(json.dumps(dict(meshes=len(expected), materials=fixed)))
    tmp.replace(ready)
    u.log("L01Entities imported meshes=%d materials=%d" % (len(expected), fixed))


def export():
    import entities_export as E
    import mesh
    import model

    host = Path(os.environ["RB_HOST"]).expanduser().resolve()
    manifest = json.loads((CHAPTER / "manifest.json").read_text())
    bsp = host / "game" / manifest["source_bsp"]
    # entities_export reads the map through mesh.b; static props through model.b.
    mesh.b = model.b = bsp.read_bytes()
    mesh._pakcache = (None, {})

    E.OUT = OUT
    E.ASSET = "/Game/L01Entities/Entities/StaticMeshes/{0}.{0}"
    E.BRUSH_CLASSES = E.BRUSH_CLASSES + ("func_illusionary", "func_tracktrain",
                                         "func_movelinear", "func_tank",
                                         "momentary_rot_button")
    E.PROP_CLASSES = E.PROP_CLASSES + ("prop_dynamic_ornament",)

    def owner_module(entity, path):
        # No other UE module draws L01_A entities. Cinematic far scenery stays
        # out: Source hides it at runtime and the bridge cannot see that.
        if "npc/billboards/" in path:
            return "nikt: płaska postać tła"
        if "skybox" in path or path.endswith("_sky.mdl") \
                or entity.get("targetname", "").lower().startswith("sky"):
            return "nikt: obiekt 3D-skyboxa"
        return None
    E.owner_module = owner_module

    def scene_rows():
        scene = json.loads((CHAPTER / "scene.json").read_text())
        return [("static", r[0].rsplit(".", 1)[-1], r[1:4]) for r in scene["rows"]]
    E.scene_rows = scene_rows

    E.export()

    # Objects Source starts disabled: hidden until an Enable/TurnOn input.
    entities = E.read_entities()
    path = OUT / "entities.json"
    doc = json.loads(path.read_text(encoding="utf-8"))
    doc["toggles"] = True
    off = 0
    for row in doc["slots"]:
        ent = entities[row["entity"]]
        if row["cls"] in ("func_brush", "prop_dynamic") and ent.get("StartDisabled") == "1":
            row["hidden"] = row["toggle"] = True
            off += bool(row["mesh"])
    part = OUT / "entities.json.part"
    part.write_text(json.dumps(doc, ensure_ascii=False, indent=1))
    os.replace(part, path)
    print("L01Entities sloty=%d rysowane=%d wyłączone_na_starcie=%d" %
          (len(doc["slots"]), sum(bool(r["mesh"]) for r in doc["slots"]), off))


if __name__ == "__main__":
    try:
        import unreal
    except ImportError:
        export()
    else:
        try:
            import_assets(unreal)
        except Exception:
            import traceback
            unreal.log_error(traceback.format_exc())
            raise
