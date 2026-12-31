"""Create /Game/L00Break: M_Web (faint additive silk) and M_Puff (soft dust)."""
import os
import traceback
from pathlib import Path

import unreal as u

out = Path(os.environ['RB_OUT'])
if Path(u.Paths.convert_relative_path_to_full(u.Paths.project_dir())).resolve() != Path(__file__).resolve().parents[2]:
    raise RuntimeError('wrong project')

ROOT = '/Game/L00Break'
tools = u.AssetToolsHelpers.get_asset_tools()
edit = u.MaterialEditingLibrary
lib = u.EditorAssetLibrary
props = u.MaterialProperty


def say(*args):
    msg = ' '.join(map(str, args))
    u.log('L00Break ' + msg)
    with (out / 'report').open('a') as f:
        print(msg, file=f)


class Graph:
    def __init__(self, name):
        self.name = name
        self.m = tools.create_asset(name, ROOT, u.Material, u.MaterialFactoryNew())

    def node(self, cls, **values):
        n = edit.create_material_expression(self.m, cls, -600, 0)
        for key, value in values.items():
            n.set_editor_property(key, value)
        return n

    def custom(self, code, width, inputs):
        kinds = u.CustomMaterialOutputType
        n = self.node(u.MaterialExpressionCustom, code=code,
                      output_type={1: kinds.CMOT_FLOAT1, 3: kinds.CMOT_FLOAT3}[width])
        pins = []
        for key, _, _ in inputs:
            pin = u.CustomInput()
            pin.set_editor_property('input_name', key)
            pins.append(pin)
        n.set_editor_property('inputs', pins)
        for key, source, output in inputs:
            self.link(source, output, n, key)
        return n

    def link(self, a, output, b, pin):
        if not edit.connect_material_expressions(a, output, b, pin):
            raise RuntimeError('%s: could not wire %s' % (self.name, pin))

    def prop(self, a, output, target):
        if not edit.connect_material_property(a, output, target):
            raise RuntimeError('%s: could not wire %s' % (self.name, target))

    def scalar(self, name, value):
        return self.node(u.MaterialExpressionScalarParameter, parameter_name=name, default_value=value)

    def translucent(self, blend):
        self.m.set_editor_property('blend_mode', blend)
        self.m.set_editor_property('two_sided', True)
        # Lit by the lamps without a glow of its own; cheap for large sheets.
        self.m.set_editor_property('translucency_lighting_mode',
                                   u.TranslucencyLightingMode.TLM_VOLUMETRIC_NON_DIRECTIONAL)

    def save(self):
        if not lib.save_loaded_asset(self.m, False):
            raise RuntimeError('Could not save ' + self.name)


