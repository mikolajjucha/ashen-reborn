"""Import L01Smoke textures and build one unlit billboard material per
SmokeMaterial. Alpha comes from PerInstanceCustomData 0, tint (rendercolor)
from PerInstanceCustomData 1..3, so AshenSmoke needs no material instances
per emitter. Run by Tools/l00_smoke.sh; RB_PRIVATE points at Private/.
"""
import json
import os
import traceback
from pathlib import Path

import unreal as u

private = Path(os.environ["RB_PRIVATE"]).resolve()
tag = os.environ.get("RB_TAG", "L01")  # Tools/maps.py
base = private / f"{tag}Smoke"
done = base / "import.ready"
done.unlink(missing_ok=True)
doc = json.loads((base / "smoke.json").read_text(encoding="utf-8"))
tools = u.AssetToolsHelpers.get_asset_tools()
edit = u.MaterialEditingLibrary
lib = u.EditorAssetLibrary


def make_material(row):
    name = "M_" + row["key"]
    folder = f"/Game/{tag}Smoke/Materials"
    path = folder + "/" + name
    material = lib.load_asset(path) if lib.does_asset_exist(path) else \
        tools.create_asset(name, folder, u.Material, u.MaterialFactoryNew())
    if material is None:
        raise RuntimeError("Could not create material " + path)
    edit.delete_all_material_expressions(material)
    material.set_editor_property(
        "blend_mode", u.BlendMode.BLEND_ADDITIVE if row["additive"]
        else u.BlendMode.BLEND_TRANSLUCENT)
    material.set_editor_property("shading_model", u.MaterialShadingModel.MSM_UNLIT)
    material.set_editor_property("two_sided", True)
    # Without this the game swaps in the default material on ISM.
    material.set_editor_property("used_with_instanced_static_meshes", True)
    texture = lib.load_asset(row["ue_texture"])
    if not isinstance(texture, u.Texture2D):
        raise RuntimeError("Missing texture " + row["ue_texture"])
    sample = edit.create_material_expression(
        material, u.MaterialExpressionTextureSample, -700, 0)
    sample.set_editor_property("texture", texture)
    sample.set_editor_property("sampler_type", u.MaterialSamplerType.SAMPLERTYPE_COLOR)
    alpha = edit.create_material_expression(
        material, u.MaterialExpressionPerInstanceCustomData, -700, 300)
    alpha.set_editor_property("data_index", 0)
    alpha.set_editor_property("const_default_value", 1.0)
    tint = edit.create_material_expression(
        material, u.MaterialExpressionPerInstanceCustomData3Vector, -700, 460)
    tint.set_editor_property("data_index", 1)
    tint.set_editor_property("const_default_value", u.LinearColor(1, 1, 1, 1))
    colour = edit.create_material_expression(
        material, u.MaterialExpressionMultiply, -350, 0)
    opacity = edit.create_material_expression(
        material, u.MaterialExpressionMultiply, -350, 300)
    props = u.MaterialProperty
    if not (edit.connect_material_expressions(sample, "RGB", colour, "A")
            and edit.connect_material_expressions(tint, "", colour, "B")
            and edit.connect_material_property(colour, "", props.MP_EMISSIVE_COLOR)):
        raise RuntimeError("Could not wire colour " + path)
    # TextureSample has no plain "A" output name in every UE build; alpha
    # is its fifth output. Opacity falls back to the alpha scalar alone.
    if not edit.connect_material_expressions(sample, "A", opacity, "A"):
        raise RuntimeError("Could not wire opacity " + path)
    if not (edit.connect_material_expressions(alpha, "", opacity, "B")
            and edit.connect_material_property(opacity, "", props.MP_OPACITY)):
        raise RuntimeError("Could not wire opacity " + path)
    if not lib.save_loaded_asset(material, True):
        raise RuntimeError("Could not save " + path)
    return path


try:
    rows = doc.get("materials", [])
    if not rows or doc.get("unresolved_materials"):
        raise RuntimeError("smoke.json has no/imports unresolved materials")
    # Asset names ignore case: smokestack2 and SmokeStack2 are one asset.
    rows = list({row["ue_material"].lower(): row for row in reversed(rows)}.values())[::-1]
    for row in rows:
        png = base / row["texture"]
        if not png.is_file():
            raise RuntimeError("Missing " + str(png))
        task = u.AssetImportTask()
        task.filename = str(png)
        task.destination_path = f"/Game/{tag}Smoke/Textures"
        task.automated = True
        task.replace_existing = True
        task.save = True
        tools.import_asset_tasks([task])
        made = [a.get_path_name() for a in task.get_objects()
                if isinstance(a, u.Texture2D)]
        if row["ue_texture"] not in made:
            raise RuntimeError("Texture import differs: " + repr(made))
    paths = [make_material(row) for row in rows]
    done.write_text("ok\n")
    u.log(tag + "Smoke imported materials " + str(len(paths)))
except Exception:
    u.log_error(traceback.format_exc())
    raise
