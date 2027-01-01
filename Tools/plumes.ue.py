"""One lit smoke material for SM01, XP01, impacts and debris. No map imports.
The source alpha is warped by two moving, independently chosen noise cells.
The glow mask vanishes inside all four edges, even at the lowest mip level.
"""
import unreal as u

folder = "/Game/SharedMats"
edit = u.MaterialEditingLibrary
lib = u.EditorAssetLibrary
props = u.MaterialProperty


def material(name, additive=False):
    path = folder + "/" + name
    m = lib.load_asset(path) if lib.does_asset_exist(path) else \
        u.AssetToolsHelpers.get_asset_tools().create_asset(name, folder, u.Material, u.MaterialFactoryNew())
    edit.delete_all_material_expressions(m)
    m.set_editor_property("two_sided", True)
    m.set_editor_property("used_with_instanced_static_meshes", True)
    m.set_editor_property("blend_mode", u.BlendMode.BLEND_ADDITIVE if additive else u.BlendMode.BLEND_TRANSLUCENT)
    if additive:
        m.set_editor_property("shading_model", u.MaterialShadingModel.MSM_UNLIT)
    else:
        m.set_editor_property("translucency_lighting_mode", u.TranslucencyLightingMode.TLM_VOLUMETRIC_NON_DIRECTIONAL)
    return m


def node(cls, **args):
    expr = edit.create_material_expression(mat, getattr(u, "MaterialExpression" + cls), -600, 0)
    for k, v in args.items():
        expr.set_editor_property(k, v)
    return expr


def wire(source, target, pin):
    if not edit.connect_material_expressions(source[0], source[1], target, pin):
        raise RuntimeError("Cannot connect " + pin)


def data(i, default=0.):
    return node("PerInstanceCustomData", data_index=i, const_default_value=default), ""


def vec(i):
    return node("PerInstanceCustomData3Vector", data_index=i, const_default_value=u.LinearColor(1, 1, 1, 1)), ""


def custom(size, code, **inputs):
    expr = node("Custom", code=code, output_type=getattr(u.CustomMaterialOutputType, "CMOT_FLOAT%d" % size))
    pins = []
    for name in inputs:
        pin = u.CustomInput()
        pin.set_editor_property("input_name", name)
        pins.append(pin)
    expr.set_editor_property("inputs", pins)
    for key, source in inputs.items():
        wire(source, expr, key)
    return expr, ""


def output(source, dest):
    if not edit.connect_material_property(source[0], source[1], dest):
        raise RuntimeError("Cannot connect " + str(dest))


def finish(alpha, distance):
    fade = node("DepthFade", fade_distance_default=40.)
    wire(alpha, fade, "Opacity")
    wire(distance, fade, "FadeDistance")
    output((fade, ""), props.MP_OPACITY)
    edit.layout_material_expressions(mat)
    if not lib.save_loaded_asset(mat, False):
        raise RuntimeError(mat.get_path_name())


def noise(coords):
    sample = node("TextureSample", texture=lib.load_asset("/Game/L01Bursts/T_Noise"),
                  sampler_type=u.MaterialSamplerType.SAMPLERTYPE_MASKS)
    wire(coords, sample, "Coordinates")
    return sample, "R"


# The same data layout as M_BurstDust, plus normalized age in slot 9.
mat = material("M_Plume")
uv = node("TextureCoordinate"), ""
age, seed = data(9), data(4)
broad = noise(custom(2, """
float slot = min(floor(Seed*16.),15.);
float2 cell = float2(fmod(slot,4.),floor(slot/4.));
return (cell + .075 + UV*.75 + Age*float2(.08,.14))*.25;
""", Seed=seed, UV=uv, Age=age))
fine = noise(custom(2, "return float2(Seed*6.3,Seed*5.2) + UV*1.35 - Age*float2(.18,.22);",
                    Seed=seed, UV=uv, Age=age))
pic = node("TextureSample", texture=lib.load_asset("/Game/L01Smoke/Textures/smoke_white_thick"),
           sampler_type=u.MaterialSamplerType.SAMPLERTYPE_COLOR)
wire(custom(2, "return saturate(UV+(float2(Broad,Fine)-.5)*.34);", UV=uv, Broad=broad, Fine=fine), pic, "Coordinates")
alpha = custom(1, """
float2 q = abs(UV*2.-1.);
float border = 1.-smoothstep(.69,.985,max(q.x,q.y));
float field = Broad*.66 + Fine*.34;
float r = length(q) + (.5-field)*.68;
float edge = 1.-smoothstep(.13,1.08,r);
float body = lerp(.24,1.,smoothstep(.16+Age*.19,.68,field));
return saturate(border*edge*body*lerp(.57,1.15,Puff)*Alpha);
""", UV=uv, Broad=broad, Fine=fine, Puff=(pic, "A"), Alpha=data(0), Age=age)
tint = custom(3, "return Tint*(.78+.38*Broad);", Tint=vec(1), Broad=broad)
output(tint, props.MP_BASE_COLOR)
output(custom(3, "return Base*Day;", Base=tint, Day=vec(6)), props.MP_EMISSIVE_COLOR)
finish(alpha, data(5, 40.))

# FFire already submits the actual halo diameter and tint for each lamp.
mat = material("M_FireHalo", True)
uv = node("TextureCoordinate"), ""
alpha = custom(1, """
float2 q = UV*2.-1.;
float d = saturate(1.-dot(q,q));
return Alpha*d*d*d*d;
""", UV=uv, Alpha=data(0))
output(vec(3), props.MP_EMISSIVE_COLOR)
finish(alpha, data(6, 12.))
u.log("PLUMES ready")
