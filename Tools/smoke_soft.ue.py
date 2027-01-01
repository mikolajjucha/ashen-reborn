"""Material of smoke volumes (func_smokevolume): /Game/SharedMats/M_smoke_soft.

The puffs are as wide as a room, so the plain smoke material ends in hard lines
where a card meets a wall, and fills the view when the camera stands in one. This
one fades at both. Instance data as in l01_smoke_import.py: 0 alpha, 1-3 colour.
Run by Tools/smoke_soft.sh; RB_OUT receives the ready marker.
"""
import os
from pathlib import Path
import unreal as u

edit, lib = u.MaterialEditingLibrary, u.EditorAssetLibrary
path = "/Game/SharedMats/M_smoke_soft"
tex = lib.load_asset("/Game/L00Smoke/Textures/smoke_white_thick")
if not isinstance(tex, u.Texture2D):
    raise RuntimeError("Missing smoke_white_thick")
mat = lib.load_asset(path) if lib.does_asset_exist(path) else \
    u.AssetToolsHelpers.get_asset_tools().create_asset("M_smoke_soft", "/Game/SharedMats", u.Material, u.MaterialFactoryNew())
edit.delete_all_material_expressions(mat)
for k, v in dict(blend_mode=u.BlendMode.BLEND_TRANSLUCENT, shading_model=u.MaterialShadingModel.MSM_UNLIT,
                 two_sided=True, used_with_instanced_static_meshes=True).items():
    mat.set_editor_property(k, v)


def node(kind, x, y, **settings):
    n = edit.create_material_expression(mat, getattr(u, "MaterialExpression" + kind), x, y)
    for k, v in settings.items():
        n.set_editor_property(k, v)
    return n


def link(a, b, pin, out=""):
    if not edit.connect_material_expressions(a, out, b, pin):
        raise RuntimeError("Cannot connect " + pin)


def output(n, prop):
    if not edit.connect_material_property(n, "", prop):
        raise RuntimeError(str(prop))


sample = node("TextureSample", -900, 0, texture=tex, sampler_type=u.MaterialSamplerType.SAMPLERTYPE_COLOR)
tint = node("PerInstanceCustomData3Vector", -900, 460, data_index=1, const_default_value=u.LinearColor(1, 1, 1, 1))
colour = node("Multiply", -350, 0)
link(sample, colour, "A", "RGB")
link(tint, colour, "B")
output(colour, u.MaterialProperty.MP_EMISSIVE_COLOR)
opacity = node("Multiply", -650, 300)
link(sample, opacity, "A", "A")
link(node("PerInstanceCustomData", -900, 300, data_index=0, const_default_value=1.), opacity, "B")
near = node("Multiply", -650, 620, const_b=1. / 300.)
link(node("PixelDepth", -900, 620), near, "A")
clamp = node("Saturate", -500, 620)
link(near, clamp, "")
faded = node("Multiply", -400, 300)
link(opacity, faded, "A")
link(clamp, faded, "B")
soft = node("DepthFade", -200, 300, fade_distance_default=200.)
link(faded, soft, "Opacity")
output(soft, u.MaterialProperty.MP_OPACITY)
if not lib.save_loaded_asset(mat, False):
    raise RuntimeError(path)
(Path(os.environ["RB_OUT"]) / "ready").touch()
