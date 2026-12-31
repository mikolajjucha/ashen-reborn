"""/Game/L00Far/M_Far: what lies far away sinks into the dark."""
import os
from pathlib import Path

import unreal as u

tools = u.AssetToolsHelpers.get_asset_tools()
edit = u.MaterialEditingLibrary
lib = u.EditorAssetLibrary
path = '/Game/L00Far/M_Far'
m = lib.load_asset(path) or tools.create_asset('M_Far', '/Game/L00Far', u.Material, u.MaterialFactoryNew())
edit.delete_all_material_expressions(m)
m.set_editor_property('material_domain', u.MaterialDomain.MD_POST_PROCESS)
m.set_editor_property('blendable_location', u.BlendableLocation.BL_SCENE_COLOR_BEFORE_DOF)


def node(kind, **props):
    n = edit.create_material_expression(m, getattr(u, 'MaterialExpression' + kind))
    for key, value in props.items():
        n.set_editor_property(key, value)
    return n


colour = node('SceneTexture', scene_texture_id=u.SceneTextureId.PPI_POST_PROCESS_INPUT0)
depth = node('SceneTexture', scene_texture_id=u.SceneTextureId.PPI_SCENE_DEPTH)
custom = node('Custom', output_type=u.CustomMaterialOutputType.CMOT_FLOAT3)
# Only distance decides: rooms and the arena floor are nearer than Start.
custom.set_editor_property('code', '''
float w = smoothstep(Start, End, Depth);
return Colour.rgb * lerp(1.0, Keep, w);
''')
sources = [('Colour', colour, 'Color'), ('Depth', depth, 'Color'),
           ('Start', node('ScalarParameter', parameter_name='Start', default_value=1500.0), ''),
           ('End', node('ScalarParameter', parameter_name='End', default_value=3200.0), ''),
           ('Keep', node('ScalarParameter', parameter_name='Keep', default_value=0.5), '')]
pins = []
for name, _, _ in sources:
    pin = u.CustomInput()
    pin.set_editor_property('input_name', name)
    pins.append(pin)
custom.set_editor_property('inputs', pins)
for name, source, out in sources:
    if not edit.connect_material_expressions(source, out, custom, name):
        raise RuntimeError('wiring ' + name)
if not edit.connect_material_property(custom, '', u.MaterialProperty.MP_EMISSIVE_COLOR):
    raise RuntimeError('output')
if not lib.save_loaded_asset(m, False):
    raise RuntimeError('cannot save')
(Path(os.environ['RB_OUT']) / 'ready').write_text('ok\n')
u.log('L00Far material saved')
