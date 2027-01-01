"""Generate character materials in a separate /Game/L00RigLook package."""
from pathlib import Path
import json
import os
import unreal as u

look_dir = os.environ.get("RB_RIG_LOOK_DIR", "L00RigLook")
base = Path(os.environ["RB_BASE"]) / look_dir
if Path(u.Paths.convert_relative_path_to_full(u.Paths.project_dir())).resolve() != Path(os.environ["RB_PROJECT"]).resolve():
    raise RuntimeError("Unexpected project")
root = "/Game/" + look_dir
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


def texture(key, kind, keep=False):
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
    # The streamer knows nothing of the texel size of a skinned runtime mesh.
    tex.set_editor_property("never_stream", keep)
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


def relief_shader(kind, textures, pores):
    """Skin of rig_relief.py. M: R hollows, G roughness, B share of the tiled pores, A not metal."""
    m = asset("M_" + kind, u.Material, u.MaterialFactoryNew)
    edit.delete_all_material_expressions(m)
    m.set_editor_property("two_sided", True)
    if kind == "fleshmask":
        m.set_editor_property("blend_mode", u.BlendMode.BLEND_MASKED)

    def node(cls, x, y, **values):
        e = edit.create_material_expression(m, getattr(u, "MaterialExpression" + cls), x, y)
        for k, v in values.items():
            e.set_editor_property(k, v)
        return e

    def link(a, out, b, pin):
        if not edit.connect_material_expressions(a, out, b, pin):
            raise RuntimeError("%s.%s -> %s.%s" % (a.get_name(), out, b.get_name(), pin))

    def tex(key, t, y, sampler):
        return node("TextureSampleParameter2D", -1300, y, parameter_name=key, texture=t, sampler_type=sampler)

    d = tex("D", textures["D"], -600, sample.SAMPLERTYPE_COLOR)
    n = tex("N", textures["N"], -300, sample.SAMPLERTYPE_NORMAL)
    mask = tex("M", textures["M"], 0, sample.SAMPLERTYPE_MASKS)
    across = node("ScalarParameter", -1950, 420, parameter_name="TileU", default_value=20.)
    down = node("ScalarParameter", -1950, 520, parameter_name="TileV", default_value=20.)
    tile = node("AppendVector", -1750, 420)
    link(across, "", tile, "A")
    link(down, "", tile, "B")
    uv = node("TextureCoordinate", -1750, 300)
    scaled = node("Multiply", -1550, 340)
    link(uv, "", scaled, "A")
    link(tile, "", scaled, "B")
    pore = tex("Pore", pores, 300, sample.SAMPLERTYPE_MASKS)
    link(scaled, "", pore, "UVs")
    power = node("ScalarParameter", -1300, 560, parameter_name="PoreStrength", default_value=.5)
    share = node("Multiply", -1050, 480)
    link(mask, "B", share, "A")
    link(power, "", share, "B")

    def custom(code, size, y, **pins):
        e = node("Custom", -700, y, code=code, output_type=size)
        names = []
        for k in pins:
            names.append(u.CustomInput())
            names[-1].set_editor_property("input_name", k)
        e.set_editor_property("inputs", names)
        for k, (src, out) in pins.items():
            link(src, out, e, k)
        return e

    three, one = u.CustomMaterialOutputType.CMOT_FLOAT3, u.CustomMaterialOutputType.CMOT_FLOAT1
    bump = custom("float2 s=N.xy/max(N.z,.2)+(float2(Px,Py)*2-1)*K*1.6;return normalize(float3(s,1));", three, -300,
                  N=(n, "RGB"), Px=(pore, "R"), Py=(pore, "G"), K=(share, ""))
    tone = custom("return saturate(D*(1+(T-.5)*K*1.5));", three, -600, D=(d, "RGB"), T=(pore, "B"), K=(share, ""))
    rough = custom("return clamp(R-(T-.5)*K*.6,.2,1);", one, 0, R=(mask, "G"), T=(pore, "B"), K=(share, ""))
    metal = custom("return 1-A;", one, 400, A=(mask, "A"))
    gleam = custom("return .4*lerp(.25,1,A);", one, 200, A=(mask, "R"))
    for src, out, target in ((tone, "", prop.MP_BASE_COLOR), (bump, "", prop.MP_NORMAL), (rough, "", prop.MP_ROUGHNESS),
                             (gleam, "", prop.MP_SPECULAR), (metal, "", prop.MP_METALLIC), (mask, "R", prop.MP_AMBIENT_OCCLUSION)):
        if not edit.connect_material_property(src, out, target):
            raise RuntimeError(str(target))
    if kind == "fleshmask" and not edit.connect_material_property(d, "A", prop.MP_OPACITY_MASK):
        raise RuntimeError("mask")
    save(m)
    return m


masters, pores = {}, None
if os.environ.get("RB_RIG_FINE_ONLY") == "1":
    # Phenrig and the player's body (rig_look.py --people-only); the rest stays.
    masters = {kind: lib.load_asset(root + "/M_" + kind) for kind in ("opaque", "masked")}
    spec = {name: kind for name, kind in spec.items() if name.endswith("_fine")}
only = os.environ.get("RB_RIG_NAMES", "")
if only:    # parts of names, with commas
    spec = {name: kind for name, kind in spec.items() if any(k in name for k in only.split(","))}
if metal_only:
    masters["opaque"] = lib.load_asset(root + "/M_opaque")
    spec = {name: kind for name, kind in spec.items() if name in metals}
for name, kind in spec.items():
    values = kind if isinstance(kind, dict) else {}
    kind = values.get("kind", kind)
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
        maps = {k: texture(name + "_" + k, c, bool(values))
                for k, c in (("D", compress.TC_DEFAULT), ("N", compress.TC_NORMALMAP), ("M", compress.TC_MASKS))}
    if values and not pores:
        pores = texture("skin_detail", compress.TC_MASKS, True)
    if kind not in masters:
        masters[kind] = relief_shader(kind, maps, pores) if values else shader(kind, maps)
    mat = asset("MI_" + name, u.MaterialInstanceConstant, u.MaterialInstanceConstantFactoryNew)
    edit.set_material_instance_parent(mat, masters[kind])
    for key, tex in maps.items():
        edit.set_material_instance_texture_parameter_value(mat, key, tex)
    if values:
        for key, count in zip(("TileU", "TileV"), values["tile"]):
            edit.set_material_instance_scalar_parameter_value(mat, key, float(count))
        edit.set_material_instance_scalar_parameter_value(mat, "PoreStrength", float(values["pore"]))
    save(mat)
u.log("LOOK READY %d" % len(spec))
