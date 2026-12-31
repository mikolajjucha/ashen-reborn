"""Import campfire logs and maps; build the log and two decal materials."""
import os
from pathlib import Path

import unreal as u

base = Path(os.environ['RB_CAMP_OUT'])
out = Path(os.environ['RB_OUT'])
tools = u.AssetToolsHelpers.get_asset_tools()
edit = u.MaterialEditingLibrary
lib = u.EditorAssetLibrary
FOLDER = '/Game/L00Camp'
P = u.MaterialProperty


def run_import(file, folder):
    task = u.AssetImportTask()
    task.filename = str(file)
    task.destination_path = folder
    task.automated = task.replace_existing = task.save = True
    tools.import_asset_tasks([task])


def save(obj):
    if not lib.save_loaded_asset(obj, False):
        raise RuntimeError('cannot save ' + obj.get_name())


def texture(name, srgb, normal=False):
    run_import(base / (name + '.png'), FOLDER + '/Textures')
    t = lib.load_asset(FOLDER + '/Textures/' + name)
    t.set_editor_property('srgb', srgb)
    if normal:
        t.set_editor_property('compression_settings', u.TextureCompressionSettings.TC_NORMALMAP)
    elif not srgb:
        t.set_editor_property('compression_settings', u.TextureCompressionSettings.TC_GRAYSCALE)
    save(t)
    return t


def material(name, decal):
    path = FOLDER + '/' + name
    m = lib.load_asset(path) or tools.create_asset(name, FOLDER, u.Material, u.MaterialFactoryNew())
    edit.delete_all_material_expressions(m)
    if decal:
        m.set_editor_property('material_domain', u.MaterialDomain.MD_DEFERRED_DECAL)
        m.set_editor_property('blend_mode', u.BlendMode.BLEND_TRANSLUCENT)
    return m


def node(m, kind, **props):
    n = edit.create_material_expression(m, getattr(u, 'MaterialExpression' + kind))
    for key, value in props.items():
        n.set_editor_property(key, value)
    return n


def link(a, pin, b, name):
    if not edit.connect_material_expressions(a, pin, b, name):
        raise RuntimeError('wiring ' + name)


def output(n, pin, prop):
    if not edit.connect_material_property(n, pin, prop):
        raise RuntimeError('output ' + str(prop))


def sample(m, tex, kind='SAMPLERTYPE_COLOR'):
    return node(m, 'TextureSample', texture=tex, sampler_type=getattr(u.MaterialSamplerType, kind))


def scalar(m, value, prop):
    output(node(m, 'Constant', r=value), '', prop)


def embers(m, tex, strength):
    """Slow uneven breathing; neighbouring embers are out of step."""
    mask = sample(m, tex, 'SAMPLERTYPE_LINEAR_GRAYSCALE')
    custom = node(m, 'Custom', output_type=u.CustomMaterialOutputType.CMOT_FLOAT3)
    custom.set_editor_property('code', '''
float a = dot(Where.xy, float2(0.11, 0.07)) + Where.z * 0.05;
float pulse = 0.72 + 0.18 * sin(Time * 1.7 + a * 1.9) + 0.14 * sin(Time * 3.1 - a * 3.3);
float3 hot = lerp(float3(0.55, 0.03, 0.0), float3(1.0, 0.36, 0.05), saturate(Mask * 1.3));
return hot * Mask * pulse * Strength;
''')
    pins = []
    for name in ('Mask', 'Time', 'Where', 'Strength'):
        pin = u.CustomInput()
        pin.set_editor_property('input_name', name)
        pins.append(pin)
    custom.set_editor_property('inputs', pins)
    link(mask, 'R', custom, 'Mask')
    link(node(m, 'Time'), '', custom, 'Time')
    link(node(m, 'WorldPosition'), '', custom, 'Where')
    link(node(m, 'Constant', r=strength), '', custom, 'Strength')
    output(custom, '', P.MP_EMISSIVE_COLOR)


def finish(m):
    save(m)


maps = {n: texture(n, True) for n in ('wood_D', 'ash_D', 'spot_D')}
maps.update({n: texture(n, False) for n in ('wood_E', 'ash_E')})
maps['wood_N'] = texture('wood_N', False, True)

logs = material('M_Logs', False)
output(sample(logs, maps['wood_D']), 'RGB', P.MP_BASE_COLOR)
output(sample(logs, maps['wood_N'], 'SAMPLERTYPE_NORMAL'), 'RGB', P.MP_NORMAL)
scalar(logs, .93, P.MP_ROUGHNESS)
scalar(logs, .2, P.MP_SPECULAR)
embers(logs, maps['wood_E'], 9.0)
logs.set_editor_property('two_sided', True)
if not u.AshenMaterialLibrary.ensure_nanite_usage(logs):
    raise RuntimeError('no Nanite usage')
finish(logs)

for name, colour, glow in (('M_Ash', 'ash_D', 'ash_E'), ('M_Spot', 'spot_D', None)):
    m = material(name, True)
    tex = sample(m, maps[colour])
    output(tex, 'RGB', P.MP_BASE_COLOR)
    output(tex, 'A', P.MP_OPACITY)
    scalar(m, .98, P.MP_ROUGHNESS)
    scalar(m, .1, P.MP_SPECULAR)
    if glow:
        embers(m, maps[glow], 5.0)
    finish(m)

run_import(base / 'Camp.glb', FOLDER)
mesh = lib.load_asset(FOLDER + '/Camp/StaticMeshes/Camp.Camp')
if not isinstance(mesh, u.StaticMesh):
    raise RuntimeError('camp mesh import failed')
for index in range(len(mesh.static_materials)):
    mesh.set_material(index, logs)
save(mesh)
(out / 'ready').write_text('ok\n')
u.log('L00Camp bounds=%s' % mesh.get_bounding_box())
