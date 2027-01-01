"""/Game/Veg: atlas, meshes with three levels and M_Veg (AshenVeg.h); CC0 parts only.

Instance data of M_Veg: 0-2 tint (linear colour of the ground), 3-5 pivot (UE cm), 6 rank
(random 0..1: where in the fade range this plant ends), 7 density, 8-9 x and y of the
ground normal. UV1 of the meshes: height 0..1, phase. RB_VEG_ONLY=material skips the meshes,
wood imports only the second atlas and its meshes (Tools/veg_wood.py).
Run by Tools/veg_import.sh.
"""
import json
import os
import traceback
from pathlib import Path

import unreal as u

root = Path(__file__).resolve().parents[3]
src, out = root / "Private/Veg", Path(os.environ["RB_OUT"])
edit, lib = u.MaterialEditingLibrary, u.EditorAssetLibrary
tools = u.AssetToolsHelpers.get_asset_tools()
folder = "/Game/Veg"
P = u.MaterialProperty


def save(asset):
    if not lib.save_loaded_asset(asset, False):
        raise RuntimeError(asset.get_name())


def run_import(filename, where, name=None):
    task = u.AssetImportTask()
    for k, v in dict(filename=str(filename), destination_path=where, automated=True, replace_existing=True, save=False).items():
        task.set_editor_property(k, v)
    if name:
        task.set_editor_property("destination_name", name)
    tools.import_asset_tasks([task])
    return list(task.get_objects())


def textures():
    t = atlas_of("atlas.png", "T_Veg")
    run_import(src / "noise.png", folder, "T_VegNoise")
    n = lib.load_asset(folder + "/T_VegNoise")
    n.set_editor_property("srgb", False)
    n.set_editor_property("compression_settings", u.TextureCompressionSettings.TC_GRAYSCALE)
    save(n)
    return t, n


def atlas_of(picture, name):
    run_import(src / picture, folder, name)
    t = lib.load_asset(f"{folder}/{name}")
    t.set_editor_property("compression_settings", u.TextureCompressionSettings.TC_BC7)
    t.set_editor_property("address_x", u.TextureAddress.TA_CLAMP)
    t.set_editor_property("address_y", u.TextureAddress.TA_CLAMP)
    # Small mips keep the share of covered texels: far grass does not thin out.
    t.set_editor_property("do_scale_mips_for_alpha_coverage", True)
    t.set_editor_property("alpha_coverage_thresholds", u.Vector4(0, 0, 0, .5))
    save(t)
    return t


