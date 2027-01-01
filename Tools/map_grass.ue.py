"""Import Private/<tag>Grass into /Game/<tag>Grass (run by Tools/map_grass.sh).

M_Grass: masked detail sprites, swaying by SwayTime, shrinking into the ground
between FadeStart and FadeEnd. Per instance: colour (0-2), world pivot (3-5).
M_Leaf: falling leaf, lit. M_Mist: faint soft puff, alpha per instance (0).
"""
import os
import traceback
from pathlib import Path

import unreal as u

root = Path(__file__).resolve().parents[1]
tag = os.environ.get("RB_TAG", "L01")
src = root / "Private" / f"{tag}Grass"
out = Path(os.environ["RB_OUT"])
if Path(u.Paths.convert_relative_path_to_full(u.Paths.project_dir())).resolve() != root / "Unreal":
    raise RuntimeError("wrong project")

folder = f"/Game/{tag}Grass"
assets = u.EditorAssetLibrary
tools = u.AssetToolsHelpers.get_asset_tools()
edit = u.MaterialEditingLibrary
P = u.MaterialProperty


def save(asset):
    if not assets.save_loaded_asset(asset, False):
        raise RuntimeError(asset.get_name())


def run_import(filename, name):
    task = u.AssetImportTask()
    for k, v in dict(filename=str(filename), destination_path=folder, destination_name=name,
                     automated=True, replace_existing=True, save=True).items():
        task.set_editor_property(k, v)
    tools.import_asset_tasks([task])


class Graph:
    def __init__(self, name, **settings):
        self.m = tools.create_asset(name, folder, u.Material, u.MaterialFactoryNew())
        for k, v in settings.items():
            self.m.set_editor_property(k, v)

    def node(self, kind, **values):
        n = edit.create_material_expression(self.m, getattr(u, "MaterialExpression" + kind), -600, 0)
        for k, v in values.items():
            n.set_editor_property(k, v)
        return n

    def link(self, a, out_pin, b, pin):
        if not edit.connect_material_expressions(a, out_pin, b, pin):
            raise RuntimeError("wire " + pin)

    def prop(self, a, out_pin, target):
        if not edit.connect_material_property(a, out_pin, getattr(P, "MP_" + target)):
            raise RuntimeError("wire " + target)

    def custom(self, code, width, inputs):
        kinds = u.CustomMaterialOutputType
        n = self.node("Custom", code=code, output_type={
            1: kinds.CMOT_FLOAT1, 2: kinds.CMOT_FLOAT2, 3: kinds.CMOT_FLOAT3}[width])
        pins = []
        for key, _, _ in inputs:
            pin = u.CustomInput()
            pin.set_editor_property("input_name", key)
            pins.append(pin)
        n.set_editor_property("inputs", pins)
        for key, node, output in inputs:
            self.link(node, output, n, key)
        return n

    def scalar(self, name, value):
        return self.node("ScalarParameter", parameter_name=name, default_value=value)

    def vector(self, name, value):
        return self.node("VectorParameter", parameter_name=name, default_value=u.LinearColor(*value))

    def data3(self, first):
        return self.node("PerInstanceCustomData3Vector", data_index=first)

    def sample(self, texture, uv=None):
        n = self.node("TextureSampleParameter2D", parameter_name="Tex", texture=texture)
        if uv is not None:
            self.link(uv, "", n, "UVs")
        return n

    def done(self):
        self.m.set_editor_property("used_with_instanced_static_meshes", True)
        # Under -nullrhi shaders compile on first use: check ue.log of a render.
        save(self.m)


def rect_uv(g):
    r = g.vector("UVRect", (0, 0, 1, 1))
    return g.custom("return R.xy + UV * (R.zw - R.xy);", 2,
                    [("R", r, "RGBA"), ("UV", g.node("TextureCoordinate"), "")]), r


