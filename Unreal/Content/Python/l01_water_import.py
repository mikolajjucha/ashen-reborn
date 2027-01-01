"""Build the two L01_A water materials and the hide mask. No sector reimport.

Counterpart of l00_water_import.py for water_l01_a and
water_l05_a_beneath, each with its own VMT params and normal map.
RB_PRIVATE points at Private/, RB_OUT receives the ready marker.
"""
import json
import os
from pathlib import Path
import unreal as u

tag = os.environ.get("RB_TAG", "L01")  # Tools/maps.py
src = Path(os.environ["RB_PRIVATE"]) / f"{tag}Water"
report = json.loads((src / "params.json").read_text())
folder = f"/Game/{tag}Water"
assets = u.EditorAssetLibrary
tools = u.AssetToolsHelpers.get_asset_tools()
edit = u.MaterialEditingLibrary


def material(name, **settings):
    path = folder + "/" + name
    if assets.does_asset_exist(path):
        m = assets.load_asset(path)
        edit.delete_all_material_expressions(m)
    else:
        m = tools.create_asset(name, folder, u.Material, u.MaterialFactoryNew())
    for k, v in settings.items():
        m.set_editor_property(k, v)
    return m


def build(stem, vmt, tex):
    def vector(key):
        return [float(v) for v in vmt[key].strip("[]{}").split()]

    mat = material("M_Water_" + stem, blend_mode=u.BlendMode.BLEND_TRANSLUCENT,
                   translucency_lighting_mode=u.TranslucencyLightingMode.TLM_SURFACE_PER_PIXEL_LIGHTING,
                   screen_space_reflections=True, refraction_method=u.RefractionMode.RM_PIXEL_NORMAL_OFFSET,
                   two_sided=True)

    def node(kind, x, y, **settings):
        n = edit.create_material_expression(mat, getattr(u, "MaterialExpression" + kind), x, y)
        for k, v in settings.items():
            n.set_editor_property(k, v)
        return n

    def link(a, b, pin):
        if not edit.connect_material_expressions(a, "", b, pin):
            raise RuntimeError("Cannot connect " + pin)

    def output(n, prop):
        if not edit.connect_material_property(n, "", getattr(u.MaterialProperty, "MP_" + prop)):
            raise RuntimeError(prop)

    waves = node("Add", -650, 0)
    for i, pin in enumerate(("A", "B")):
        sx, sy, _ = vector("$scroll" + str(i + 1)) if "$scroll" + str(i + 1) in vmt else (0.02, 0.02, 0)
        scale = (3.0, 5.3)[i]
        uv = node("TextureCoordinate", -1500, i * 300, u_tiling=scale, v_tiling=scale)
        pan = node("Panner", -1250, i * 300, speed_x=sx, speed_y=sy)
        link(uv, pan, "Coordinate")
        sample = node("TextureSample", -1000, i * 300, texture=tex,
                      sampler_type=u.MaterialSamplerType.SAMPLERTYPE_NORMAL)
        link(pan, sample, "Coordinates")
        link(sample, waves, pin)
    strength = node("Multiply", -440, 0)
    link(waves, strength, "A")
    link(node("Constant3Vector", -650, 280, constant=u.LinearColor(1.7, 1.7, .5, 1)), strength, "B")
    normal = node("Normalize", -220, 0)
    link(strength, normal, "")
    output(normal, "NORMAL")
    fog = u.LinearColor(*[(v / 255.) ** 2.2 for v in vector("$fogcolor")], 1)
    output(node("Constant3Vector", -200, -400, constant=fog), "BASE_COLOR")
    output(node("Constant", -200, -200, r=.09), "ROUGHNESS")
    tint = vmt.get("$reflecttint", "[1 1 1]")  # Source default: white
    tint_scale = 255. if tint.startswith("{") else 1.  # {..} is 0-255, [..] is 0-1
    reflect = float(vmt.get("$reflectamount", 1)) * sum(float(v) for v in tint.strip("[]{}").split()) / 3 / tint_scale
    output(node("Constant", -200, -100, r=.45 * reflect), "SPECULAR")
    output(node("Constant", -200, 150, r=1. + .035 * float(vmt.get("$refractamount", 0))), "REFRACTION")
    depth = 2.54 * (float(vmt["$fogend"]) - float(vmt["$fogstart"]))
    fade = node("DepthFade", -1000, 650, fade_distance_default=depth)
    opacity = node("Multiply", -750, 650, const_b=.54)
    link(fade, opacity, "A")
    base = node("Add", -500, 650, const_b=.19)
    link(opacity, base, "A")
    edge = node("DepthFade", -200, 650, fade_distance_default=22.)
    link(base, edge, "Opacity")
    output(edge, "OPACITY")
    grazing = node("Fresnel", -950, 1000, exponent=3., base_reflect_fraction=.045)
    scatter = node("Multiply", -700, 1000, const_b=reflect)
    link(grazing, scatter, "A")
    ambient = node("Add", -500, 1000, const_b=0.)
    mirror = node("Multiply", -500, 900)
    link(scatter, mirror, "A")
    link(node("Constant3Vector", -700, 1200, constant=u.LinearColor(.13, .18, .2, 1)), mirror, "B")
    link(mirror, ambient, "A")
    link(node("Constant3Vector", -500, 1200, constant=u.LinearColor(*(c * .45 for c in (fog.r, fog.g, fog.b)), 1)), ambient, "B")
    output(ambient, "EMISSIVE_COLOR")
    edit.layout_material_expressions(mat)
    if not assets.save_loaded_asset(mat, False):
        raise RuntimeError(mat.get_name())


for stem, row in sorted(report.items()):
    # nature/waternull: the effectless underside of another water, no wave map
    # by design. Without a material AshenWater.h does not build the surface.
    if stem == "waternull" and not (src / f"T_Waves_N_{stem}.png").is_file():
        u.log("Water without surface " + stem)
        continue
    task = u.AssetImportTask()
    for k, v in dict(filename=str(src / f"T_Waves_N_{stem}.png"), destination_path=folder,
                     automated=True, replace_existing=True, save=True).items():
        task.set_editor_property(k, v)
    tools.import_asset_tasks([task])
    tex = assets.load_asset(folder + f"/T_Waves_N_{stem}")
    tex.set_editor_property("compression_settings", u.TextureCompressionSettings.TC_NORMALMAP)
    tex.set_editor_property("srgb", False)
    assets.save_loaded_asset(tex, False)
    build(stem, row["params"], tex)

mat = material("M_Hide", blend_mode=u.BlendMode.BLEND_MASKED)
hide = edit.create_material_expression(mat, u.MaterialExpressionConstant, -200, 0)
hide.set_editor_property("r", 0.)
if not edit.connect_material_property(hide, "", u.MaterialProperty.MP_OPACITY_MASK):
    raise RuntimeError("OPACITY_MASK")
if not u.AshenMaterialLibrary.ensure_nanite_usage(mat):
    raise RuntimeError("Nanite mask")
edit.layout_material_expressions(mat)
if not assets.save_loaded_asset(mat, False):
    raise RuntimeError("M_Hide")
(Path(os.environ["RB_OUT"]) / "ready").touch()
