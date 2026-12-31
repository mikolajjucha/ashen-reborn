"""Build the two L00 water materials only. No sector reimport."""
import json
import os
from pathlib import Path
import unreal as u

src = Path(os.environ["RB_PRIVATE"]) / "L00Water"
vmt = json.loads((src / "params.json").read_text())
folder = "/Game/L00Water"
assets = u.EditorAssetLibrary
tools = u.AssetToolsHelpers.get_asset_tools()
edit = u.MaterialEditingLibrary


def vector(key):
    return [float(v) for v in vmt[key].strip("[]{}").split()]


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


def node(kind, x, y, **settings):
    n = edit.create_material_expression(mat, getattr(u, "MaterialExpression"+kind), x, y)
    for k, v in settings.items():
        n.set_editor_property(k, v)
    return n


def link(a, b, pin):
    if not edit.connect_material_expressions(a, "", b, pin):
        raise RuntimeError("Cannot connect " + pin)


def output(n, prop):
    if not edit.connect_material_property(n, "", getattr(u.MaterialProperty, "MP_"+prop)):
        raise RuntimeError(prop)


def save():
    edit.layout_material_expressions(mat)
    if not assets.save_loaded_asset(mat, False):
        raise RuntimeError(mat.get_name())


task = u.AssetImportTask()
for k, v in dict(filename=str(src / "T_Waves_N.png"), destination_path=folder,
                 automated=True, replace_existing=True, save=True).items():
    task.set_editor_property(k, v)
tools.import_asset_tasks([task])
tex = assets.load_asset(folder + "/T_Waves_N")
tex.set_editor_property("compression_settings", u.TextureCompressionSettings.TC_NORMALMAP)
tex.set_editor_property("srgb", False)
assets.save_loaded_asset(tex, False)

mat = material("M_Hide", blend_mode=u.BlendMode.BLEND_MASKED)
output(node("Constant", -200, 0, r=0.), "OPACITY_MASK")
if not u.AshenMaterialLibrary.ensure_nanite_usage(mat):
    raise RuntimeError("Nanite mask")
save()

def water(name, body, glow, mirrored):
    """body: colour the scene's lamps light; glow: colour seen without any."""
    global mat
    mat = material(name, blend_mode=u.BlendMode.BLEND_TRANSLUCENT,
                   translucency_lighting_mode=u.TranslucencyLightingMode.TLM_SURFACE_PER_PIXEL_LIGHTING,
                   screen_space_reflections=True, refraction_method=u.RefractionMode.RM_PIXEL_NORMAL_OFFSET,
                   two_sided=True)
    waves = node("Add", -650, 0)
    for i, pin in enumerate(("A", "B")):
        sx, sy, _ = vector("$scroll"+str(i+1))
        scale = (3.0, 5.3)[i]
        uv = node("TextureCoordinate", -1500, i*300, u_tiling=scale, v_tiling=scale)
        pan = node("Panner", -1250, i*300, speed_x=sx, speed_y=sy)
        link(uv, pan, "Coordinate")
        sample = node("TextureSample", -1000, i*300, texture=tex,
                      sampler_type=u.MaterialSamplerType.SAMPLERTYPE_NORMAL)
        link(pan, sample, "Coordinates")
        link(sample, waves, pin)
    strength = node("Multiply", -440, 0)
    link(waves, strength, "A")
    link(node("Constant3Vector", -650, 280, constant=u.LinearColor(1.7, 1.7, .5, 1)), strength, "B")
    normal = node("Normalize", -220, 0)
    link(strength, normal, "")
    output(normal, "NORMAL")
    fog = u.LinearColor(*[(v/255.)**2.2 for v in vector("$fogcolor")], 1)
    output(node("Constant3Vector", -200, -400, constant=u.LinearColor(*(c*body for c in (fog.r, fog.g, fog.b)), 1)), "BASE_COLOR")
    output(node("Constant", -200, -200, r=.09), "ROUGHNESS")
    reflect = float(vmt["$reflectamount"]) * sum(vector("$reflecttint"))/3
    output(node("Constant", -200, -100, r=.45*reflect), "SPECULAR")
    output(node("Constant", -200, 150, r=1.+.035*float(vmt["$refractamount"])), "REFRACTION")
    # L00 fog starts at zero. DepthFade measures view depth in cm.
    depth = 2.54 * (float(vmt["$fogend"])-float(vmt["$fogstart"]))
    fade = node("DepthFade", -1000, 650, fade_distance_default=.4*depth)
    opacity = node("Multiply", -750, 650, const_b=.55)
    link(fade, opacity, "A")
    base = node("Add", -500, 650, const_b=.33)
    link(opacity, base, "A")
    edge = node("DepthFade", -200, 650, fade_distance_default=22.)
    link(base, edge, "Opacity")
    output(edge, "OPACITY")
    # Approximate fog in-scattering in shadow, where SSR has no on-screen
    # light source. Fresnel reads the animated pixel normal.
    grazing = node("Fresnel", -950, 1000, exponent=3., base_reflect_fraction=.045)
    scatter = node("Multiply", -700, 1000, const_b=reflect)
    link(grazing, scatter, "A")
    ambient = node("Add", -500, 1000, const_b=0.)
    # Cool room light on the ripples, over a dim green water body.
    mirror = node("Multiply", -500, 900)
    link(scatter, mirror, "A")
    link(node("Constant3Vector", -700, 1200, constant=u.LinearColor(*(c*mirrored for c in (.13, .18, .2)), 1)), mirror, "B")
    link(mirror, ambient, "A")
    link(node("Constant3Vector", -500, 1200, constant=u.LinearColor(*(c*glow for c in (fog.r, fog.g, fog.b)), 1)), ambient, "B")
    tint = ambient
    output(tint, "EMISSIVE_COLOR")
    save()


water("M_Water", 1., 1.1, 1.)
# Used by the game unless RB_WATER_LIT=0: murky green where light falls, dark
# in the unlit well instead of shining on its own.
water("M_WaterLit", float(os.environ.get("RB_WATER_BODY", 3.)), float(os.environ.get("RB_WATER_GLOW", .12)),
      float(os.environ.get("RB_WATER_MIRROR", .25)))
(Path(os.environ["RB_OUT"]) / "ready").touch()
