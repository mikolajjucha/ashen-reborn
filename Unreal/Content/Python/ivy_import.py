"""/Game/Ivy: atlas, M_Ivy and the sector meshes of Tools/ivy.py (AshenIvy.h); CC0 parts only.

UV1 of the meshes: shade (0 at the wall .. 1 outside), chance. UV2 and UV3.x: tint, linear.
RB_TAGS="L01 L02": maps to import. RB_IVY_ONLY=material skips the meshes.
"""
import json
import os
import traceback
from pathlib import Path

import unreal as u

root = Path(__file__).resolve().parents[3]
out = Path(os.environ["RB_OUT"])
edit, lib = u.MaterialEditingLibrary, u.EditorAssetLibrary
tools = u.AssetToolsHelpers.get_asset_tools()
folder = "/Game/Ivy"
draw = json.loads((root / "Unreal/Config/LightLib/ivy.json").read_text())["draw"]


def save(asset):
    if not lib.save_loaded_asset(asset, False):
        raise RuntimeError(asset.get_name())


def run_import(files, where, name=None):
    tasks = []
    for filename in files:
        task = u.AssetImportTask()
        for k, v in dict(filename=str(filename), destination_path=where, automated=True, replace_existing=True, save=False).items():
            task.set_editor_property(k, v)
        if name:
            task.set_editor_property("destination_name", name)
        tasks.append(task)
    tools.import_asset_tasks(tasks)
    return [a for t in tasks for a in t.get_objects()]


def atlas():
    run_import([root / "Private/Ivy/atlas.png"], folder, "T_Ivy")
    t = lib.load_asset(folder + "/T_Ivy")
    t.set_editor_property("compression_settings", u.TextureCompressionSettings.TC_BC7)
    t.set_editor_property("address_x", u.TextureAddress.TA_CLAMP)
    t.set_editor_property("address_y", u.TextureAddress.TA_CLAMP)
    # Small mips keep the share of covered texels: far ivy does not thin out.
    t.set_editor_property("do_scale_mips_for_alpha_coverage", True)
    t.set_editor_property("alpha_coverage_thresholds", u.Vector4(0, 0, 0, .5))
    save(t)
    return t


def material(texture):
    path = folder + "/M_Ivy"
    m = lib.load_asset(path) if lib.does_asset_exist(path) else tools.create_asset("M_Ivy", folder, u.Material, u.MaterialFactoryNew())
    edit.delete_all_material_expressions(m)
    for k, v in dict(blend_mode=u.BlendMode.BLEND_MASKED, two_sided=True, shading_model=u.MaterialShadingModel.MSM_TWO_SIDED_FOLIAGE,
                     tangent_space_normal=False, opacity_mask_clip_value=.45).items():
        m.set_editor_property(k, v)

    def node(kind, **values):
        n = edit.create_material_expression(m, getattr(u, "MaterialExpression" + kind), -600, 0)
        for k, v in values.items():
            n.set_editor_property(k, v)
        return n

    def prop(a, pin, target):
        if not edit.connect_material_property(a, pin, getattr(u.MaterialProperty, "MP_" + target)):
            raise RuntimeError("wire " + target)

    def custom(code, inputs):
        n = node("Custom", code=code, output_type=u.CustomMaterialOutputType.CMOT_FLOAT3)
        pins = []
        for key, _, _ in inputs:
            pin = u.CustomInput()
            pin.set_editor_property("input_name", key)
            pins.append(pin)
        n.set_editor_property("inputs", pins)
        for key, source, pin in inputs:
            if not edit.connect_material_expressions(source, pin, n, key):
                raise RuntimeError("wire " + key)
        return n

    scalar = lambda name, value: node("ScalarParameter", parameter_name=name, default_value=value)
    uv = [node("TextureCoordinate", coordinate_index=i) for i in range(4)]
    t = node("TextureSample", texture=texture)
    colour = custom("return T * 4 * float3(A.x, A.y, B.x) * lerp(Shade, 1.1, smoothstep(0, 1, H.x)) * Gain;",
                    [("T", t, "RGB"), ("A", uv[2], ""), ("B", uv[3], ""), ("H", uv[1], ""), ("Shade", scalar("Shade", .3), ""), ("Gain", scalar("Gain", 1.), "")])
    prop(colour, "", "BASE_COLOR")
    prop(custom("return C * K * H.x;", [("C", colour, ""), ("K", scalar("Through", .22), ""), ("H", uv[1], "")]), "", "SUBSURFACE_COLOR")
    prop(t, "A", "OPACITY_MASK")
    prop(node("VertexNormalWS"), "", "NORMAL")
    prop(node("Constant", r=.78), "", "ROUGHNESS")
    prop(node("Constant", r=.2), "", "SPECULAR")
    save(m)
    return m


def meshes(tag, look):
    base = root / "Private" / (tag + "Ivy")
    names = [s["name"] for s in json.loads((base / "meta.json").read_text())["sectors"]]
    target = f"{folder}/{tag}"
    if lib.does_directory_exist(target):
        lib.delete_directory(target)
    if not names:
        return
    work = u.get_editor_subsystem(u.StaticMeshEditorSubsystem)
    for name in names:
        levels = []
        for i in (0, 1):
            made = [a for a in run_import([base / f"{name}_L{i}.glb"], f"{target}/_L{i}") if isinstance(a, u.StaticMesh)]
            if len(made) != 1:
                raise RuntimeError(f"{name} L{i}: {len(made)} meshes")
            levels.append(made[0])
        mesh = levels[0]
        nanite = mesh.get_editor_property("nanite_settings")
        nanite.set_editor_property("enabled", False)
        mesh.set_editor_property("nanite_settings", nanite)
        if work.set_lod_from_static_mesh(mesh, 1, levels[1], 0, True) != 1:
            raise RuntimeError(name + ": level 1")
        for i in range(len(mesh.get_editor_property("static_materials"))):
            mesh.set_material(i, look)
        work.set_lod_screen_sizes(mesh, [1., draw["far_level"]])
        body = mesh.get_editor_property("body_setup")
        if body:
            body.set_editor_property("collision_trace_flag", u.CollisionTraceFlag.CTF_USE_SIMPLE_AS_COMPLEX)
        box = mesh.get_bounding_box()
        channels, tris = [work.get_num_uv_channels(mesh, i) for i in (0, 1)], [mesh.get_num_triangles(i) for i in (0, 1)]
        print("ivy mesh", name, [round(v) for v in (box.min.x, box.min.y, box.min.z, box.max.x, box.max.y, box.max.z)], "uv", channels, "tris", tris, flush=True)
        if min(channels) < 4:
            raise RuntimeError("uv of " + name)
        save(mesh)
        if not lib.rename_asset(mesh.get_path_name().split(".")[0], f"{target}/{name}"):
            raise RuntimeError("rename " + name)
        save(lib.load_asset(f"{target}/{name}"))
    for i in (0, 1):
        lib.delete_directory(f"{target}/_L{i}")


try:
    only = os.environ.get("RB_IVY_ONLY", "")
    look = material(lib.load_asset(folder + "/T_Ivy") if only == "material" else atlas())
    if only != "material":
        for tag in os.environ.get("RB_TAGS", "").split():
            meshes(tag, look)
    (out / "ready").touch()
    u.log("Ivy imported")
except Exception:
    u.log_error(traceback.format_exc())
    raise
