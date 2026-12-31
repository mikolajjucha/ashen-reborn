"""/Game/L00Glow/M_SpiderLamp: the lit spider lamp, whose crystal glows green."""
import os
from pathlib import Path

import unreal as u

tools = u.AssetToolsHelpers.get_asset_tools()
edit = u.MaterialEditingLibrary
lib = u.EditorAssetLibrary
path = '/Game/L00Glow/M_SpiderLamp'
m = lib.load_asset(path) if lib.does_asset_exist(path) else \
    tools.create_asset('M_SpiderLamp', '/Game/L00Glow', u.Material, u.MaterialFactoryNew())
edit.delete_all_material_expressions(m)
m.set_editor_property('two_sided', True)
textures = '/Game/L00Materials/Details/Details/Textures/LocalTex0'


def node(kind, **props):
    n = edit.create_material_expression(m, getattr(u, 'MaterialExpression' + kind))
    for key, value in props.items():
        n.set_editor_property(key, value)
    return n


def output(n, pin, prop):
    if not edit.connect_material_property(n, pin, getattr(u.MaterialProperty, 'MP_' + prop)):
        raise RuntimeError(prop)


def custom(code):
    n = node('Custom', output_type=u.CustomMaterialOutputType.CMOT_FLOAT3, code=code)
    pin = u.CustomInput()
    pin.set_editor_property('input_name', 'C')
    n.set_editor_property('inputs', [pin])
    if not edit.connect_material_expressions(colour, 'RGB', n, 'C'):
        raise RuntimeError('wiring')
    return n


colour = node('TextureSample', texture=lib.load_asset(textures + '_D'))
normal = node('TextureSample', texture=lib.load_asset(textures + '_N'),
              sampler_type=u.MaterialSamplerType.SAMPLERTYPE_NORMAL)
# Only the crystal is green in the game's texture; the metal is dark grey.
output(custom('return C * (1.0 - smoothstep(0.02, 0.12, C.g - C.b * 0.6));'), '', 'BASE_COLOR')
# No scene light reaches the lamp, so the metal keeps a trace of its own tone.
output(custom('float w = smoothstep(0.02, 0.12, C.g - C.b * 0.6);'
              'return C * lerp(0.35, 1.0, w) + w * C * float3(0.9, 3.0, 1.2);'), '', 'EMISSIVE_COLOR')
output(normal, 'RGB', 'NORMAL')
output(node('Constant', r=.5), '', 'ROUGHNESS')
if not u.AshenMaterialLibrary.ensure_nanite_usage(m):
    raise RuntimeError('nanite')
if not lib.save_loaded_asset(m, False):
    raise RuntimeError('cannot save')
(Path(os.environ['RB_OUT']) / 'ready').write_text('ok\n')
u.log('L00Glow material saved')
