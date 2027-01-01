"""Import Private/Trees/src into /Game/Trees (run by Tools/trees.sh).

M_Crown: leaves and twigs of one atlas, two sided foliage, light wind. Per
instance: centre of the crown (0-2), how deep inside it sits (3), tone (4).
SM_<species>_<shape>: three levels of detail; shape 3 is a limb.
SM_<species>_<shape>_S: the far version alone, casts the shadow.
M_None hides the old leaf cards, M_Foot all of them but the collar of the trunk.
M_Litter: decal of fallen leaves with litter between them.
"""
import os
import traceback
from pathlib import Path

import unreal as u

root = Path(__file__).resolve().parents[1]
src = root / "Private/Trees/src"
out = Path(os.environ["RB_OUT"])
if Path(u.Paths.convert_relative_path_to_full(u.Paths.project_dir())).resolve() != root / "Unreal":
    raise RuntimeError("wrong project")
FOLDER = "/Game/Trees"
LODS = 3
SCREENS = [1., .11, .035]  # a spray of 1 m: about 7 m and 22 m away
assets = u.EditorAssetLibrary
tools = u.AssetToolsHelpers.get_asset_tools()
edit = u.MaterialEditingLibrary
meshes = u.get_editor_subsystem(u.StaticMeshEditorSubsystem)
P = u.MaterialProperty


def say(*words):
    line = " ".join(map(str, words))
    print(line, flush=True)
    with open(out / "report", "a") as f:
        f.write(line + "\n")


def save(asset):
    if not assets.save_loaded_asset(asset, False):
        raise RuntimeError(asset.get_name())


def run_import(filename, folder, name):
    task = u.AssetImportTask()
    for k, v in dict(filename=str(filename), destination_path=folder, destination_name=name,
                     automated=True, replace_existing=True, save=False).items():
        task.set_editor_property(k, v)
    tools.import_asset_tasks([task])
    return task.get_editor_property("imported_object_paths")


def texture(name, normal):
    run_import(src / (name + ".png"), FOLDER, name)
    t = assets.load_asset(FOLDER + "/" + name)
    t.set_editor_property("address_x", u.TextureAddress.TA_CLAMP)
    t.set_editor_property("address_y", u.TextureAddress.TA_CLAMP)
    if normal:
        t.set_editor_property("srgb", False)
        t.set_editor_property("compression_settings", u.TextureCompressionSettings.TC_NORMALMAP)
        t.set_editor_property("flip_green_channel", True)  # OpenGL source
    else:
        # A crown far away must not thin out as the mips blur its mask.
        t.set_editor_property("do_scale_mips_for_alpha_coverage", True)
        t.set_editor_property("alpha_coverage_thresholds", u.Vector4(0, 0, 0, .45))
        t.set_editor_property("compression_settings", u.TextureCompressionSettings.TC_DEFAULT)
    save(t)
    return t


NORMAL = r"""
float3 away = normalize(WP - Centre + float3(0, 0, .01));
float3 crown = normalize(lerp(away, float3(0, 0, 1), Up));
// The card's own face, turned the way the crown looks at this place.
float3 leaf = dot(Leaf, crown) < 0 ? -Leaf : Leaf;
float3 wood = dot(Mesh, View) < 0 ? -Mesh : Mesh;
return normalize(lerp(normalize(lerp(crown, leaf, Own)), wood, Bark));
"""
WIND = r"""
float phase = dot(WP, float3(.021, .017, .013));
float s = sin(T * 1.7 + phase), f = sin(T * 3.1 + phase * 2.3), q = sin(T * 6.7 + phase * 9.);
float free = UV.x < .75 || UV.y < .5 ? 1. : .35;
return (float3(.9 * s + .25 * f, .45 * s, .3 * f) + float3(.1, .15, .25) * q * free) * Amp;
"""


