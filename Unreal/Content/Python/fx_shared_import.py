"""Private/FxShared (Tools/fx_assets.py) -> /Game/FxShared, once for all maps.

Light shaft models outside the shared library. AshenLightFx.h loads them as
/Game/FxShared/StaticMeshes/<file name> and skips any with a solid material.
shafts.json (written by Tools/map_import.py) names the material of every slot:
a texture pair from FxShared, or an asset already in /Game/SharedMats.
"""
import json
import os
from pathlib import Path

import unreal as u

base = Path(os.environ["RB_PRIVATE"]) / "FxShared"
folder = "/Game/FxShared"
assets = u.EditorAssetLibrary
tools = u.AssetToolsHelpers.get_asset_tools()
edit = u.MaterialEditingLibrary
STRENGTH = 0.1  # the ray parts of L00Fx


def run_import(filename, destination):
    task = u.AssetImportTask()
    for k, v in dict(filename=str(filename), destination_path=destination,
                     automated=True, replace_existing=True, save=True).items():
        task.set_editor_property(k, v)
    tools.import_asset_tasks([task])
    return task.get_objects()


def save(asset):
    if not assets.save_loaded_asset(asset, False):
        raise RuntimeError(asset.get_name())


def texture(rel):
    path = folder + "/Textures/" + Path(rel).stem
    if not assets.does_asset_exist(path):
        run_import(Path(os.environ["RB_PRIVATE"]) / rel, folder + "/Textures")
    loaded = assets.load_asset(path)
    if not loaded:
        raise RuntimeError("no texture " + rel)
    return loaded


made = {}


def material(row):
    if row.get("asset"):
        shared = assets.load_asset(row["asset"])
        if not shared:
            raise RuntimeError("missing " + row["asset"])
        return shared
    additive = row["blend"] == "additive"
    alpha = row.get("alpha_texture")
    name = "M_" + Path(row["texture"]).stem + ("_" + Path(alpha).stem if alpha else "")
    if name in made:
        return made[name]
    m = tools.create_asset(name, folder + "/Materials", u.Material, u.MaterialFactoryNew())
    m.set_editor_property("shading_model", u.MaterialShadingModel.MSM_UNLIT)
    m.set_editor_property("blend_mode", u.BlendMode.BLEND_ADDITIVE if additive else u.BlendMode.BLEND_TRANSLUCENT)
    m.set_editor_property("two_sided", True)

    def node(kind, x, y, **settings):
        n = edit.create_material_expression(m, getattr(u, "MaterialExpression" + kind), x, y)
        for k, v in settings.items():
            n.set_editor_property(k, v)
        return n

    def link(a, pin, b, to):
        if not edit.connect_material_expressions(a, pin, b, to):
            raise RuntimeError(name + " " + to)

    def mul(a, apin, b, bpin, x, y):
        n = node("Multiply", x, y)
        link(a, apin, n, "A")
        link(b, bpin, n, "B")
        return n

    def output(n, pin, prop):
        if not edit.connect_material_property(n, pin, getattr(u.MaterialProperty, "MP_" + prop)):
            raise RuntimeError(name + " " + prop)

    sample = node("TextureSample", -900, 0, texture=texture(row["texture"]))
    mask, mask_pin = sample, "A"
    if alpha:
        mask, mask_pin = node("TextureSample", -900, -250, texture=texture(alpha)), "R"
    # Soft edges: nothing where the surface is seen edge-on.
    dot = node("DotProduct", -900, 350)
    link(node("PixelNormalWS", -1100, 300), "", dot, "A")
    link(node("CameraVectorWS", -1100, 400), "", dot, "B")
    facing = node("Abs", -750, 350)
    link(dot, "", facing, "")
    facing = mul(facing, "", facing, "", -600, 350)
    cover = mul(mul(mask, mask_pin, node("Constant", -600, 500, r=STRENGTH), "", -400, 450), "",
                facing, "", -300, 400)
    depth = node("DepthFade", -100, 500, fade_distance_default=120.0)
    if additive:
        output(mul(sample, "RGB", cover, "", -200, 100), "", "EMISSIVE_COLOR")
    else:
        output(sample, "RGB", "EMISSIVE_COLOR")
        link(cover, "", depth, "Opacity")
    output(depth, "", "OPACITY")
    save(m)
    made[name] = m
    return m


shafts = json.loads((base / "shafts.json").read_text())
for stem, rows in sorted(shafts.items()):
    target = folder + "/StaticMeshes/" + stem
    work = folder + "/Import/" + stem
    found = [a for a in run_import(base / "meshes" / (stem + ".glb"), work) if isinstance(a, u.StaticMesh)]
    if len(found) != 1:
        raise RuntimeError("%s: %d meshes" % (stem, len(found)))
    if not assets.rename_asset(found[0].get_path_name().split(".")[0], target):
        raise RuntimeError("cannot move " + stem)
    mesh = assets.load_asset(target)
    nanite = mesh.get_editor_property("nanite_settings")
    nanite.enabled = False
    mesh.set_editor_property("nanite_settings", nanite)
    if len(mesh.get_editor_property("static_materials")) != len(rows):
        raise RuntimeError("%s: %d slots, %d materials" % (
            stem, len(mesh.get_editor_property("static_materials")), len(rows)))
    for i, row in enumerate(rows):
        mesh.set_material(i, material(row))
    save(mesh)
    u.log("FxShared " + stem)
# What the glTF import made beside the meshes is not used.
assets.delete_directory(folder + "/Import")
(Path(os.environ["RB_OUT"]) / "ready").write_text("meshes=%d\n" % len(shafts))
