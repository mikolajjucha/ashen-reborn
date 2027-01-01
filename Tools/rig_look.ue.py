"""Generate character materials in a separate /Game/L00RigLook package."""
from pathlib import Path
import json
import os
import unreal as u

base = Path(os.environ["RB_BASE"]) / "L00RigLook"
if Path(u.Paths.convert_relative_path_to_full(u.Paths.project_dir())).resolve() != Path(os.environ["RB_PROJECT"]).resolve():
    raise RuntimeError("Unexpected project")
root = "/Game/L00RigLook"
lib = u.EditorAssetLibrary
tools = u.AssetToolsHelpers.get_asset_tools()
edit = u.MaterialEditingLibrary
compress = u.TextureCompressionSettings
sample = u.MaterialSamplerType
prop = u.MaterialProperty
spec = json.loads((base / "spec.json").read_text())
metals = {"necroguard_full", "wp_sword_short"}
metal_only = os.environ.get("RB_RIG_METAL_ONLY") == "1"


def save(asset):
    if not lib.save_loaded_asset(asset, False):
        raise RuntimeError(asset.get_name())


def asset(name, cls, factory):
    path = root + "/" + name
    if lib.does_asset_exist(path):
        return lib.load_asset(path)
    return tools.create_asset(name, root, cls, factory())


def texture(key, kind):
    job = u.AssetImportTask()
    job.filename = str(base / (key + ".png"))
    job.destination_path = root + "/Textures"
    job.destination_name = "T_" + key
    job.automated = True
    job.replace_existing = True
    job.save = False
    tools.import_asset_tasks([job])
    tex = lib.load_asset(job.destination_path + "/" + job.destination_name)
    tex.set_editor_property("compression_settings", kind)
    tex.set_editor_property("srgb", kind == compress.TC_DEFAULT)
    save(tex)
    return tex


def shader(kind, textures):
    m = asset("M_" + kind, u.Material, u.MaterialFactoryNew)
    edit.delete_all_material_expressions(m)
    m.set_editor_property("two_sided", True)
    if kind == "masked":
        m.set_editor_property("blend_mode", u.BlendMode.BLEND_MASKED)
    if kind in ("skin", "masked"):
        m.set_editor_property("shading_model", u.MaterialShadingModel.MSM_SUBSURFACE)

    def tex(key, y, sampler):
        node = edit.create_material_expression(m, u.MaterialExpressionTextureSampleParameter2D, -1000, y)
        node.set_editor_property("parameter_name", key)
        node.set_editor_property("texture", textures[key])
        node.set_editor_property("sampler_type", sampler)
        return node

    def wire(src, channel, target):
        if not edit.connect_material_property(src, channel, target):
            raise RuntimeError(str(target))

    d = tex("D", -550, sample.SAMPLERTYPE_COLOR)
    n = tex("N", -230, sample.SAMPLERTYPE_NORMAL)
    mask = tex("M", 90, sample.SAMPLERTYPE_MASKS)
    wire(d, "RGB", prop.MP_BASE_COLOR)
    wire(n, "RGB", prop.MP_NORMAL)
    wire(mask, "R", prop.MP_METALLIC)
    wire(mask, "G", prop.MP_ROUGHNESS)
    if kind == "masked":
        wire(d, "A", prop.MP_OPACITY_MASK)
    if kind in ("skin", "masked"):
        tint = edit.create_material_expression(m, u.MaterialExpressionMultiply, -600, 200)
        edit.connect_material_expressions(d, "RGB", tint, "A")
        edit.connect_material_expressions(mask, "B", tint, "B")
        scale = edit.create_material_expression(m, u.MaterialExpressionMultiply, -390, 200)
        scale.set_editor_property("const_b", .14)
        edit.connect_material_expressions(tint, "", scale, "A")
        wire(scale, "", prop.MP_SUBSURFACE_COLOR)
        opacity = edit.create_material_expression(m, u.MaterialExpressionConstant, -350, 370)
        opacity.set_editor_property("r", .93)
        wire(opacity, "", prop.MP_OPACITY)
    save(m)
    return m


masters = {}
if os.environ.get("RB_RIG_FINE_ONLY") == "1":
    # Phenrig and the player's body (rig_look.py --people-only); the rest stays.
    masters = {kind: lib.load_asset(root + "/M_" + kind) for kind in ("opaque", "masked")}
    spec = {name: kind for name, kind in spec.items() if name.endswith("_fine")}
if metal_only:
    masters["opaque"] = lib.load_asset(root + "/M_opaque")
    spec = {name: kind for name, kind in spec.items() if name in metals}
for name, kind in spec.items():
    if name in metals:
        maps = {"D": lib.load_asset("/Game/Lab/Actors/Actors/Textures/Local_" + name + "_D"),
                "N": texture(name + "_N", compress.TC_NORMALMAP),
                "M": texture(name + "_M", compress.TC_MASKS)}
        if [maps[k].get_editor_property("srgb") for k in ("D", "N", "M")] != [True, False, False]:
            raise RuntimeError("Unexpected texture color space for " + name)
        # UE adds normal variance to the roughness channel as it builds
        # lower mips, instead of letting subpixel rings sparkle at distance.
        mask = maps["M"]
        mask.set_editor_property("composite_texture", maps["N"])
        mask.set_editor_property("composite_texture_mode", u.CompositeTextureMode.CTM_NORMAL_ROUGHNESS_TO_GREEN)
        mask.set_editor_property("composite_power", .75)
        save(mask)
        u.log("LOOK metal %s D/N/M sRGB=1/0/0 composite=G" % name)
    else:
        maps = {k: texture(name + "_" + k, c)
                for k, c in (("D", compress.TC_DEFAULT), ("N", compress.TC_NORMALMAP), ("M", compress.TC_MASKS))}
    if kind not in masters:
        masters[kind] = shader(kind, maps)
    mat = asset("MI_" + name, u.MaterialInstanceConstant, u.MaterialInstanceConstantFactoryNew)
    edit.set_material_instance_parent(mat, masters[kind])
    for key, tex in maps.items():
        edit.set_material_instance_texture_parameter_value(mat, key, tex)
    save(mat)
u.log("LOOK READY %d" % len(spec))
