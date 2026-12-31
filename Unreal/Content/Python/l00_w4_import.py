"""Import L00Shards meshes (break parts) and L00Impacts decals (weapon marks)."""
import json
import traceback
from pathlib import Path

import unreal as u

project = Path(u.Paths.convert_relative_path_to_full(u.Paths.project_dir())).resolve()
if Path(__file__).resolve().parents[2] != project:
    raise RuntimeError("wrong project")
private = project.parent / "Private"
tools = u.AssetToolsHelpers.get_asset_tools()
lib = u.EditorAssetLibrary
edit = u.MaterialEditingLibrary


def run_import(path, folder):
    task = u.AssetImportTask()
    task.filename = str(path)
    task.destination_path = folder
    task.automated = task.replace_existing = task.save = True
    tools.import_asset_tasks([task])
    return task.get_objects()


def save(obj):
    if not lib.save_loaded_asset(obj, False):
        raise RuntimeError("cannot save " + obj.get_name())


def ready(folder, **info):
    tmp = private / folder / "ready.json.tmp"
    tmp.write_text(json.dumps(info))
    tmp.replace(private / folder / "ready.json")
    u.log("%s imported %s" % (folder, info))


def shards():
    base = private / "L00Shards"
    (base / "ready.json").unlink(missing_ok=True)
    doc = json.loads((base / "shards.json").read_text(encoding="utf-8"))
    imported = {a.get_path_name() for a in run_import(base / "Shards.glb", "/Game/L00Shards")
                if isinstance(a, u.StaticMesh)}
    missing = sorted({"/Game/L00Shards/Shards/StaticMeshes/{0}.{0}".format(n) for n in doc["models"]} - imported)
    if missing:
        raise RuntimeError("Missing imported meshes: " + repr(missing[:5]))
    fixed = 0
    for path in lib.list_assets("/Game/L00Shards", recursive=True, include_folder=False):
        asset = lib.load_asset(path) if "/Materials/" in path else None
        if isinstance(asset, (u.Material, u.MaterialInstanceConstant)):
            if not u.AshenMaterialLibrary.ensure_nanite_usage(asset):
                raise RuntimeError("nanite " + path)
            save(asset)
            fixed += 1
    ready("L00Shards", meshes=len(doc["models"]), materials=fixed)


def impacts():
    base = private / "L00Impacts"
    (base / "ready.json").unlink(missing_ok=True)
    doc = json.loads((base / "impacts.json").read_text(encoding="utf-8"))
    names = sorted({row["texture"] for rows in doc["decals"].values() for row in rows})
    for name in names:
        run_import(base / (name + ".png"), "/Game/L00Impacts/Textures")
        t = lib.load_asset("/Game/L00Impacts/Textures/" + name)
        t.set_editor_property("srgb", True)
        t.set_editor_property("address_x", u.TextureAddress.TA_CLAMP)
        t.set_editor_property("address_y", u.TextureAddress.TA_CLAMP)
        save(t)
        path = "/Game/L00Impacts/M_" + name
        m = (lib.load_asset(path) if lib.does_asset_exist(path) else None) or tools.create_asset("M_" + name, "/Game/L00Impacts", u.Material,
                                                        u.MaterialFactoryNew())
        edit.delete_all_material_expressions(m)
        m.set_editor_property("material_domain", u.MaterialDomain.MD_DEFERRED_DECAL)
        m.set_editor_property("blend_mode", u.BlendMode.BLEND_TRANSLUCENT)
        sample = edit.create_material_expression(m, u.MaterialExpressionTextureSample)
        sample.set_editor_property("texture", t)
        rough = edit.create_material_expression(m, u.MaterialExpressionConstant)
        rough.set_editor_property("r", .85)
        for node, pin, prop in ((sample, "RGB", u.MaterialProperty.MP_BASE_COLOR),
                                (sample, "A", u.MaterialProperty.MP_OPACITY),
                                (rough, "", u.MaterialProperty.MP_ROUGHNESS)):
            if not edit.connect_material_property(node, pin, prop):
                raise RuntimeError("wiring " + name)
        save(m)
    ready("L00Impacts", decals=len(names))


try:
    shards()
    impacts()
except Exception:
    u.log_error(traceback.format_exc())
    raise