def crown_material(colour, normal):
    m = tools.create_asset("M_Crown", FOLDER, u.Material, u.MaterialFactoryNew())
    for k, v in dict(blend_mode=u.BlendMode.BLEND_MASKED, two_sided=True, tangent_space_normal=False,
                     shading_model=u.MaterialShadingModel.MSM_TWO_SIDED_FOLIAGE, opacity_mask_clip_value=.45,
                     dithered_lod_transition=True, used_with_instanced_static_meshes=True,
                     max_world_position_offset_displacement=6.).items():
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
        n = node("Custom", code=code, output_type={1: kinds.CMOT_FLOAT1, 3: kinds.CMOT_FLOAT3}[width])
        pins = []
        for key, _, _ in inputs:
            pin = u.CustomInput()
            pin.set_editor_property("input_name", key)
            pins.append(pin)
        n.set_editor_property("inputs", pins)
        for key, a, pin_out in inputs:
            link(a, pin_out, n, key)
        return n

    number = lambda name, value: node("ScalarParameter", parameter_name=name, default_value=value)
    uv = node("TextureCoordinate")
    bark = custom("return UV.x > .75 && UV.y > .5 ? 1. : 0.;", 1, [("UV", uv, "")])
    d = node("TextureSampleParameter2D", parameter_name="D", texture=colour)
    n = node("TextureSampleParameter2D", parameter_name="N", texture=normal,
             sampler_type=u.MaterialSamplerType.SAMPLERTYPE_NORMAL)
    deep = node("PerInstanceCustomData", data_index=3)
    tone = node("PerInstanceCustomData", data_index=4)
    colour_ = custom(
        "float3 c = T * K.rgb * Gain * (1 + .22 * Tone);\n"
        "c = lerp(c, c * float3(1.12, .92, .8), saturate(Tone) * (1 - Bark));\n"
        "c = lerp(c, c * float3(.8, 1.04, .9), saturate(-Tone) * (1 - Bark));\n"
        "return c * lerp(1, Inner, Deep);", 3,
        [("T", d, "RGB"), ("K", node("VectorParameter", parameter_name="Tint", default_value=u.LinearColor(1, 1, 1, 1)), ""),
         ("Gain", number("Gain", 1.), ""), ("Tone", tone, ""), ("Bark", bark, ""),
         ("Inner", number("Inner", .5), ""), ("Deep", deep, "")])
    prop(colour_, "", "BASE_COLOR")
    prop(custom("return C * S * (1 - Bark);", 3, [("C", colour_, ""), ("S", number("Transmission", .55), ""),
                                                  ("Bark", bark, "")]), "", "SUBSURFACE_COLOR")
    prop(d, "A", "OPACITY_MASK")
    prop(number("Roughness", .8), "", "ROUGHNESS")
    prop(node("Constant", r=.15), "", "SPECULAR")
    prop(custom("return 1 - .55 * Deep;", 1, [("Deep", deep, "")]), "", "AMBIENT_OCCLUSION")
    world = node("Transform", transform_source_type=u.MaterialVectorCoordTransformSource.TRANSFORMSOURCE_TANGENT,
                 transform_type=u.MaterialVectorCoordTransform.TRANSFORM_WORLD)
    link(n, "RGB", world, "")
    where = node("WorldPosition", world_position_shader_offset=
                 u.WorldPositionIncludedOffsets.WPT_EXCLUDE_ALL_SHADER_OFFSETS)
    centre = node("PerInstanceCustomData3Vector", data_index=0)
    prop(custom(NORMAL, 3, [("WP", where, ""), ("Centre", centre, ""), ("Up", number("Up", .45), ""),
                            ("Leaf", world, ""), ("Mesh", node("VertexNormalWS"), ""), ("View", node("CameraVectorWS"), ""),
                            ("Own", number("Own", .4), ""), ("Bark", bark, "")]), "", "NORMAL")
    prop(custom(WIND, 3, [("WP", where, ""), ("T", node("Time"), ""), ("UV", uv, ""), ("Amp", number("Wind", 1.8), "")]),
         "", "WORLD_POSITION_OFFSET")
    save(m)
    return m


def none_material():
    m = tools.create_asset("M_None", FOLDER, u.Material, u.MaterialFactoryNew())
    m.set_editor_property("blend_mode", u.BlendMode.BLEND_MASKED)
    m.set_editor_property("shading_model", u.MaterialShadingModel.MSM_UNLIT)
    n = edit.create_material_expression(m, u.MaterialExpressionConstant, -300, 0)
    edit.connect_material_property(n, "", P.MP_OPACITY_MASK)
    if not u.AshenMaterialLibrary.ensure_nanite_usage(m):
        raise RuntimeError("nanite usage")
    save(m)