def grass(atlas):
    g = Graph("M_Grass", blend_mode=u.BlendMode.BLEND_MASKED, two_sided=True,
              shading_model=u.MaterialShadingModel.MSM_TWO_SIDED_FOLIAGE,
              tangent_space_normal=False, opacity_mask_clip_value=0.34)
    uv, _ = rect_uv(g)
    t = g.sample(atlas, uv)
    colour = g.custom("return T * C * K;", 3,
                      [("T", t, "RGB"), ("C", g.data3(0), ""), ("K", g.vector("Tint", (1, 1, 1, 1)), "")])
    g.prop(colour, "", "BASE_COLOR")
    under = g.custom("return B * 0.6;", 3, [("B", colour, "")])
    g.prop(under, "", "SUBSURFACE_COLOR")
    g.prop(t, "A", "OPACITY_MASK")
    g.prop(g.node("Constant3Vector", constant=u.LinearColor(0, 0, 1, 0)), "", "NORMAL")
    g.prop(g.node("Constant", r=0.95), "", "ROUGHNESS")
    g.prop(g.node("Constant", r=0.08), "", "SPECULAR")
    wpo = g.custom(
        "float h = 1 - UV.y;\n"
        "float fade = saturate((End - length(Pivot - Cam)) / max(End - Start, 1));\n"
        "float phase = dot(Pivot.xy, float2(.011, .017));\n"
        "float s = .45 + .4 * sin(T * 1.7 + phase) + .18 * sin(T * 3.9 + phase * 3.1);\n"
        "float3 sway = float3(Wind.xy * (s * Amp * h * h), 0);\n"
        "return sway * fade + (Pivot - Pos) * (1 - fade);", 3,
        [("UV", g.node("TextureCoordinate"), ""), ("Pivot", g.data3(3), ""),
         ("Pos", g.node("WorldPosition",
                        world_position_shader_offset=u.WorldPositionIncludedOffsets.WPT_EXCLUDE_ALL_SHADER_OFFSETS), ""),
         ("Cam", g.node("CameraPositionWS"), ""), ("T", g.scalar("SwayTime", 0), ""),
         ("Wind", g.vector("Wind", (1, 0, 0, 0)), "RGBA"), ("Amp", g.scalar("SwayAmp", 7), ""),
         ("Start", g.scalar("FadeStart", 2800), ""), ("End", g.scalar("FadeEnd", 4000), "")])
    g.prop(wpo, "", "WORLD_POSITION_OFFSET")
    g.done()


def leaf(texture):
    g = Graph("M_Leaf", blend_mode=u.BlendMode.BLEND_MASKED, two_sided=True,
              shading_model=u.MaterialShadingModel.MSM_TWO_SIDED_FOLIAGE, opacity_mask_clip_value=0.4)
    uv, _ = rect_uv(g)
    t = g.sample(texture, uv)
    colour = g.custom("return T * K;", 3, [("T", t, "RGB"), ("K", g.vector("Tint", (1, 1, 1, 1)), "")])
    g.prop(colour, "", "BASE_COLOR")
    g.prop(g.custom("return B * 0.7;", 3, [("B", colour, "")]), "", "SUBSURFACE_COLOR")
    g.prop(t, "A", "OPACITY_MASK")
    g.prop(g.node("Constant", r=0.9), "", "ROUGHNESS")
    g.prop(g.node("Constant", r=0.1), "", "SPECULAR")
    g.done()


def mist(texture):
    g = Graph("M_Mist", blend_mode=u.BlendMode.BLEND_TRANSLUCENT, two_sided=True,
              shading_model=u.MaterialShadingModel.MSM_UNLIT)
    t = g.sample(texture)
    g.prop(g.vector("Colour", (0.16, 0.18, 0.21, 1)), "", "EMISSIVE_COLOR")
    fade = g.node("DepthFade", fade_distance_default=90.0)
    alpha = g.custom("return A * K * S;", 1, [
        ("A", t, "A"), ("K", g.node("PerInstanceCustomData", data_index=0), ""),
        ("S", g.scalar("Strength", 1.0), "")])
    g.link(alpha, "", fade, "Opacity")
    g.prop(fade, "", "OPACITY")
    g.done()


try:
    ready = src / "ready"
    ready.unlink(missing_ok=True)
    if assets.does_directory_exist(folder):
        assets.delete_directory(folder)
    for name in ("atlas", "leaf", "mist"):
        run_import(src / f"{name}.png", "T_" + name.title())
    textures = {n: assets.load_asset(f"{folder}/T_{n}") for n in ("Atlas", "Leaf", "Mist")}
    for t in textures.values():
        t.set_editor_property("address_x", u.TextureAddress.TA_CLAMP)
        t.set_editor_property("address_y", u.TextureAddress.TA_CLAMP)
        save(t)
    run_import(src / "quad.obj", "SM_Tuft")
    mesh = assets.load_asset(f"{folder}/SM_Tuft")
    if not isinstance(mesh, u.StaticMesh):
        raise RuntimeError("no tuft mesh")
    # Masked, swaying and tiny: Nanite cannot draw it.
    nanite = mesh.get_editor_property("nanite_settings")
    nanite.set_editor_property("enabled", False)
    u.get_editor_subsystem(u.StaticMeshEditorSubsystem).set_nanite_settings(mesh, nanite, True)
    save(mesh)
    box = mesh.get_bounding_box()
    lo, hi = box.min, box.max
    print("tuft bounds", lo, hi, flush=True)
    if not (abs(lo.z) < 1 and abs(hi.z - 100) < 1 and abs(hi.x - 50) < 1 and abs(hi.y - 50) < 1):
        raise RuntimeError(f"tuft axes: {lo} {hi}")
    grass(textures["Atlas"])
    leaf(textures["Leaf"])
    mist(textures["Mist"])
    assets.save_directory(folder, False, True)
    ready.write_text("ready\n")
except Exception:
    traceback.print_exc()
    raise
