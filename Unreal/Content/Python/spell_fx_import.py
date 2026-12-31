"""Import Private/SpellFx and build the five /Game/SpellFx materials.

M_Add and M_Smoke are drawn by AshenSpells.h as instanced planes with custom
data 0 = strength, 1..4 = atlas cell (u, v, width, height), 5..7 = tint.
M_Burnt and M_Ice are decals (Fade, Heat), M_Shield is the ward sphere.
Run by Tools/spell_fx.sh; RB_PRIVATE points at Private/.
"""
import json
import os
import traceback
from pathlib import Path

import unreal as u

base = Path(os.environ["RB_PRIVATE"]).resolve() / "SpellFx"
done = base / "import.ready"
done.unlink(missing_ok=True)
tools = u.AssetToolsHelpers.get_asset_tools()
edit = u.MaterialEditingLibrary
lib = u.EditorAssetLibrary
props = u.MaterialProperty
FOLDER = "/Game/SpellFx"


class Graph:
    def __init__(self, name, **settings):
        self.name, self.y = name, 0
        self.material = tools.create_asset(name, FOLDER, u.Material, u.MaterialFactoryNew())
        if self.material is None:
            raise RuntimeError("Could not create material " + name)
        for key, value in settings.items():
            self.material.set_editor_property(key, value)

    def node(self, kind, inputs=(), **settings):
        self.y += 140
        made = edit.create_material_expression(self.material, kind, -900, self.y)
        for key, value in settings.items():
            made.set_editor_property(key, value)
        for pin, (source, output) in dict(inputs).items():
            if not edit.connect_material_expressions(source, output, made, pin):
                raise RuntimeError(f"{self.name}: could not wire {pin}")
        return made

    def mul(self, a, b):
        return self.node(u.MaterialExpressionMultiply, {"A": a, "B": b}), ""

    def data(self, index, default=1.0):
        return self.node(u.MaterialExpressionPerInstanceCustomData,
                         data_index=index, const_default_value=default), ""

    def scalar(self, name, default):
        return self.node(u.MaterialExpressionScalarParameter,
                         parameter_name=name, default_value=default), ""

    def constant(self, value):
        return self.node(u.MaterialExpressionConstant, r=value), ""

    def sample(self, key, uv=None):
        made = self.node(u.MaterialExpressionTextureSample, {"UVs": uv} if uv else (),
                         texture=textures[key], sampler_type=u.MaterialSamplerType.SAMPLERTYPE_COLOR)
        return made

    def out(self, source, prop):
        if not edit.connect_material_property(source[0], source[1], prop):
            raise RuntimeError(f"{self.name}: could not wire {prop}")

    def save(self):
        if not lib.save_loaded_asset(self.material, False):
            raise RuntimeError("Could not save " + self.name)


def texture(key):
    task = u.AssetImportTask()
    task.filename = str(base / "textures" / (key + ".png"))
    task.destination_path = FOLDER
    task.destination_name = "T_" + key
    task.automated = task.replace_existing = task.save = True
    tools.import_asset_tasks([task])
    made = lib.load_asset(f"{FOLDER}/T_{key}")
    if not isinstance(made, u.Texture2D):
        raise RuntimeError("Missing texture " + key)
    if key != "shield":
        made.set_editor_property("address_x", u.TextureAddress.TA_CLAMP)
        made.set_editor_property("address_y", u.TextureAddress.TA_CLAMP)
    if key == "atlas":  # neighbouring cells must not bleed into each other
        made.set_editor_property("mip_gen_settings", u.TextureMipGenSettings.TMGS_NO_MIPMAPS)
    made.set_editor_property("never_stream", True)
    lib.save_loaded_asset(made, False)
    return made