def nodes(m):
    """Short hands for a material: node, link, output."""
    def node(kind, **values):
        n = edit.create_material_expression(m, getattr(u, "MaterialExpression" + kind), -600, 0)
        for k, v in values.items():
            n.set_editor_property(k, v)
        return n

    def custom(code, width, inputs):
        kinds = u.CustomMaterialOutputType
        n = node("Custom", code=code, output_type={1: kinds.CMOT_FLOAT1, 3: kinds.CMOT_FLOAT3}[width])
        pins = []
        for key, _, _ in inputs:
            pin = u.CustomInput()
            pin.set_editor_property("input_name", key)
            pins.append(pin)
        n.set_editor_property("inputs", pins)
        for key, a, pin_out in inputs:
            if not edit.connect_material_expressions(a, pin_out, n, key):
                raise RuntimeError("wire " + key)
        return n

    def prop(a, pin_out, target):
        if not edit.connect_material_property(a, pin_out, getattr(P, "MP_" + target)):
            raise RuntimeError("wire " + target)
    return node, custom, prop


def foot_material(picture):
    """The collar of a trunk out of the picture of its leaves (u < 1)."""
    m = tools.create_asset("M_Foot", FOLDER, u.Material, u.MaterialFactoryNew())
    for k, v in dict(blend_mode=u.BlendMode.BLEND_MASKED, two_sided=True, opacity_mask_clip_value=.4).items():
        m.set_editor_property(k, v)
    node, custom, prop = nodes(m)
    d = node("TextureSampleParameter2D", parameter_name="D", texture=picture)
    prop(d, "RGB", "BASE_COLOR")
    prop(custom("return UV.x < 1. ? A : 0.;", 1, [("UV", node("TextureCoordinate"), ""), ("A", d, "A")]), "", "OPACITY_MASK")
    prop(node("Constant", r=.9), "", "ROUGHNESS")
    prop(node("Constant", r=.15), "", "SPECULAR")
    if not u.AshenMaterialLibrary.ensure_nanite_usage(m):
        raise RuntimeError("nanite usage")
    save(m)


def litter_material(picture):
    """Fallen leaves with crumbled ones and earth between them, thin at the rim.

    How thick the litter lies is the blurred alpha of the decal itself.
    """
    m = tools.create_asset("M_Litter", FOLDER, u.Material, u.MaterialFactoryNew())
    m.set_editor_property("material_domain", u.MaterialDomain.MD_DEFERRED_DECAL)
    m.set_editor_property("blend_mode", u.BlendMode.BLEND_TRANSLUCENT)
    node, custom, prop = nodes(m)

    def link(a, b, pin):
        if not edit.connect_material_expressions(a, "", b, pin):
            raise RuntimeError("wire " + pin)

    uv = node("TextureCoordinate")
    leaf = node("TextureSampleParameter2D", parameter_name="Tex", texture=picture)
    blur = []
    for level in (5, 7):
        b = node("TextureSampleParameter2D", parameter_name="Tex", texture=picture,
                 mip_value_mode=u.TextureMipValueMode.TMVM_MIP_LEVEL, const_mip_value=level)
        blur.append(b)
    # Mirrored, so the clamped picture repeats without a seam.
    small_uv = node("Custom", code="float2 p = float2(UV.x * 3.3 + UV.y * .9, UV.y * 3.3 - UV.x * .9) + .31;\n"
                    "return abs(frac(p * .5) * 2 - 1);", output_type=u.CustomMaterialOutputType.CMOT_FLOAT2)
    pin = u.CustomInput()
    pin.set_editor_property("input_name", "UV")
    small_uv.set_editor_property("inputs", [pin])
    link(uv, small_uv, "UV")
    small = node("TextureSampleParameter2D", parameter_name="Tex", texture=picture)
    link(small_uv, small, "UVs")
    grain = node("Noise", scale=.11, levels=3, output_min=.55, output_max=1.35, quality=1)
    earth = node("VectorParameter", parameter_name="Earth", default_value=u.LinearColor(.098, .060, .030, 1))
    prop(custom("float3 c = Earth.rgb * Grain;\n"
                "c = lerp(c, Small * .55 * Grain, SmallA * .75);\n"
                "return lerp(c, Leaf * .8, LeafA);", 3,
                [("Earth", earth, ""), ("Grain", grain, ""), ("Small", small, "RGB"), ("SmallA", small, "A"),
                 ("Leaf", leaf, "RGB"), ("LeafA", leaf, "A")]), "", "BASE_COLOR")
    prop(custom("float2 e = min(UV, 1 - UV);\n"
                "float thick = smoothstep(.05, .34, .6 * A + .4 * B + .1 * (Grain - .95));\n"
                "return max(LeafA, thick * smoothstep(0, .16, min(e.x, e.y)) * Cover);", 1,
                [("UV", uv, ""), ("A", blur[0], "A"), ("B", blur[1], "A"), ("Grain", grain, ""), ("LeafA", leaf, "A"),
                 ("Cover", node("ScalarParameter", parameter_name="Cover", default_value=.88), "")]), "", "OPACITY")
    prop(node("Constant", r=.92), "", "ROUGHNESS")
    prop(node("Constant", r=.2), "", "SPECULAR")
    save(m)