def web():
    g = Graph('M_Web')
    g.translucent(u.BlendMode.BLEND_ADDITIVE)
    sample = lib.load_asset('/Game/L00Materials/Details/Details/Textures/LocalTex36_D')
    if not isinstance(sample, u.Texture2D):
        raise RuntimeError('Missing web texture')
    d = g.node(u.MaterialExpressionTextureSampleParameter2D, parameter_name='D', texture=sample,
               sampler_type=u.MaterialSamplerType.SAMPLERTYPE_COLOR)
    # Greyish silk: the painted shading stays, the green cast mostly goes.
    colour = g.custom(
        'float l = dot(C, float3(0.2126, 0.7152, 0.0722));\n'
        'float shade = clamp(0.45 + 0.55 * l / max(Mean, 0.005), 0.4, 1.7);\n'
        'return float3(0.33, 0.345, 0.34) * shade;', 3,
        [('C', d, 'RGB'), ('Mean', g.scalar('Mean', 0.03), '')])
    g.prop(colour, '', props.MP_BASE_COLOR)
    alpha = g.custom('return saturate(pow(A, 1.15) * Strength);', 1,
                     [('A', d, 'A'), ('Strength', g.scalar('Strength', 0.65), '')])
    g.prop(alpha, '', props.MP_OPACITY)
    faint = g.custom('return C * 0.006;', 3, [('C', colour, '')])
    g.prop(faint, '', props.MP_EMISSIVE_COLOR)
    bounds = g.node(u.MaterialExpressionObjectLocalBounds)
    offset = g.custom(
        'float3 ext = max((Mx - Mn) * 0.5, 1.0);\n'
        'float3 q = (LP - (Mn + Mx) * 0.5) / ext;\n'
        'float3 axis = ext.x <= min(ext.y, ext.z) ? float3(1, 0, 0) : (ext.y <= ext.z ? float3(0, 1, 0) : float3(0, 0, 1));\n'
        'float3 w = saturate(1 - q * q);\n'
        'float inner = axis.x > 0 ? w.y * w.z : (axis.y > 0 ? w.x * w.z : w.x * w.y);\n'
        'float phase = dot(Obj, float3(0.013, 0.017, 0.011));\n'
        'return axis * inner * Sway * (sin(T * 1.3 + phase) + 0.35 * sin(T * 3.1 + phase * 2.0 + q.x * 2.0));', 3,
        [('LP', g.node(u.MaterialExpressionLocalPosition), ''), ('Mn', bounds, 'Min'), ('Mx', bounds, 'Max'),
         ('Obj', g.node(u.MaterialExpressionObjectPositionWS), ''), ('T', g.scalar('SwayTime', 0), ''),
         ('Sway', g.scalar('Sway', 3.0), '')])
    world = g.node(u.MaterialExpressionTransform,
                   transform_source_type=u.MaterialVectorCoordTransformSource.TRANSFORMSOURCE_LOCAL,
                   transform_type=u.MaterialVectorCoordTransform.TRANSFORM_WORLD)
    g.link(offset, '', world, '')
    g.prop(world, '', props.MP_WORLD_POSITION_OFFSET)
    g.save()


def puff():
    g = Graph('M_Puff')
    g.translucent(u.BlendMode.BLEND_TRANSLUCENT)
    colour = g.node(u.MaterialExpressionConstant3Vector, constant=u.LinearColor(.30, .25, .19, 1))
    g.prop(colour, '', props.MP_BASE_COLOR)
    faint = g.node(u.MaterialExpressionConstant3Vector, constant=u.LinearColor(.004, .0033, .0026, 1))
    g.prop(faint, '', props.MP_EMISSIVE_COLOR)
    uv = g.node(u.MaterialExpressionTextureCoordinate)
    # Custom primitive data 0 is the fade, 1 makes every puff's clumps differ.
    fade = g.node(u.MaterialExpressionScalarParameter, parameter_name='Fade', default_value=0.0,
                  use_custom_primitive_data=True, primitive_data_index=0)
    seed = g.node(u.MaterialExpressionScalarParameter, parameter_name='Seed', default_value=0.0,
                  use_custom_primitive_data=True, primitive_data_index=1)
    shape = g.custom(
        'float2 p = UV * 2 - 1;\n'
        'float r = saturate(1 - dot(p, p));\n'
        'float2 q = UV * 3.5 + Seed * 17.0;\n'
        'float n = 0, k = 0.62;\n'
        'for (int o = 0; o < 2; ++o) {\n'
        '  float2 i = floor(q), f = frac(q); f = f * f * (3 - 2 * f);\n'
        '  float4 h = frac(sin(float4(dot(i, float2(127.1, 311.7)), dot(i + float2(1, 0), float2(127.1, 311.7)),\n'
        '                             dot(i + float2(0, 1), float2(127.1, 311.7)), dot(i + 1, float2(127.1, 311.7)))) * 43758.5453);\n'
        '  n += k * lerp(lerp(h.x, h.y, f.x), lerp(h.z, h.w, f.x), f.y); k *= 0.6; q *= 2.3;\n'
        '}\n'
        'return r * r * saturate(n * 1.5 - 0.15) * A;', 1,
        [('UV', uv, ''), ('A', fade, ''), ('Seed', seed, '')])
    soft = g.node(u.MaterialExpressionDepthFade, fade_distance_default=30.0)
    g.link(shape, '', soft, 'Opacity')
    g.prop(soft, '', props.MP_OPACITY)
    g.save()


try:
    if lib.does_directory_exist(ROOT) and not lib.delete_directory(ROOT):
        raise RuntimeError('Could not clear ' + ROOT)
    web()
    puff()
    say('READY', 2)
except Exception:
    say(traceback.format_exc())
    raise
