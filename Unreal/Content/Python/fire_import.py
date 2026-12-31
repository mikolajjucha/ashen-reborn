"""Import the Private/Fire flipbooks and build one additive unlit material per
texture for AshenFire.h. Per-instance custom data: 0 = brightness, 1..2 =
flipbook cell offset, 3..5 = tint. Run by Tools/fire_export.sh.
"""
import json
import os
import traceback
from pathlib import Path

import unreal as u

base = Path(os.environ["RB_PRIVATE"]).resolve() / "Fire"
done = base / "import.ready"
done.unlink(missing_ok=True)
doc = json.loads((base / "fire.json").read_text(encoding="utf-8"))
tools = u.AssetToolsHelpers.get_asset_tools()
edit = u.MaterialEditingLibrary
lib = u.EditorAssetLibrary
# Exposure is fixed in the game (r.EyeAdaptationQuality 0); tuned on renders.
BOOST = {"fire": 5.0, "torch_yellow": 3.5, "torch_white": 4.0,
         "glow09": 0.7, "glow_torch": 1.0}


def wire(a, output, b, pin):
    if not edit.connect_material_expressions(a, output, b, pin):
        raise RuntimeError("Could not wire " + pin)


def make_material(row):
    name, folder = "M_" + row["key"], "/Game/Fire/Materials"
    material = tools.create_asset(name, folder, u.Material, u.MaterialFactoryNew())
    if material is None:
        raise RuntimeError("Could not create material " + name)
    material.set_editor_property("blend_mode", u.BlendMode.BLEND_ADDITIVE)
    material.set_editor_property("shading_model", u.MaterialShadingModel.MSM_UNLIT)
    material.set_editor_property("two_sided", True)
    material.set_editor_property("used_with_instanced_static_meshes", True)
    texture = lib.load_asset(row["ue_texture"])
    if not isinstance(texture, u.Texture2D):
        raise RuntimeError("Missing texture " + row["ue_texture"])

    def node(kind, x, y, **props):
        made = edit.create_material_expression(material, kind, x, y)
        for key, value in props.items():
            made.set_editor_property(key, value)
        return made

    def data(index, y, default):
        return node(u.MaterialExpressionPerInstanceCustomData, -1100, y,
                    data_index=index, const_default_value=default)

    uv = node(u.MaterialExpressionTextureCoordinate, -1100, -200,
              u_tiling=row["tile"][0], v_tiling=row["tile"][1])
    offset = node(u.MaterialExpressionAppendVector, -900, -60)
    wire(data(1, -60, 0.0), "", offset, "A")
    wire(data(2, 40, 0.0), "", offset, "B")
    cell = node(u.MaterialExpressionAdd, -700, -150)
    wire(uv, "", cell, "A")
    wire(offset, "", cell, "B")
    sample = node(u.MaterialExpressionTextureSample, -520, -150, texture=texture,
                  sampler_type=u.MaterialSamplerType.SAMPLERTYPE_COLOR)
    wire(cell, "", sample, "UVs")
    tint = node(u.MaterialExpressionPerInstanceCustomData3Vector, -520, 160,
                data_index=3, const_default_value=u.LinearColor(1, 1, 1, 1))
    colour = node(u.MaterialExpressionMultiply, -250, 0)
    wire(sample, "RGB", colour, "A")
    wire(tint, "", colour, "B")
    boost = node(u.MaterialExpressionMultiply, -100, 100, const_b=BOOST[row["key"]])
    wire(colour, "", boost, "A")
    # Soft edge where a sprite meets logs, walls or the lamp.
    fade = node(u.MaterialExpressionDepthFade, -250, 330,
                fade_distance_default=12.0, opacity_default=1.0)
    wire(data(0, 300, 0.0), "", fade, "Opacity")
    props = u.MaterialProperty
    if not (edit.connect_material_property(boost, "", props.MP_EMISSIVE_COLOR)
            and edit.connect_material_property(fade, "", props.MP_OPACITY)):
        raise RuntimeError("Could not wire outputs of " + name)
    if not lib.save_loaded_asset(material, False):
        raise RuntimeError("Could not save " + name)


try:
    for row in doc["materials"]:
        png = base / row["texture"]
        task = u.AssetImportTask()
        task.filename = str(png)
        task.destination_path = "/Game/Fire/Textures"
        task.automated = True
        task.replace_existing = True
        task.save = True
        tools.import_asset_tasks([task])
        made = [a.get_path_name() for a in task.get_objects()
                if isinstance(a, u.Texture2D)]
        if row["ue_texture"] not in made:
            raise RuntimeError("Texture import differs: " + repr(made))
        texture = lib.load_asset(row["ue_texture"])
        texture.set_editor_property("address_x", u.TextureAddress.TA_CLAMP)
        texture.set_editor_property("address_y", u.TextureAddress.TA_CLAMP)
        # Loaded at the first frame and seen at any distance.
        texture.set_editor_property("never_stream", True)
        lib.save_loaded_asset(texture, False)
        make_material(row)
    done.write_text("ok\n")
    u.log("Fire imported materials " + str(len(doc["materials"])))
except Exception:
    u.log_error(traceback.format_exc())
    raise