def raw_mesh(name):
    """A .glb as a static mesh in a folder that is thrown away at the end."""
    run_import(src / (name + ".glb"), FOLDER + "/Raw", name)
    found = [a for a in assets.list_assets(FOLDER + "/Raw", True) if a.split(".")[-1] == name]
    for path in found:
        m = assets.load_asset(path)
        if isinstance(m, u.StaticMesh):
            off = m.get_editor_property("nanite_settings")
            off.set_editor_property("enabled", False)
            meshes.set_nanite_settings(m, off, True)
            return m
    raise RuntimeError("no mesh " + name)


def build(name, levels, material):
    path = FOLDER + "/" + name
    m = assets.duplicate_asset(levels[0].get_path_name().split(".")[0], path)
    if not m:
        raise RuntimeError("copy " + name)
    for i, level in enumerate(levels[1:], 1):
        if meshes.set_lod_from_static_mesh(m, i, level, 0, True) != i:
            raise RuntimeError("lod %s %d" % (name, i))
    if len(levels) > 1 and not meshes.set_lod_screen_sizes(m, SCREENS[:len(levels)]):
        raise RuntimeError("screens " + name)
    for i in range(len(m.static_materials)):
        m.set_material(i, material)
    meshes.remove_collisions(m)
    save(m)
    box = m.get_bounding_box()
    say(name, "lods", m.get_num_lods(), "tris", [m.get_num_triangles(i) for i in range(m.get_num_lods())],
        "box %.0f %.0f %.0f / %.0f %.0f %.0f" % (box.min.x, box.min.y, box.min.z, box.max.x, box.max.y, box.max.z))


try:
    if assets.does_directory_exist(FOLDER):
        assets.delete_directory(FOLDER)
    species = [s for s in os.environ["RB_SPECIES"].split(",")]
    pictures = {s: (texture("T_%s_D" % s, False), texture("T_%s_N" % s, True)) for s in species}
    parent = crown_material(*pictures[species[0]])
    none_material()
    foot_material(pictures[species[0]][0])
    litter_material(pictures[species[0]][0])
    shapes = [[raw_mesh("Spray%d_%d" % (i, lod)) for lod in range(LODS)] for i in range(3)]
    shapes.append([raw_mesh("Limb_%d" % lod) for lod in range(LODS)])
    for s in species:
        inst = tools.create_asset("MI_" + s, FOLDER, u.MaterialInstanceConstant, u.MaterialInstanceConstantFactoryNew())
        edit.set_material_instance_parent(inst, parent)
        for key, t in zip("DN", pictures[s]):
            edit.set_material_instance_texture_parameter_value(inst, key, t)
        for pair in os.environ.get("RB_LOOK_" + s.upper(), "").split():
            key, value = pair.split("=")
            edit.set_material_instance_scalar_parameter_value(inst, key, float(value))
        save(inst)
        for i, levels in enumerate(shapes):
            build("SM_%s_%d" % (s, i), levels, inst)
            build("SM_%s_%d_S" % (s, i), levels[-1:], inst)
    assets.delete_directory(FOLDER + "/Raw")
    say("READY", len(species) * 8)
except Exception:
    say(traceback.format_exc())
    raise
