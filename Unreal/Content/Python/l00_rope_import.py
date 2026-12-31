"""Import the rope segment and build its twisted-fibre material."""
import os
from pathlib import Path

import unreal as u

base = Path(os.environ['RB_ROPE_OUT'])
out = Path(os.environ['RB_OUT'])
colour = [float(c) for c in (base / 'colour.txt').read_text().split()]
tools = u.AssetToolsHelpers.get_asset_tools()
edit = u.MaterialEditingLibrary
lib = u.EditorAssetLibrary

task = u.AssetImportTask()
task.filename = str(base / 'Rope.glb')
task.destination_path = '/Game/L00Rope'
task.automated = task.replace_existing = task.save = True
tools.import_asset_tasks([task])
mesh = lib.load_asset('/Game/L00Rope/Rope/StaticMeshes/Rope.Rope')
if not isinstance(mesh, u.StaticMesh):
    raise RuntimeError('rope import failed')

path = '/Game/L00Rope/M_Rope'
material = lib.load_asset(path) or tools.create_asset('M_Rope', '/Game/L00Rope', u.Material, u.MaterialFactoryNew())
edit.delete_all_material_expressions(material)
uv = edit.create_material_expression(material, u.MaterialExpressionTextureCoordinate)
node = edit.create_material_expression(material, u.MaterialExpressionCustom)
# Same phase as the geometry (Tools/l00_rope.py): dark grooves between the
# strands, fine fibres running across each strand, a little dirt.
node.set_editor_property('code', '''
float2 q = UV;
float phase = frac(3 * q.x - 3 * q.y);
float groove = sqrt(abs(sin(3.14159265 * phase)));
float2 p = float2(q.x * 60 + q.y * 12, q.y * 8);
float2 i = floor(p), f = frac(p);
f = f * f * (3 - 2 * f);
#define H(c) frac(sin(dot(float2(fmod((c).x + 600, 60.0), fmod((c).y + 80, 8.0)), float2(127.1, 311.7))) * 43758.5453)
float n = lerp(lerp(H(i), H(i + float2(1, 0)), f.x), lerp(H(i + float2(0, 1)), H(i + float2(1, 1)), f.x), f.y);
#undef H
return Colour * (0.22 + 0.78 * groove * groove) * (0.62 + 0.76 * n);
''')
node.set_editor_property('output_type', u.CustomMaterialOutputType.CMOT_FLOAT3)
pins = []
for name in ('UV', 'Colour'):
    pin = u.CustomInput()
    pin.set_editor_property('input_name', name)
    pins.append(pin)
node.set_editor_property('inputs', pins)
tint = edit.create_material_expression(material, u.MaterialExpressionConstant3Vector)
tint.set_editor_property('constant', u.LinearColor(*(c * .8 for c in colour), 1))
if not (edit.connect_material_expressions(uv, '', node, 'UV') and
        edit.connect_material_expressions(tint, '', node, 'Colour')):
    raise RuntimeError('wiring failed')
edit.connect_material_property(node, '', u.MaterialProperty.MP_BASE_COLOR)
rough = edit.create_material_expression(material, u.MaterialExpressionConstant)
rough.set_editor_property('r', .92)
edit.connect_material_property(rough, '', u.MaterialProperty.MP_ROUGHNESS)
material.set_editor_property('used_with_instanced_static_meshes', True)
if not u.AshenMaterialLibrary.ensure_nanite_usage(material):
    raise RuntimeError('no Nanite usage')
mesh.set_material(0, material)
for obj in (material, mesh):
    if not lib.save_loaded_asset(obj, False):
        raise RuntimeError('cannot save')
(out / 'ready').write_text('ok\n')
u.log('L00Rope bounds=%s' % mesh.get_bounding_box())
