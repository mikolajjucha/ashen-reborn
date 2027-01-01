"""Build /Game/Sky from Private/Sky (Tools/sky_export.py). Run via bash Tools/sky_export.sh."""
import json
import os
from pathlib import Path
import unreal as u

sky = os.environ.get("RB_SKY_DIR", "Sky")  # Tools/sky_export.sh
src = Path(os.environ["RB_PRIVATE"]) / sky
data = json.loads((src / "sky.json").read_text())
folder = "/Game/" + sky
assets = u.EditorAssetLibrary
tools = u.AssetToolsHelpers.get_asset_tools()
edit = u.MaterialEditingLibrary

textures = {}
for name, settings in data["textures"].items():
    task = u.AssetImportTask()
    for k, v in dict(filename=str(src / (name + ".png")), destination_path=folder,
                     automated=True, replace_existing=True, save=True).items():
        task.set_editor_property(k, v)
    tools.import_asset_tasks([task])
    tex = assets.load_asset(folder + "/" + name)
    if tex is None:
        raise RuntimeError("Texture import " + name)
    tex.set_editor_property("never_stream", True)
    if settings.get("clamp"):
        tex.set_editor_property("address_x", u.TextureAddress.TA_CLAMP)
        tex.set_editor_property("address_y", u.TextureAddress.TA_CLAMP)
    if settings.get("sky") or settings.get("light"):
        tex.set_editor_property("mip_gen_settings", u.TextureMipGenSettings.TMGS_NO_MIPMAPS)
        # Block compression shows as banding in sky gradients and lightmaps.
        tex.set_editor_property("compression_settings", u.TextureCompressionSettings.TC_EDITOR_ICON)
        tex.set_editor_property("srgb", True)
    if settings.get("normal"):
        tex.set_editor_property("compression_settings", u.TextureCompressionSettings.TC_NORMALMAP)
        tex.set_editor_property("srgb", False)
    assets.save_loaded_asset(tex, False)
    textures[name] = tex
white = u.load_asset("/Engine/EngineResources/WhiteSquareTexture")
first = next(t for n, t in textures.items() if not data["textures"][n].get("normal"))
normal_tex = textures["T_Sea_N"]


def material(name, **settings):
    mat = tools.create_asset(name, folder, u.Material, u.MaterialFactoryNew())
    mat.set_editor_property("shading_model", u.MaterialShadingModel.MSM_UNLIT)
    mat.set_editor_property("two_sided", True)
    for k, v in settings.items():
        mat.set_editor_property(k, v)
    return mat


def node(mat, kind, x, y, **settings):
    n = edit.create_material_expression(mat, getattr(u, "MaterialExpression" + kind), x, y)
    for k, v in settings.items():
        n.set_editor_property(k, v)
    return n


def link(a, b, pin, out=""):
    if not edit.connect_material_expressions(a, out, b, pin):
        raise RuntimeError("Cannot connect " + pin)


def output(n, prop, out=""):
    if not edit.connect_material_property(n, out, getattr(u.MaterialProperty, "MP_" + prop)):
        raise RuntimeError(prop)


def custom(mat, code, inputs, x=-300, y=0):
    n = node(mat, "Custom", x, y, code=code,
             output_type=u.CustomMaterialOutputType.CMOT_FLOAT3)
    pins = []
    for name, _ in inputs:
        pin = u.CustomInput()
        pin.set_editor_property("input_name", name)
        pins.append(pin)
    n.set_editor_property("inputs", pins)
    for name, source in inputs:
        link(source[0], n, name, source[1])
    return n


def sample(mat, name, tex, x, y, uv=None, kind=u.MaterialSamplerType.SAMPLERTYPE_COLOR):
    n = node(mat, "TextureSampleParameter2D", x, y, parameter_name=name, texture=tex, sampler_type=kind)
    if uv:
        link(uv, n, "Coordinates")
    return n


def scalar(mat, name, value, x, y):
    return node(mat, "ScalarParameter", x, y, parameter_name=name, default_value=value)


def colour(mat, name, value, x, y):
    return node(mat, "VectorParameter", x, y, parameter_name=name,
                default_value=u.LinearColor(*value, 1))


