"""Import Private/L00Fx (Tools/l00_extras_fx.py) into /Game/L00Fx.

Ray meshes get additive materials which fade at grazing angles, near surfaces
and near the camera; beams, sprites and insects get materials for instanced
planes with custom data 0 = strength, 1..3 = tint.
"""
import json
import os
import traceback
from pathlib import Path

import unreal as u

base = Path(os.environ["RB_BASE"]).resolve()
if Path(u.Paths.convert_relative_path_to_full(u.Paths.project_dir())).resolve() != Path(__file__).resolve().parents[2]:
    raise RuntimeError("wrong project")

folder = "/Game/L00Fx"
assets = u.EditorAssetLibrary
tools = u.AssetToolsHelpers.get_asset_tools()
edit = u.MaterialEditingLibrary


def material(name, **settings):
    m = tools.create_asset(name, folder, u.Material, u.MaterialFactoryNew())
    for k, v in settings.items():
        m.set_editor_property(k, v)
    return m


def node(m, kind, x, y, **settings):
    n = edit.create_material_expression(m, getattr(u, "MaterialExpression" + kind), x, y)
    for k, v in settings.items():
        n.set_editor_property(k, v)
    return n


def link(a, pin, b, to):
    if not edit.connect_material_expressions(a, pin, b, to):
        raise RuntimeError("link %s.%s -> %s" % (a.get_name(), pin, to))


def mul(m, a, apin, b, bpin, x, y):
    n = node(m, "Multiply", x, y)
    link(a, apin, n, "A")
    link(b, bpin, n, "B")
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


def data(m, index, y):
    return node(m, "PerInstanceCustomData", -900, y, data_index=index, const_default_value=0.0)


def tint(m):
    rg = node(m, "AppendVector", -700, 300)
    link(data(m, 1, 300), "", rg, "A")
    link(data(m, 2, 400), "", rg, "B")
    rgb = node(m, "AppendVector", -550, 350)
    link(rg, "", rgb, "A")
    link(data(m, 3, 500), "", rgb, "B")
    return rgb


def soft_depth(m, distance, y):
    n = node(m, "DepthFade", -300, y)
    n.set_editor_property("fade_distance_default", distance)
    return n


try:
    ready = base / "ready.json"
    ready.unlink(missing_ok=True)
    doc = json.loads((base / "fx.json").read_text(encoding="utf-8"))
    textures = {}
    for name in sorted({p["texture"] for p in doc["parts"]} | {p["mask"] for p in doc["parts"] if p["mask"]} | {"beam", "glint", "key", "glow", "moth", "bat"}):
        run_import(base / "textures" / (name + ".png"), folder + "/Textures")
        textures[name] = assets.load_asset(folder + "/Textures/" + name)
        if not textures[name]:
            raise RuntimeError(name)

    # Instanced additive planes: beams and sprites.
    for name, key, fade in (("M_Beam", "beam", 80.0), ("M_Glint", "glint", 8.0),
                            ("M_Key", "key", 8.0), ("M_Glow", "glow", 20.0)):
        texture = textures[key]
        texture.set_editor_property("address_x", u.TextureAddress.TA_CLAMP)
        texture.set_editor_property("address_y", u.TextureAddress.TA_CLAMP)
        save(texture)
        m = material(name, shading_model=u.MaterialShadingModel.MSM_UNLIT,
                     blend_mode=u.BlendMode.BLEND_ADDITIVE, two_sided=True,
                     used_with_instanced_static_meshes=True)
        sample = node(m, "TextureSample", -900, 0, texture=texture)
        colour = mul(m, sample, "RGB", tint(m), "", -350, 100)
        strength = mul(m, colour, "", data(m, 0, 650), "", -200, 200)
        output(strength, "", "EMISSIVE_COLOR")
        depth = soft_depth(m, fade, 500)
        output(depth, "", "OPACITY")
        save(m)

    # Insects: lit, masked, so a moth is dark away from a lamp.
    for name, key in (("M_Moth", "moth"), ("M_Bat", "bat")):
        m = material(name, blend_mode=u.BlendMode.BLEND_MASKED, two_sided=True,
                     used_with_instanced_static_meshes=True)
        sample = node(m, "TextureSample", -700, 0, texture=textures[key])
        output(sample, "RGB", "BASE_COLOR")
        output(sample, "A", "OPACITY_MASK")
        output(node(m, "Constant", -300, 350, r=1.0), "", "ROUGHNESS")
        output(node(m, "Constant", -300, 450, r=0.0), "", "SPECULAR")
        glow = node(m, "Constant", -500, 200, r=0.03 if key == "moth" else 0.0)
        output(mul(m, sample, "RGB", glow, "", -300, 150), "", "EMISSIVE_COLOR")
        save(m)

    meshes = {a.get_name(): a for a in run_import(base / "Rays.glb", folder)
              if isinstance(a, u.StaticMesh)}
    missing = sorted({p["mesh"] for p in doc["parts"]} - set(meshes))
    if missing:
        raise RuntimeError("Missing imported meshes: " + repr(missing))
    for part in doc["parts"]:
        mesh = meshes[part["mesh"]]
        nanite = mesh.get_editor_property("nanite_settings")
        nanite.enabled = False
        mesh.set_editor_property("nanite_settings", nanite)
        m = material("M_" + part["mesh"], shading_model=u.MaterialShadingModel.MSM_UNLIT,
                     blend_mode=u.BlendMode.BLEND_ADDITIVE, two_sided=True)
        sample = node(m, "TextureSample", -900, 0, texture=textures[part["texture"]])
        if part["scroll"]:
            pan = node(m, "Panner", -1100, 0, speed_x=0.0, speed_y=-part["scroll"])
            link(pan, "", sample, "UVs")
        # Soft edges: nothing where the surface is seen edge-on.
        normal = node(m, "PixelNormalWS", -1100, 300)
        view = node(m, "CameraVectorWS", -1100, 400)
        dot = node(m, "DotProduct", -900, 350)
        link(normal, "", dot, "A")
        link(view, "", dot, "B")
        facing = node(m, "Abs", -750, 350)
        link(dot, "", facing, "")
        facing = mul(m, facing, "", facing, "", -600, 350)
        strength = node(m, "Constant", -600, 500, r=part["strength"])
        colour = mul(m, sample, "RGB", strength, "", -400, 100)
        if part["mask"]:
            mask = node(m, "TextureSample", -900, -250, texture=textures[part["mask"]])
            colour = mul(m, colour, "", mask, "RGB", -300, 0)
        output(mul(m, colour, "", facing, "", -200, 200), "", "EMISSIVE_COLOR")
        depth = soft_depth(m, 120.0, 500)
        output(depth, "", "OPACITY")
        save(m)
        mesh.set_material(0, m)
        save(mesh)
    tmp = base / "ready.json.tmp"
    tmp.write_text(json.dumps(dict(meshes=len(meshes))))
    tmp.replace(ready)
    u.log("L00Fx imported meshes=%d" % len(meshes))
except Exception:
    u.log_error(traceback.format_exc())
    raise
