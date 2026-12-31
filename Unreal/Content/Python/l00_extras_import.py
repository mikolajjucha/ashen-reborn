"""Import Private/L00Extras (Tools/l00_extras.py) into /Game/L00Extras.

Decals and overlays become mesh decals (deferred decal materials, so they are
lit like the wall below); tools faces become unlit black/white. Nanite stays
off for those: it cannot draw mesh decals.
"""
import json
import os
import traceback
from pathlib import Path

import unreal as u

base = Path(os.environ["RB_BASE"]).resolve()
if Path(u.Paths.convert_relative_path_to_full(u.Paths.project_dir())).resolve() != Path(__file__).resolve().parents[2]:
    raise RuntimeError("wrong project")

folder = "/Game/L00Extras"
assets = u.EditorAssetLibrary
tools = u.AssetToolsHelpers.get_asset_tools()
edit = u.MaterialEditingLibrary


def material(name, **settings):
    m = tools.create_asset(name, folder + "/Look", u.Material, u.MaterialFactoryNew())
    for k, v in settings.items():
        m.set_editor_property(k, v)
    return m


def node(m, kind, x, y, **settings):
    n = edit.create_material_expression(m, getattr(u, "MaterialExpression" + kind), x, y)
    for k, v in settings.items():
        n.set_editor_property(k, v)
    return n


def output(n, pin, prop):
    if not edit.connect_material_property(n, pin, getattr(u.MaterialProperty, "MP_" + prop)):
        raise RuntimeError(prop)


def save(asset):
    if not assets.save_loaded_asset(asset, False):
        raise RuntimeError(asset.get_name())


def run_import(filename, destination):
    task = u.AssetImportTask()
    for k, v in dict(filename=str(filename), destination_path=destination,
                     automated=True, replace_existing=True, save=True).items():
        task.set_editor_property(k, v)
    tools.import_asset_tasks([task])
    return task.get_objects()


try:
    ready = base / "ready.json"
    ready.unlink(missing_ok=True)
    doc = json.loads((base / "extras.json").read_text(encoding="utf-8"))
    meshes = {a.get_name(): a for a in run_import(base / "Extras.glb", folder)
              if isinstance(a, u.StaticMesh)}
    missing = sorted({p["mesh"] for p in doc["parts"]} - set(meshes))
    if missing:
        raise RuntimeError("Missing imported meshes: " + repr(missing))
    for part in doc["parts"]:
        mesh = meshes[part["mesh"]]
        if part["kind"] == "prop":
            for slot in mesh.static_materials:
                m = slot.material_interface
                if not u.AshenMaterialLibrary.ensure_nanite_usage(m):
                    raise RuntimeError("nanite " + m.get_name())
                save(m)
            continue
        nanite = mesh.get_editor_property("nanite_settings")
        nanite.enabled = False
        mesh.set_editor_property("nanite_settings", nanite)
        if part["kind"] == "decal":
            run_import(base / "textures" / (part["texture"] + ".png"), folder + "/Textures")
            texture = assets.load_asset(folder + "/Textures/" + part["texture"])
            texture.set_editor_property("address_x", u.TextureAddress.TA_WRAP)
            save(texture)
            m = material("M_" + part["mesh"], material_domain=u.MaterialDomain.MD_DEFERRED_DECAL,
                         blend_mode=u.BlendMode.BLEND_TRANSLUCENT)
            sample = node(m, "TextureSample", -700, 0, texture=texture)
            output(sample, "RGB", "BASE_COLOR")
            if part["alphatest"]:
                step = node(m, "Step", -350, 200, const_y=.5)
                if not edit.connect_material_expressions(sample, "A", step, "X"):
                    raise RuntimeError("step")
                output(step, "", "OPACITY")
            else:
                output(sample, "A", "OPACITY")
            output(node(m, "Constant", -300, 350, r=.9), "", "ROUGHNESS")
        else:
            m = material("M_" + part["mesh"], shading_model=u.MaterialShadingModel.MSM_UNLIT,
                         two_sided=True)
            value = 1.0 if part["colour"] == "white" else 0.0
            output(node(m, "Constant3Vector", -300, 0, constant=u.LinearColor(value, value, value, 1)),
                   "", "EMISSIVE_COLOR")
        save(m)
        mesh.set_material(0, m)
        save(mesh)
    tmp = base / "ready.json.tmp"
    tmp.write_text(json.dumps(dict(meshes=len(meshes))))
    tmp.replace(ready)
    u.log("L00Extras imported meshes=%d" % len(meshes))
except Exception:
    u.log_error(traceback.format_exc())
    raise
