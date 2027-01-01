"""Private/NewRocks/*.glb -> /Game/NewRocks: Nanite meshes and one material per
old one (Tools/new_rocks.sh, after Tools/new_rocks.py). Needs /Game/SurfaceLook
(the two CC0 scans). Meshes already imported from the same file are skipped.
"""
import hashlib
import json
import os
import re
import sys
import traceback
from pathlib import Path

import unreal as u

base = Path(os.environ['RB_BASE'])
out = Path(os.environ['RB_OUT'])
here = Path(__file__).resolve()
if Path(u.Paths.convert_relative_path_to_full(u.Paths.project_dir())).resolve() != here.parents[2]:
    raise RuntimeError('wrong project')
data = base / 'NewRocks'
ROOT = '/Game/NewRocks'
lib, edit = u.EditorAssetLibrary, u.MaterialEditingLibrary
tools = u.AssetToolsHelpers.get_asset_tools()
editor = u.get_editor_subsystem(u.StaticMeshEditorSubsystem)


def say(*args):
    text = ' '.join(map(str, args))
    u.log('NewRocks ' + text)
    with (out / 'report').open('a') as f:
        print(text, file=f)


def save(asset):
    if not lib.save_loaded_asset(asset, False):
        raise RuntimeError('Could not save ' + asset.get_path_name())


def load(path):
    asset = lib.load_asset(path) if lib.does_asset_exist(path) else None
    if not asset:
        raise RuntimeError('Missing ' + path)
    return asset


def master(code):
    path = ROOT + '/M_NewRock'
    prop = u.MaterialProperty
    if lib.does_asset_exist(path):
        mat = load(path)
        shader = edit.get_material_property_input_node(mat, prop.MP_BASE_COLOR)
        if shader.get_editor_property('code') != code:
            shader.set_editor_property('code', code)
            save(mat)
        return mat
    mat = tools.create_asset('M_NewRock', ROOT, u.Material, u.MaterialFactoryNew())
    items = []

    def node(cls, **kw):
        n = edit.create_material_expression(mat, cls, -1000, 130 * len(items) - 1000)
        for k, v in kw.items():
            n.set_editor_property(k, v)
        return n

    kind = u.MaterialSamplerType
    for k, path_, s in (('D', '/Engine/EngineResources/WhiteSquareTexture', kind.SAMPLERTYPE_COLOR),
                        ('N', '/Engine/EngineMaterials/DefaultNormal', kind.SAMPLERTYPE_NORMAL),
                        ('Stone', '/Game/SurfaceLook/T_Surface1', kind.SAMPLERTYPE_MASKS),
                        ('Cliff', '/Game/SurfaceLook/T_Surface2', kind.SAMPLERTYPE_MASKS)):
        items.append((k, node(u.MaterialExpressionTextureObjectParameter, parameter_name=k, texture=load(path_), sampler_type=s), ''))
    for k, v in dict(Coarse=78., Fine=31., Grain=1., Gain=1., Own=1.1, Sharp=.95).items():
        items.append((k, node(u.MaterialExpressionScalarParameter, parameter_name=k, default_value=v), ''))
    items.append(('Tint', node(u.MaterialExpressionVectorParameter, parameter_name='Tint', default_value=u.LinearColor(1, 1, 1, 1)), ''))
    for k, cls in (('Geo', u.MaterialExpressionVertexNormalWS), ('Pos', u.MaterialExpressionWorldPosition),
                   ('Eye', u.MaterialExpressionCameraPositionWS), ('Obj', u.MaterialExpressionObjectPositionWS),
                   ('Hue', u.MaterialExpressionVertexColor)):
        items.append((k, node(cls), ''))
    uv = node(u.MaterialExpressionTextureCoordinate)
    items.append(('UV', uv, ''))
    for k, cls in (('Dx', u.MaterialExpressionDDX), ('Dy', u.MaterialExpressionDDY)):
        d = node(cls)
        if not edit.connect_material_expressions(uv, '', d, ''):
            raise RuntimeError(k)
        items.append((k, d, ''))
    types = u.CustomMaterialOutputType
    pins, more = [], []
    for k, _, _ in items:
        pin = u.CustomInput()
        pin.set_editor_property('input_name', k)
        pins.append(pin)
    for k, t in (('Bent', types.CMOT_FLOAT3), ('OutRough', types.CMOT_FLOAT1), ('OutAO', types.CMOT_FLOAT1)):
        o = u.CustomOutput()
        o.set_editor_property('output_type', t)
        o.set_editor_property('output_name', k)
        more.append(o)
    shader = edit.create_material_expression(mat, u.MaterialExpressionCustom, -350, -300)
    for k, v in dict(description='NewRock', code=code, output_type=types.CMOT_FLOAT3, inputs=pins, additional_outputs=more).items():
        shader.set_editor_property(k, v)
    for k, source, pin in items:
        if not edit.connect_material_expressions(source, pin, shader, k):
            raise RuntimeError('Input ' + k)
    for k, p in (('', prop.MP_BASE_COLOR), ('Bent', prop.MP_NORMAL), ('OutRough', prop.MP_ROUGHNESS), ('OutAO', prop.MP_AMBIENT_OCCLUSION)):
        if not edit.connect_material_property(shader, k, p):
            raise RuntimeError('Output ' + k)
    if not u.AshenMaterialLibrary.ensure_nanite_usage(mat):
        raise RuntimeError('Nanite usage')
    save(mat)
    return mat