def sprite(name, key, **settings):
    g = Graph(name, two_sided=True, used_with_instanced_static_meshes=True, **settings)
    uv = g.node(u.MaterialExpressionTextureCoordinate), ""
    corner = g.node(u.MaterialExpressionAppendVector, {"A": g.data(1, 0.0), "B": g.data(2, 0.0)}), ""
    size = g.node(u.MaterialExpressionAppendVector, {"A": g.data(3), "B": g.data(4)}), ""
    cell = g.node(u.MaterialExpressionAdd, {"A": g.mul(uv, size), "B": corner}), ""
    texel = g.sample(key, cell)
    tint = g.node(u.MaterialExpressionPerInstanceCustomData3Vector, data_index=5,
                  const_default_value=u.LinearColor(1, 1, 1, 1)), ""
    return g, texel, g.mul((texel, "RGB"), tint)


def make_add():
    g, _texel, colour = sprite("M_Add", "atlas", blend_mode=u.BlendMode.BLEND_ADDITIVE,
                               shading_model=u.MaterialShadingModel.MSM_UNLIT)
    g.out(g.mul(colour, g.data(0, 0.0)), props.MP_EMISSIVE_COLOR)
    g.out((g.node(u.MaterialExpressionDepthFade, fade_distance_default=14.0,
                  opacity_default=1.0), ""), props.MP_OPACITY)
    g.save()


def make_smoke():
    # Lit, so the explosion light, torches and dark rooms colour it by themselves.
    g, texel, colour = sprite("M_Smoke", "smoke", blend_mode=u.BlendMode.BLEND_TRANSLUCENT,
                              translucency_lighting_mode=u.TranslucencyLightingMode.TLM_VOLUMETRIC_NON_DIRECTIONAL)
    g.out(colour, props.MP_BASE_COLOR)
    g.out(g.constant(1.0), props.MP_ROUGHNESS)
    g.out(g.constant(0.0), props.MP_SPECULAR)
    g.out((g.node(u.MaterialExpressionDepthFade, {"Opacity": g.mul((texel, "A"), g.data(0, 0.0))},
                  fade_distance_default=25.0), ""), props.MP_OPACITY)
    g.save()


def make_decal(name, key, base_scale, roughness, glow):
    g = Graph(name, material_domain=u.MaterialDomain.MD_DEFERRED_DECAL,
              blend_mode=u.BlendMode.BLEND_TRANSLUCENT)
    texel = g.sample(key)
    g.out(g.mul((texel, "RGB"), g.constant(base_scale)), props.MP_BASE_COLOR)
    g.out(g.mul((texel, "A"), g.scalar("Fade", 1.0)), props.MP_OPACITY)
    g.out(g.constant(roughness), props.MP_ROUGHNESS)
    if glow:
        g.out(g.mul((g.sample(glow), "RGB"), g.scalar("Heat", 0.0)), props.MP_EMISSIVE_COLOR)
    g.save()


def make_shield():
    g = Graph("M_Shield", blend_mode=u.BlendMode.BLEND_ADDITIVE, two_sided=True,
              shading_model=u.MaterialShadingModel.MSM_UNLIT)
    uv = g.node(u.MaterialExpressionTextureCoordinate, u_tiling=5.0, v_tiling=3.0), ""
    moving = g.node(u.MaterialExpressionPanner, {"Coordinate": uv}, speed_x=0.05, speed_y=0.08), ""
    tint = g.node(u.MaterialExpressionVectorParameter, parameter_name="Tint",
                  default_value=u.LinearColor(1.0, 0.8, 0.4, 1)), ""
    skin = g.mul((g.sample("shield", moving), "RGB"), tint)
    g.out(g.mul(skin, g.scalar("Fade", 0.0)), props.MP_EMISSIVE_COLOR)
    g.out((g.node(u.MaterialExpressionDepthFade, fade_distance_default=30.0,
                  opacity_default=1.0), ""), props.MP_OPACITY)
    g.save()


try:
    doc = json.loads((base / "spells.json").read_text(encoding="utf-8"))
    textures = {key: texture(key) for key in doc["textures"]}
    make_add()
    make_smoke()
    make_decal("M_Burnt", "burnt", 0.4, 0.95, "glow")
    make_decal("M_Ice", "ice", 0.8, 0.15, None)
    make_shield()
    done.write_text("ok\n")
    u.log("SpellFx imported")
except Exception:
    u.log_error(traceback.format_exc())
    raise
