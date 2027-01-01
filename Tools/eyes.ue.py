"""Material of the characters' eyes: /Game/AshenEyes/M_AshenEye.

Same sum as the "Eyes" shader of the game: ball, iris over it by its alpha,
iris placed by two planes (AshenFace.h, Place). Highlights come from the
lights, as studiorender draws its glint from them.
"""
from pathlib import Path
import os
import unreal as u

if Path(u.Paths.convert_relative_path_to_full(u.Paths.project_dir())).resolve() != Path(os.environ["RB_PROJECT"]).resolve():
    raise RuntimeError("Unexpected project")
root = "/Game/AshenEyes"
lib = u.EditorAssetLibrary
edit = u.MaterialEditingLibrary
prop = u.MaterialProperty
path = root + "/M_AshenEye"
m = lib.load_asset(path) if lib.does_asset_exist(path) else u.AssetToolsHelpers.get_asset_tools().create_asset(
    "M_AshenEye", root, u.Material, u.MaterialFactoryNew())
edit.delete_all_material_expressions(m)
m.set_editor_property("two_sided", True)
m.set_editor_property("tangent_space_normal", False)


def node(cls, x, y, **values):
    n = edit.create_material_expression(m, getattr(u, "MaterialExpression" + cls), x, y)
    for key, value in values.items():
        n.set_editor_property(key, value)
    return n


def wire(a, out, b, pin=""):
    if not edit.connect_material_expressions(a, out, b, pin):
        raise RuntimeError("%s.%s -> %s.%s" % (a.get_name(), out, b.get_name(), pin))


def final(a, out, target):
    if not edit.connect_material_property(a, out, target):
        raise RuntimeError(str(target))


def two(cls, a, b, x, y, pins=("A", "B")):
    n = node(cls, x, y)
    for (src, out), pin in zip((a, b), pins):
        wire(src, out, n, pin)
    return n


local = node("TransformPosition", -1700, 0, transform_source_type=u.MaterialPositionTransformSource.TRANSFORMPOSSOURCE_WORLD,
             transform_type=u.MaterialPositionTransformSource.TRANSFORMPOSSOURCE_LOCAL)
wire(node("WorldPosition", -1900, 0), "", local)


def vector(name, y, value):
    return node("VectorParameter", -1700, y, parameter_name=name, default_value=u.LinearColor(*value))


def plane(name, y, value):
    p = vector(name, y, value)
    return two("Add", (two("DotProduct", (local, ""), (p, ""), -1400, y), ""), (p, "A"), -1200, y)


uv = two("AppendVector", (plane("IrisU", 200, (0, 1, 0, .5)), ""), (plane("IrisV", 450, (0, 0, -1, .5)), ""), -1000, 300)
blank = lib.load_asset("/Engine/EngineResources/WhiteSquareTexture")
ball = node("TextureSampleParameter2D", -800, -200, parameter_name="Ball", texture=blank)
iris = node("TextureSampleParameter2D", -800, 200, parameter_name="Iris", texture=blank,
            sampler_source=u.SamplerSourceMode.SSM_CLAMP_WORLD_GROUP_SETTINGS)
wire(uv, "", iris, "UVs")
color = two("LinearInterpolate", (ball, "RGB"), (iris, "RGB"), -500, 0)
wire(iris, "A", color, "Alpha")

# $nolight: the picture itself, whatever the light.
glow = node("ScalarParameter", -800, 500, parameter_name="Glow", default_value=0.)
bright = node("ScalarParameter", -800, 600, parameter_name="GlowBrightness", default_value=1.)
final(two("Multiply", (color, ""), (node_dark := node("OneMinus", -500, 500), ""), -250, 0), "", prop.MP_BASE_COLOR)
wire(glow, "", node_dark)
final(two("Multiply", (color, ""), (two("Multiply", (glow, ""), (bright, ""), -500, 600), ""), -250, 300), "", prop.MP_EMISSIVE_COLOR)

# Normal of the ball, flattened by half along the eye's up axis (2c029b00).
up = vector("Up", 950, (0, 0, 1, 0))
out = two("Subtract", (local, ""), (vector("Origin", 750, (0, 0, 0, 0)), ""), -1400, 750)
half = node("Multiply", -1000, 950, const_b=.5)
wire(two("DotProduct", (out, ""), (up, ""), -1200, 950), "", half, "A")
flat = two("Subtract", (out, ""), (two("Multiply", (half, ""), (up, ""), -800, 950), ""), -600, 800)
turn = node("Transform", -400, 800, transform_source_type=u.MaterialVectorCoordTransformSource.TRANSFORMSOURCE_LOCAL,
            transform_type=u.MaterialVectorCoordTransform.TRANSFORM_WORLD)
unit = node("Normalize", -250, 800)
wire(flat, "", turn)
wire(turn, "", unit)
final(unit, "", prop.MP_NORMAL)
final(node("Constant", -250, 500, r=.12), "", prop.MP_ROUGHNESS)
if not lib.save_loaded_asset(m, False):
    raise RuntimeError("save")
u.log("EYES READY")