def textures(mat):
    if isinstance(mat, u.Material):
        return list(edit.get_used_textures(mat))
    found = (edit.get_material_instance_texture_parameter_value(mat, k) for k in edit.get_texture_parameter_names(mat))
    return [t for t in found if t]


def picture(slot, old):
    """(texture, tint, normal map or None) of the old rock: the shared library knows, or its material."""
    row = shared.get(slot)
    if row and 'D' in row['textures']:
        n = row['textures'].get('N')
        return load('/Game/SharedTex/' + row['textures']['D']), row['tint'], n and load('/Game/SharedTex/' + n)
    for path in old:
        if not lib.does_asset_exist(path):
            continue
        mesh = lib.load_asset(path)
        for m in mesh.get_editor_property('static_materials'):
            if str(m.material_slot_name) != slot or not m.material_interface:
                continue
            used = textures(m.material_interface)
            normal = next((t for t in used if t.get_editor_property('compression_settings') == u.TextureCompressionSettings.TC_NORMALMAP
                           and t.get_name() != 'DefaultNormal'), None)
            colour = [t for t in used if t.get_editor_property('srgb')]
            colour.sort(key=lambda t: not re.search(r'_D(A)?$|_D_|basecolor|albedo', t.get_name(), re.I))
            if colour:
                return colour[0], [1, 1, 1], normal
    raise RuntimeError('No picture for ' + slot)


def material(slot, old, parent):
    name = 'MI_NR_' + re.sub(r'\W', '_', slot)
    path = ROOT + '/' + name
    if name in made:
        return made[name]
    inst = load(path) if lib.does_asset_exist(path) else tools.create_asset(
        name, ROOT, u.MaterialInstanceConstant, u.MaterialInstanceConstantFactoryNew())
    edit.set_material_instance_parent(inst, parent)
    texture, tint, normal = picture(slot, old)
    edit.set_material_instance_texture_parameter_value(inst, 'D', texture)
    if normal:
        edit.set_material_instance_texture_parameter_value(inst, 'N', normal)
    edit.set_material_instance_vector_parameter_value(inst, 'Tint', u.LinearColor(*tint, 1))
    say('material', name, texture.get_name(), normal.get_name() if normal else 'NO NORMAL MAP')
    for key, value in looks.get(slot, {}).items():
        edit.set_material_instance_scalar_parameter_value(inst, key, float(value))
    save(inst)
    made[name] = inst
    return inst


def install(row, parent):
    name = row['mesh']
    file = data / (name + '.glb')
    path = ROOT + '/' + name
    sign = hashlib.sha1(file.read_bytes()).hexdigest()
    if state.get(name) == sign and lib.does_asset_exist(path):
        for slot in row['slots']:
            material(slot, row['old'], parent)
        return False
    task = u.AssetImportTask()
    task.filename = str(file)
    task.destination_path = ROOT + '/_Import/' + name
    task.automated = task.replace_existing = True
    task.save = False
    tools.import_asset_tasks([task])
    mesh, = [o for o in task.get_objects() if isinstance(o, u.StaticMesh)]
    for i, m in enumerate(mesh.get_editor_property('static_materials')):
        mesh.set_material(i, material(str(m.material_slot_name), row['old'], parent))
    s = editor.get_nanite_settings(mesh)
    s.enabled = True
    s.fallback_target = u.NaniteFallbackTarget.PERCENT_TRIANGLES
    s.fallback_percent_triangles = .03
    editor.set_nanite_settings(mesh, s, True)
    if not editor.get_nanite_settings(mesh).enabled:
        raise RuntimeError('Nanite disabled ' + name)
    if lib.does_asset_exist(path) and not lib.delete_asset(path):
        raise RuntimeError('Cannot replace ' + path)
    if not lib.rename_loaded_asset(mesh, path):
        raise RuntimeError('Cannot rename ' + path)
    save(mesh)
    state[name] = sign
    (data / 'imported.json').write_text(json.dumps(state, indent=1, sort_keys=True))
    size = Path(u.Paths.convert_relative_path_to_full(u.Paths.project_content_dir())) / 'NewRocks' / (name + '.uasset')
    say('mesh', name, 'triangles', row['triangles'], 'fallback', mesh.get_num_triangles(0), 'mb %.2f' % (size.stat().st_size / 1e6))
    return True


try:
    shared = json.loads((base / 'SharedMeta/materials.json').read_text())['assets']
    rules = json.loads((base.parent / 'Tools/new_rocks.json').read_text())
    looks = rules.get('looks', {})
    report = json.loads((data / 'report.json').read_text())
    state = json.loads((data / 'imported.json').read_text()) if (data / 'imported.json').is_file() else {}
    made = {}
    parent = master((base.parent / 'Tools/new_rocks.ush').read_text())
    rows = [r for r in report.values() if r['ok']]
    new = sum(install(r, parent) for r in rows)
    if lib.does_directory_exist(ROOT + '/_Import'):
        lib.delete_directory(ROOT + '/_Import')
    say('READY meshes', len(rows), 'new', new, 'materials', len(made))
except Exception:
    say('ERROR', traceback.format_exc())
    raise