def fog_inputs(mat):
    return [("World", (node(mat, "WorldPosition", -900, 500), "")),
            ("Eye", (node(mat, "CameraPositionWS", -900, 600), "")),
            ("Push", (scalar(mat, "Push", 50., -900, 700), "")),
            ("Start", (scalar(mat, "FogStart", 0., -900, 800), "")),
            ("End", (scalar(mat, "FogEnd", 8000., -900, 900), "")),
            ("Fog", (colour(mat, "FogColor", (0., 0., 0.), -900, 1000), "")),
            ("Gain", (scalar(mat, "Gain", 1., -900, 1200), ""))]


# Sky fog of sky_camera, in Source units of the apparent (unpushed) distance.
FOG = "float f=saturate((length(World-Eye)/(Push*2.54)-Start)/max(End-Start,1.));\n"


def save(mat):
    edit.layout_material_expressions(mat)
    if not assets.save_loaded_asset(mat, False):
        raise RuntimeError(mat.get_name())


mat = material("M_SkyBox")
tex = sample(mat, "Tex", first, -700, 0)
output(custom(mat, "return Tex*Gain;",
              [("Tex", (tex, "RGB")), ("Gain", (scalar(mat, "Gain", 1., -700, 300), ""))]),
       "EMISSIVE_COLOR")
save(mat)

for name, translucent in (("M_SkyRoom", False), ("M_SkyMask", False), ("M_SkyFog", True)):
    extra = {}
    if name == "M_SkyMask":
        extra = dict(blend_mode=u.BlendMode.BLEND_MASKED)
    if translucent:
        extra = dict(blend_mode=u.BlendMode.BLEND_TRANSLUCENT, use_translucency_vertex_fog=False)
    mat = material(name, **extra)
    uv = None
    if translucent:
        # $baseTextureTransform scroll: rate .02, angle 90.
        uv = node(mat, "Panner", -1000, 0, speed_x=0., speed_y=.02)
        link(node(mat, "TextureCoordinate", -1200, 0), uv, "Coordinate")
    tex = sample(mat, "Tex", first, -700, 0, uv)
    light = sample(mat, "Light", first, -700, 250,
                   node(mat, "TextureCoordinate", -1000, 250, coordinate_index=1))
    shade = node(mat, "VertexColor", -700, 450)
    output(custom(mat, FOG + "return lerp(Tex*(Light*4.)*(Shade*4.),Fog,f)*Gain;",
                  [("Tex", (tex, "RGB")), ("Light", (light, "RGB")), ("Shade", (shade, ""))]
                  + fog_inputs(mat)), "EMISSIVE_COLOR")
    if translucent:
        output(tex, "OPACITY", "A")
    if name == "M_SkyMask":
        output(tex, "OPACITY_MASK", "A")
    save(mat)

mat = material("M_SkySea")
waves = node(mat, "Add", -900, 0)
for i, (pin, tiling, speed) in enumerate((("A", 2.0, (.014, .014)), ("B", 3.7, (-.02, .009)))):
    coords = node(mat, "TextureCoordinate", -1600, i * 250, u_tiling=tiling, v_tiling=tiling)
    pan = node(mat, "Panner", -1400, i * 250, speed_x=speed[0], speed_y=speed[1])
    link(coords, pan, "Coordinate")
    wave = sample(mat, "Waves" + pin, normal_tex, -1200, i * 250, pan,
                  u.MaterialSamplerType.SAMPLERTYPE_NORMAL)
    link(wave, waves, pin, "RGB")
code = FOG + """float3 n=normalize(float3(Waves.xy*.35,1.));
float3 v=normalize(World-Eye);
float3 r=reflect(v,n);
float fresnel=.03+.97*pow(1.-saturate(dot(-v,n)),5.);
float3 sky=lerp(Horizon,Zenith,saturate(r.z*2.5));
return lerp(lerp(Deep,sky,fresnel),Fog,f)*Gain;"""
output(custom(mat, code,
              [("Waves", (waves, "")), ("Deep", (colour(mat, "Deep", (.02, .04, .035), -700, 300), "")),
               ("Horizon", (colour(mat, "Horizon", (.1, .16, .22), -700, 400), "")),
               ("Zenith", (colour(mat, "Zenith", (.05, .08, .14), -700, 500), ""))]
              + fog_inputs(mat)), "EMISSIVE_COLOR")
save(mat)
(Path(os.environ["RB_OUT"]) / "ready").touch()
