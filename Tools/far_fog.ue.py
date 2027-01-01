"""/Game/SharedMats/M_far_fog: mgła oryginału dla AshenFar.h (wzór: Docs/Oryginal/zasieg-widzenia.md).

Uruchamia Tools/far_fog.sh; RB_OUT dostaje znacznik ready.
"""
import os
from pathlib import Path
import unreal as u

tools = u.AssetToolsHelpers.get_asset_tools()
edit, lib = u.MaterialEditingLibrary, u.EditorAssetLibrary
path = "/Game/SharedMats/M_far_fog"
m = lib.load_asset(path) if lib.does_asset_exist(path) else \
    tools.create_asset("M_far_fog", "/Game/SharedMats", u.Material, u.MaterialFactoryNew())
edit.delete_all_material_expressions(m)
m.set_editor_property("material_domain", u.MaterialDomain.MD_POST_PROCESS)
m.set_editor_property("blendable_location", u.BlendableLocation.BL_SCENE_COLOR_BEFORE_DOF)
m.set_editor_property("blendable_priority", 50)   # po M_Street (światło odbite też ma być za mgłą)


def node(kind, **props):
    n = edit.create_material_expression(m, getattr(u, "MaterialExpression" + kind))
    for k, v in props.items():
        n.set_editor_property(k, v)
    return n


def scalar(name, value):
    return node("ScalarParameter", parameter_name=name, default_value=value)


def vector(name, *value):
    return node("VectorParameter", parameter_name=name, default_value=u.LinearColor(*value))


custom = node("Custom", output_type=u.CustomMaterialOutputType.CMOT_FLOAT3)
# Silnik nałożył już na obraz swoją mgłę wykładniczą (przezroczyste obiekty i poświaty lamp jej potrzebują).
# Dla brył liczymy ją jeszcze raz, odejmujemy i kładziemy mgłę liniową: clamp((d - start) / (end - start)).
# Wysokościowa jak w shaderze gry: barwa zastępuje światło poniżej Top, całkiem w Bottom; przy oku narasta przez 10 m.
custom.set_editor_property("code", """
float3 at = LWCToFloat(World), eye = LWCToFloat(Eye), ray = at - eye;
float d = length(ray);
if (Depth.r >= Cutoff) return Colour.rgb;
float3 tint = lerp(Second.rgb, Tint.rgb, Blend > 0.5 ? dot(ray / max(d, 1.0), Dir.rgb) * 0.5 + 0.5 : 1.0);
float k = Density * exp2(-Falloff * (eye.z - Base)) * 0.001;
float was = max(exp2(-k * max(d - Skip, 0.0)), 0.02);
float now = 1.0 - saturate((d - Start) / max(End - Start, 1.0)) * On;
float3 lit = max(Colour.rgb - Under.rgb * (1.0 - was), 0.0) / was;
float deep = saturate((Top - at.z) / max(Top - Bottom, 1.0)) * saturate(d / 1016.0) * Deep;
return lerp(tint, lerp(lit, Low.rgb, deep), now);
""")
sources = [("Colour", node("SceneTexture", scene_texture_id=u.SceneTextureId.PPI_POST_PROCESS_INPUT0), "Color"),
           ("Depth", node("SceneTexture", scene_texture_id=u.SceneTextureId.PPI_SCENE_DEPTH), "Color"),
           ("World", node("WorldPosition"), ""), ("Eye", node("CameraPositionWS"), "")]
for name, value in dict(Cutoff=40000., Density=0., Falloff=1e-5, Base=-300., Skip=3000., Start=0., End=1e9, On=0.,
                        Top=0., Bottom=-5000., Deep=0., Blend=0.).items():
    sources.append((name, scalar(name, value), ""))
for name in ("Under", "Tint", "Second", "Low", "Dir"):
    sources.append((name, vector(name, 0, 0, 0, 1), ""))
pins = []
for name, _, _ in sources:
    pin = u.CustomInput()
    pin.set_editor_property("input_name", name)
    pins.append(pin)
custom.set_editor_property("inputs", pins)
for name, source, out in sources:
    if not edit.connect_material_expressions(source, out, custom, name):
        raise RuntimeError("wiring " + name)
if not edit.connect_material_property(custom, "", u.MaterialProperty.MP_EMISSIVE_COLOR):
    raise RuntimeError("output")
if not lib.save_loaded_asset(m, False):
    raise RuntimeError("cannot save")
(Path(os.environ["RB_OUT"]) / "ready").touch()
