"""Import Private/L01Decals (Tools/l01_decals.py) into /Game/L01Decals.

L00 counterpart: l00_extras_import.py. Mesh decals (deferred decal materials,
lit like the surface below). One parent material, one instance per texture and
tint; Nanite stays off, it cannot draw mesh decals.
"""
import json
import os
import traceback
from pathlib import Path

import unreal as u

base = Path(os.environ["RB_BASE"]).resolve()
if Path(u.Paths.convert_relative_path_to_full(u.Paths.project_dir())).resolve() != Path(__file__).resolve().parents[2]:
    raise RuntimeError("wrong project")

tag = os.environ.get("RB_TAG", "L01")  # Tools/maps.py
folder = f"/Game/{tag}Decals"
assets = u.EditorAssetLibrary
tools = u.AssetToolsHelpers.get_asset_tools()
edit = u.MaterialEditingLibrary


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


def parent(name, default, unlit):
    m = tools.create_asset(name, folder + "/Look", u.Material, u.MaterialFactoryNew())
    m.set_editor_property("material_domain", u.MaterialDomain.MD_DEFERRED_DECAL)
    m.set_editor_property("blend_mode", u.BlendMode.BLEND_TRANSLUCENT)

    def node(kind, x, y, **settings):
        n = edit.create_material_expression(m, getattr(u, "MaterialExpression" + kind), x, y)
        for k, v in settings.items():
            n.set_editor_property(k, v)
        return n

    def output(n, pin, prop):
        if not edit.connect_material_property(n, pin, getattr(u.MaterialProperty, "MP_" + prop)):
            raise RuntimeError(prop)

    sample = node("TextureSampleParameter2D", -700, 0, parameter_name="Tex", texture=default)
    tint = node("VectorParameter", -700, 300, parameter_name="Tint",
                default_value=u.LinearColor(1, 1, 1, 1))
    colour = node("Multiply", -400, 100)
    if not (edit.connect_material_expressions(sample, "RGB", colour, "A")
            and edit.connect_material_expressions(tint, "", colour, "B")):
        raise RuntimeError("tint")
    if unlit:
        # Source draws these unlit: take the wall out and add the texture.
        output(node("Constant", -300, 350, r=0.0), "", "BASE_COLOR")
        dim = node("Multiply", -200, 100, const_b=.6)
        edit.connect_material_expressions(colour, "", dim, "A")
        output(dim, "", "EMISSIVE_COLOR")
    else:
        output(colour, "", "BASE_COLOR")
        output(node("Constant", -300, 350, r=.9), "", "ROUGHNESS")
    output(sample, "A", "OPACITY")
    save(m)
    return m


try:
    ready = base / "ready.json"
    ready.unlink(missing_ok=True)
    doc = json.loads((base / "decals.json").read_text(encoding="utf-8"))
    if assets.does_directory_exist(folder):
        assets.delete_directory(folder)
    meshes = {a.get_name(): a for a in run_import(base / "Decals.glb", folder)
              if isinstance(a, u.StaticMesh)}
    missing = sorted({p["mesh"] for p in doc["parts"]} - set(meshes))
    if missing:
        raise RuntimeError("Missing imported meshes: " + repr(missing))
    textures = {}
    for tag, info in doc["textures"].items():
        run_import(base / "textures" / (tag + ".png"), folder + "/Textures")
        texture = assets.load_asset(folder + "/Textures/" + tag)
        mode = u.TextureAddress.TA_WRAP if info["wrap"] else u.TextureAddress.TA_CLAMP
        texture.set_editor_property("address_x", mode)
        texture.set_editor_property("address_y", mode)
        save(texture)
        textures[tag] = texture
    first = textures[doc["parts"][0]["texture"]]
    parents = {False: parent(f"M_{tag}Decal", first, False), True: parent(f"M_{tag}DecalUnlit", first, True)}
    instances = {}
    for part in doc["parts"]:
        key = (part["texture"], tuple(part["tint"]))
        if key not in instances:
            mi = tools.create_asset("MI_%03d_%s" % (len(instances), part["texture"][2:]), folder + "/Look",
                                    u.MaterialInstanceConstant, u.MaterialInstanceConstantFactoryNew())
            edit.set_material_instance_parent(mi, parents[part["unlit"]])
            edit.set_material_instance_texture_parameter_value(mi, "Tex", textures[part["texture"]])
            r, g, b = part["tint"]
            edit.set_material_instance_vector_parameter_value(mi, "Tint", u.LinearColor(r, g, b, 1))
            save(mi)
            instances[key] = mi
        mesh = meshes[part["mesh"]]
        nanite = mesh.get_editor_property("nanite_settings")
        nanite.enabled = False
        mesh.set_editor_property("nanite_settings", nanite)
        mesh.set_material(0, instances[key])
        save(mesh)
    tmp = base / "ready.json.tmp"
    tmp.write_text(json.dumps(dict(meshes=len(meshes), materials=len(instances), textures=len(textures))))
    tmp.replace(ready)
    u.log(tag + "Decals imported meshes=%d materials=%d" % (len(meshes), len(instances)))
except Exception:
    u.log_error(traceback.format_exc())
    raise