def material(atlas, noise):
    path = folder + "/M_Veg"
    m = lib.load_asset(path) if lib.does_asset_exist(path) else tools.create_asset("M_Veg", folder, u.Material, u.MaterialFactoryNew())
    edit.delete_all_material_expressions(m)
    for k, v in dict(blend_mode=u.BlendMode.BLEND_MASKED, two_sided=True, shading_model=u.MaterialShadingModel.MSM_TWO_SIDED_FOLIAGE,
                     tangent_space_normal=False, opacity_mask_clip_value=.5, used_with_instanced_static_meshes=True).items():
        m.set_editor_property(k, v)

    def node(kind, **values):
        n = edit.create_material_expression(m, getattr(u, "MaterialExpression" + kind), -600, 0)
        for k, v in values.items():
            n.set_editor_property(k, v)
        return n

    def link(a, pin_out, b, pin):
        if not edit.connect_material_expressions(a, pin_out, b, pin):
            raise RuntimeError("wire " + pin)

    def prop(a, pin_out, target):
        if not edit.connect_material_property(a, pin_out, getattr(P, "MP_" + target)):
            raise RuntimeError("wire " + target)

    def custom(code, width, inputs):
        kinds = u.CustomMaterialOutputType
        n = node("Custom", code=code, output_type={1: kinds.CMOT_FLOAT1, 2: kinds.CMOT_FLOAT2, 3: kinds.CMOT_FLOAT3}[width])
        pins = []
        for key, _, _ in inputs:
            pin = u.CustomInput()
            pin.set_editor_property("input_name", key)
            pins.append(pin)
        n.set_editor_property("inputs", pins)
        for key, source, pin in inputs:
            link(source, pin, n, key)
        return n

    scalar = lambda name, value: node("ScalarParameter", parameter_name=name, default_value=value)
    data = lambda i: node("PerInstanceCustomData", data_index=i, const_default_value=0.)
    data3 = lambda i: node("PerInstanceCustomData3Vector", data_index=i)
    grown = node("TextureCoordinate", coordinate_index=1)
    t = node("TextureSampleParameter2D", parameter_name="Atlas", texture=atlas)
    # The atlas holds colour relative to its mean (0.25). Dark between the stalks of a
    # dense patch, hardly at all where a tuft stands alone: its foot melts into the soil.
    colour = custom(
        "float h = saturate(G.x);\n"
        "float foot = lerp(.8, Root, smoothstep(.1, .8, Dense));\n"
        "return T * 4 * C * lerp(foot, Tip, smoothstep(0, .75, h)) + CutF * float3(.30, .22, .07) * h;", 3,
        [("T", t, "RGB"), ("C", data3(0), ""), ("G", grown, ""), ("Dense", data(7), ""), ("CutF", data(13), ""), ("Root", scalar("Root", .42), ""), ("Tip", scalar("Tip", 1.18), "")])
    prop(colour, "", "BASE_COLOR")
    prop(custom("return B * K * smoothstep(0, .5, G.x);", 3, [("B", colour, ""), ("K", scalar("Through", .3), ""), ("G", grown, "")]), "", "SUBSURFACE_COLOR")
    prop(custom("return A + (InterleavedGradientNoise(Parameters.SvPosition.xy, View.StateFrameIndexMod8) - .5) * .35;", 1, [("A", t, "A")]), "", "OPACITY_MASK")
    normal = custom(
        "float3 g = float3(N0, N1, sqrt(saturate(1 - N0 * N0 - N1 * N1)));\n"
        "return normalize(g * (1 - Solid) + V * (.4 + Solid));", 3,
        [("N0", data(8), ""), ("N1", data(9), ""), ("V", node("VertexNormalWS"), ""), ("Solid", scalar("Solid", 0), "")])
    prop(normal, "", "NORMAL")
    prop(node("Constant", r=.9), "", "ROUGHNESS")
    prop(node("Constant", r=.12), "", "SPECULAR")
    wpo = custom(
        "float d = length(Pivot - Cam);\n"
        # Every plant has its own end inside the fade range and shrinks into the soil before it.
        "float last = lerp(Start, End, Rank);\n"
        "float s = saturate((last - d) / (last * .14));\n"
        "s = s * s * (3 - 2 * s);\n"
        # Folded or beyond the wind: no noise lookup, the same result.
        "[branch] if (s <= 0 || d >= SwayEnd) return (Pivot - Pos) * (1 - s);\n"
        "float gust = Texture2DSampleLevel(Noise, NoiseSampler, Pivot.xy / 2600 - Wind.xy * T * .06, 0).r;\n"
        "float ring = sin(T * 2.3 + G.y * 6.283 + dot(Pivot.xy, float2(.011, .017))) * .25;\n"
        "float bend = Amp * G.x * G.x * (gust * 1.7 - .35 + ring * (.4 + gust)) * saturate((SwayEnd - d) / 700);\n"
        "float3 sway = float3(Wind.xy * bend, -abs(bend) * .3);\n"
        # Grass touch (AshenGrass.h): 10-11 bend, 12 flat, 13 cut.
        "float hf = saturate(length(Pos - Pivot) / 45);\n"
        "float3 bendOff = float3(Touch.x, Touch.y, -.35 * length(Touch.xy)) * hf * hf * 55;\n"
        "float3 flatOff = (Pivot - Pos) * Touch.z * hf * .9 + bendOff * Touch.z;\n"
        "float3 cutOff = float3((Pivot - Pos).x * .3, (Pivot - Pos).y * .3, (Pivot - Pos).z * .85) * CutF;\n"
        "return sway * s + (Pivot - Pos) * (1 - s) + (bendOff + flatOff + cutOff) * s;", 3,
        [("Pivot", data3(3), ""), ("Touch", data3(10), ""), ("CutF", data(13), ""), ("Rank", data(6), ""), ("G", grown, ""), ("Noise", node("TextureObject", texture=noise, sampler_type=u.MaterialSamplerType.SAMPLERTYPE_LINEAR_GRAYSCALE), ""),
         ("Pos", node("WorldPosition", world_position_shader_offset=u.WorldPositionIncludedOffsets.WPT_EXCLUDE_ALL_SHADER_OFFSETS), ""),
         ("Cam", node("CameraPositionWS"), ""), ("T", scalar("SwayTime", 0), ""), ("Wind", node("VectorParameter", parameter_name="Wind", default_value=u.LinearColor(1, 0, 0, 0)), "RGB"),
         ("Amp", scalar("SwayAmp", 6), ""), ("SwayEnd", scalar("SwayEnd", 2000), ""), ("Start", scalar("FadeStart", 2500), ""), ("End", scalar("FadeEnd", 4200), "")])
    prop(wpo, "", "WORLD_POSITION_OFFSET")
    save(m)
    return m


