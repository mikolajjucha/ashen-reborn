"""/Game/SharedMats/M_height_fog: fogcolor_height of env_fog_controller (AshenSky.h, Deep).

Run by Tools/height_fog.sh; RB_OUT receives the ready marker.
"""
import os
from pathlib import Path
import unreal as u

tools = u.AssetToolsHelpers.get_asset_tools()
edit, lib = u.MaterialEditingLibrary, u.EditorAssetLibrary
path = "/Game/SharedMats/M_height_fog"
m = lib.load_asset(path) if lib.does_asset_exist(path) else \
    tools.create_asset("M_height_fog", "/Game/SharedMats", u.Material, u.MaterialFactoryNew())
edit.delete_all_material_expressions(m)
m.set_editor_property("material_domain", u.MaterialDomain.MD_POST_PROCESS)
m.set_editor_property("blendable_location", u.BlendableLocation.BL_SCENE_COLOR_BEFORE_DOF)


def node(kind, **props):
    n = edit.create_material_expression(m, getattr(u, "MaterialExpression" + kind))
    for k, v in props.items():
        n.set_editor_property(k, v)
    return n


def scalar(name, value):
    return node("ScalarParameter", parameter_name=name, default_value=value)


custom = node("Custom", output_type=u.CustomMaterialOutputType.CMOT_FLOAT3)
# Nothing near the eye turns grey: the fog grows over the first 1000 units.
# The sky (beyond Cutoff) has its own colour.
custom.set_editor_property("code", """
float deep = saturate((Top - World.z) / max(Top - Bottom, 1.0));
float away = saturate(length(World - Eye) / 2540.0);
float f = Depth.r < Cutoff ? saturate(deep * away * Level) : 0.0;
return lerp(Colour.rgb, Tint.rgb, f);
""")
sources = [("Colour", node("SceneTexture", scene_texture_id=u.SceneTextureId.PPI_POST_PROCESS_INPUT0), "Color"),
           ("Depth", node("SceneTexture", scene_texture_id=u.SceneTextureId.PPI_SCENE_DEPTH), "Color"),
           ("World", node("WorldPosition"), ""), ("Eye", node("CameraPositionWS"), ""),
           ("Top", scalar("Top", 0.), ""), ("Bottom", scalar("Bottom", -5000.), ""),
           ("Level", scalar("Level", 1.), ""), ("Cutoff", scalar("Cutoff", 40000.), ""),
           ("Tint", node("VectorParameter", parameter_name="Tint", default_value=u.LinearColor(0, 0, 0, 1)), "")]
pins = []
for name, _, _ in sources:
    pin = u.CustomInput()
    pin.set_editor_property("input_name", name)
    pins.append(pin)
custom.set_editor_property("inputs", pins)
for name, source, out in sources:
    if not edit.connect_material_expressions(source, out, custom, name):
        raise RuntimeError("wiring " + name)
if not edit.connect_material_property(custom, "", u.MaterialProperty.MP_EMISSIVE_COLOR):
    raise RuntimeError("output")
if not lib.save_loaded_asset(m, False):
    raise RuntimeError("cannot save")
(Path(os.environ["RB_OUT"]) / "ready").touch()
