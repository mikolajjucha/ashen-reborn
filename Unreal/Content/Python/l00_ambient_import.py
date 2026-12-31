"""Create the four small materials of /Game/L00Ambient.

M_Mote and M_Ring are additive sprites (alpha and colour per instance).
M_Chain sways per instance, M_Web breathes inside its own outline. Both move
with the SwayTime parameter, which the game stops while paused.
"""
import os
import traceback
from pathlib import Path

import unreal as u

out = Path(os.environ['RB_OUT'])
if Path(u.Paths.convert_relative_path_to_full(u.Paths.project_dir())).resolve() != Path(__file__).resolve().parents[2]:
    raise RuntimeError('wrong project')

ROOT = '/Game/L00Ambient'
tools = u.AssetToolsHelpers.get_asset_tools()
edit = u.MaterialEditingLibrary
lib = u.EditorAssetLibrary
props = u.MaterialProperty
CHAIN = '/Game/L00Ropes/ChainLink/Textures/ChainLink'
WEB = '/Game/L00Materials/Details/Details/Textures/LocalTex36'


def say(*args):
    msg = ' '.join(map(str, args))
    u.log('L00Ambient ' + msg)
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
                      output_type={1: kinds.CMOT_FLOAT1, 2: kinds.CMOT_FLOAT2, 3: kinds.CMOT_FLOAT3}[width])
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

    def data(self, index):
        return self.node(u.MaterialExpressionPerInstanceCustomData, data_index=index)

    def scalar(self, name, value):
        return self.node(u.MaterialExpressionScalarParameter, parameter_name=name, default_value=value)

    def constant(self, value):
        return self.node(u.MaterialExpressionConstant, r=value)

    def texture(self, name, path, normal=False):
        kinds = u.MaterialSamplerType
        t = lib.load_asset(path)
        if not isinstance(t, u.Texture2D):
            raise RuntimeError('Missing texture ' + path)
        return self.node(u.MaterialExpressionTextureSampleParameter2D, parameter_name=name, texture=t,
                         sampler_type=kinds.SAMPLERTYPE_NORMAL if normal else kinds.SAMPLERTYPE_COLOR)

    def save(self, *usages):
        for usage in usages:
            self.m.set_editor_property(usage, True)
        if not lib.save_loaded_asset(self.m, False):
            raise RuntimeError('Could not save ' + self.name)


def sprite(name, shape):
    g = Graph(name)
    g.m.set_editor_property('blend_mode', u.BlendMode.BLEND_ADDITIVE)
    g.m.set_editor_property('shading_model', u.MaterialShadingModel.MSM_UNLIT)
    g.m.set_editor_property('two_sided', True)
    uv = g.node(u.MaterialExpressionTextureCoordinate)
    colour = g.custom(shape + 'return float3(R, G, B) * a * A;', 3,
                      [('UV', uv, ''), ('A', g.data(0), ''), ('R', g.data(1), ''),
                       ('G', g.data(2), ''), ('B', g.data(3), '')])
    g.prop(colour, '', props.MP_EMISSIVE_COLOR)
    g.save('used_with_instanced_static_meshes')


def chain():
    g = Graph('M_Chain')
    d = g.texture('D', CHAIN + '_D')
    n = g.texture('N', CHAIN + '_N', True)
    tint = g.node(u.MaterialExpressionMultiply, const_b=0.52)
    g.link(d, 'RGB', tint, 'A')
    g.prop(tint, '', props.MP_BASE_COLOR)
    g.prop(n, 'RGB', props.MP_NORMAL)
    g.prop(g.constant(0.82), '', props.MP_METALLIC)
    g.prop(g.constant(0.88), '', props.MP_ROUGHNESS)
    wpo = g.custom('float s = sin(T * Speed + Phase) + 0.3 * sin(T * Speed * 2.3 + Phase * 1.7);\n'
                   'return float3(cos(Angle), sin(Angle), 0) * Amp * 0.8 * s;', 3,
                   [('T', g.scalar('SwayTime', 0), ''), ('Amp', g.data(0), ''), ('Phase', g.data(1), ''),
                    ('Angle', g.data(2), ''), ('Speed', g.data(3), '')])
    g.prop(wpo, '', props.MP_WORLD_POSITION_OFFSET)
    g.m.set_editor_property('max_world_position_offset_displacement', 9.0)
    g.save('used_with_instanced_static_meshes', 'used_with_nanite')


def web():
    g = Graph('M_Web')
    g.m.set_editor_property('blend_mode', u.BlendMode.BLEND_MASKED)
    g.m.set_editor_property('two_sided', True)
    d = g.texture('D', WEB + '_D')
    n = g.texture('N', WEB + '_N', True)
    g.prop(d, 'RGB', props.MP_BASE_COLOR)
    g.prop(d, 'A', props.MP_OPACITY_MASK)
    g.prop(n, 'RGB', props.MP_NORMAL)
    g.prop(g.constant(0.88), '', props.MP_ROUGHNESS)
    bounds = g.node(u.MaterialExpressionObjectLocalBounds)
    # The thinnest axis of the box is the way the sheet can billow.
    offset = g.custom(
        'float3 ext = max((Mx - Mn) * 0.5, 1.0);\n'
        'float3 q = (LP - (Mn + Mx) * 0.5) / ext;\n'
        'float3 e = ext;\n'
        'float3 axis = e.x <= min(e.y, e.z) ? float3(1, 0, 0) : (e.y <= e.z ? float3(0, 1, 0) : float3(0, 0, 1));\n'
        'float3 w = saturate(1 - q * q);\n'
        'float inner = axis.x > 0 ? w.y * w.z : (axis.y > 0 ? w.x * w.z : w.x * w.y);\n'
        'float phase = dot(Obj, float3(0.013, 0.017, 0.011));\n'
        'return axis * inner * 4.0 * (sin(T * 1.3 + phase) + 0.35 * sin(T * 3.1 + phase * 2.0 + q.x * 2.0));', 3,
        [('LP', g.node(u.MaterialExpressionLocalPosition), ''), ('Mn', bounds, 'Min'), ('Mx', bounds, 'Max'),
         ('Obj', g.node(u.MaterialExpressionObjectPositionWS), ''), ('T', g.scalar('SwayTime', 0), '')])
    world = g.node(u.MaterialExpressionTransform,
                   transform_source_type=u.MaterialVectorCoordTransformSource.TRANSFORMSOURCE_LOCAL,
                   transform_type=u.MaterialVectorCoordTransform.TRANSFORM_WORLD)
    g.link(offset, '', world, '')
    g.prop(world, '', props.MP_WORLD_POSITION_OFFSET)
    g.m.set_editor_property('max_world_position_offset_displacement', 7.0)
    g.save('used_with_nanite')


try:
    if lib.does_directory_exist(ROOT) and not lib.delete_directory(ROOT):
        raise RuntimeError('Could not clear ' + ROOT)
    sprite('M_Mote', 'float2 p = UV * 2 - 1;\nfloat a = saturate(1 - dot(p, p));\n')
    sprite('M_Ring', 'float r = length(UV * 2 - 1);\nfloat a = saturate(1 - abs(r - 0.82) / 0.16);\n'
                     'a += 0.35 * saturate(1 - abs(r - 0.45) / 0.12);\n')
    chain()
    web()
    say('READY', 4)
except Exception:
    say(traceback.format_exc())
    raise