def haze():
    """M_Haze: the band of air over the horizon (AshenFar.h); colour and cover from the vertices."""
    path = folder + "/M_Haze"
    m = lib.load_asset(path) if lib.does_asset_exist(path) else tools.create_asset("M_Haze", folder, u.Material, u.MaterialFactoryNew())
    edit.delete_all_material_expressions(m)
    for k, v in dict(blend_mode=u.BlendMode.BLEND_TRANSLUCENT, two_sided=True, shading_model=u.MaterialShadingModel.MSM_UNLIT,
                     use_translucency_vertex_fog=False).items():
        m.set_editor_property(k, v)
    c = edit.create_material_expression(m, u.MaterialExpressionVertexColor, -300, 0)
    edit.connect_material_property(c, "", P.MP_EMISSIVE_COLOR)
    edit.connect_material_property(c, "A", P.MP_OPACITY)
    save(m)


def meshes(look, files):
    table = {k: v for name in files for k, v in json.loads((src / name).read_text())["kinds"].items()}
    work = u.get_editor_subsystem(u.StaticMeshEditorSubsystem)
    draw = json.loads((root / "Unreal/Config/LightLib/veg.json").read_text())["draw"]
    for name, row in table.items():
        staging = folder + "/_Import"
        if lib.does_directory_exist(staging):
            lib.delete_directory(staging)
        levels = []
        for i in range(3):
            made = [a for a in run_import(src / "meshes" / f"SM_{name}_L{i}.glb", staging + f"/L{i}") if isinstance(a, u.StaticMesh)]
            if len(made) != 1:
                raise RuntimeError(f"{name} L{i}: {len(made)} meshes")
            levels.append(made[0])
        mesh = levels[0]
        nanite = mesh.get_editor_property("nanite_settings")
        nanite.set_editor_property("enabled", False)
        mesh.set_editor_property("nanite_settings", nanite)
        for i in (1, 2):
            if work.set_lod_from_static_mesh(mesh, i, levels[i], 0, True) != i:
                raise RuntimeError(f"{name}: level {i}")
        for i in range(len(mesh.get_editor_property("static_materials"))):
            mesh.set_material(i, look)
        work.set_lod_screen_sizes(mesh, draw[name.split("_")[0] if name.split("_")[0] in draw else "tuft"]["screen"])
        box = mesh.get_bounding_box()
        uvs, tris = [work.get_num_uv_channels(mesh, i) for i in range(3)], [mesh.get_num_triangles(i) for i in range(3)]
        print("veg mesh", name, "z", round(box.min.z, 1), round(box.max.z, 1), "uv", uvs, "tris", tris, "want", row["triangles"],
              "slots", len(mesh.get_editor_property("static_materials")), list(work.get_lod_screen_sizes(mesh)), flush=True)
        if min(uvs) < 2 or not -8 < box.min.z < 2 or abs(box.max.z - row["height"]) > 2:
            raise RuntimeError("mesh of " + name)
        target = f"{folder}/SM_{name}"
        if lib.does_asset_exist(target):
            lib.delete_asset(target)
        save(mesh)
        if not lib.rename_asset(mesh.get_path_name().split(".")[0], target):
            raise RuntimeError("rename " + name)
        save(lib.load_asset(target))
        lib.delete_directory(staging)


try:
    only = os.environ.get("RB_VEG_ONLY", "")
    atlas, noise = (lib.load_asset(folder + "/T_Veg"), lib.load_asset(folder + "/T_VegNoise")) if only else textures()
    look = material(atlas, noise)
    haze()
    if only != "material":
        atlas_of("wood.png", "T_VegWood")
        meshes(look, ["wood.json"] if only == "wood" else ["meshes.json", "wood.json"])
    (out / "ready").touch()
    u.log("Veg imported")
except Exception:
    u.log_error(traceback.format_exc())
    raise
