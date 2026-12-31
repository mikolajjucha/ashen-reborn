"""Create /Game/L00Bones2 from Private/L00Bones2 (Tools/l00_bones.sh).

The imported L00Materials assets are only read.
"""
import json
import os
import traceback
from pathlib import Path

import unreal as u

base = Path(os.environ['RB_BASE']) / 'L00Bones2'
out = Path(os.environ['RB_OUT'])
if Path(u.Paths.convert_relative_path_to_full(u.Paths.project_dir())).resolve() != Path(__file__).resolve().parents[2]:
    raise RuntimeError('wrong project')

ROOT = '/Game/L00Bones2'
STONE = '/Game/L00Materials/L00Stone/L00Stone/'
DETAIL = '/Game/L00Materials/Details/Details/'
tools = u.AssetToolsHelpers.get_asset_tools()
edit = u.MaterialEditingLibrary
lib = u.EditorAssetLibrary
editor = u.get_editor_subsystem(u.StaticMeshEditorSubsystem)
KIND = u.MaterialSamplerType

# The mesh carries the large shape, so the picture's own normal is softened.
# Bone share decides the mix: a bone at the edge of a pile is whole or absent,
# as in the exported heights (Tools/l00_bones.py, blend()).
TERRAIN = r'''
float w = VC.a;
w = saturate(w + 3.2 * (H.a - 0.3) * w * (1 - w));
float occ = lerp(1.0, H.g, w);
float3 n = lerp(NA, NB * float3(0.9, 0.9, 1), w);
OutNormal = normalize(n);
OutRough = lerp(0.92, H.b, w);
OutAO = occ * VC.r;
return lerp(DA, DB, w) * lerp(0.66, 1.12, occ) * lerp(0.45, 1.0, VC.r);
'''
SOLID = r'''
OutNormal = normalize(NA * float3(1.15, 1.15, 1));
OutRough = H.b;
OutAO = H.g;
return DA * lerp(0.62, 1.16, H.g);
'''
LOOSE = r'''
OutNormal = NA;
OutRough = 0.86;
OutAO = 1;
return DA * Tint;
'''


def say(*args):
    msg = ' '.join(map(str, args))
    u.log('L00Bones ' + msg)
    with (out / 'report').open('a') as f:
        print(msg, file=f)


def load(path, kind):
    a = lib.load_asset(path)
    if not isinstance(a, kind):
        raise RuntimeError('Missing ' + path)
    return a


def save(asset):
    if not lib.save_loaded_asset(asset, False):
        raise RuntimeError('Could not save ' + asset.get_path_name())


def run_import(path, folder):
    task = u.AssetImportTask()
    task.filename = str(path)
    task.destination_path = folder
    task.automated = True
    task.replace_existing = True
    task.save = False
    tools.import_asset_tasks([task])
    return list(task.get_objects())


def mask(name):
    run_import(base / 'masks' / (name + '_H.png'), ROOT + '/Textures')
    t = load(ROOT + '/Textures/' + name + '_H', u.Texture2D)
    t.set_editor_property('srgb', False)
    t.set_editor_property('compression_settings', u.TextureCompressionSettings.TC_MASKS)
    save(t)
    return t


def fine(name, kind):
    """The finer picture baked by Tools/l00_bones.py (detail())."""
    run_import(base / 'tex' / (name + '_' + kind + '.png'), ROOT + '/Textures')
    t = load(ROOT + '/Textures/' + name + '_' + kind, u.Texture2D)
    if kind == 'N':
        t.set_editor_property('srgb', False)
        t.set_editor_property('compression_settings', u.TextureCompressionSettings.TC_NORMALMAP)
        t.set_editor_property('flip_green_channel', False)
    save(t)
    return t


def material(name, code, textures, colour=False, tint=None, instanced=False):
    m = tools.create_asset(name, ROOT + '/Materials', u.Material, u.MaterialFactoryNew())
    m.set_editor_property('two_sided', True)

    def node(cls, y, **props):
        n = edit.create_material_expression(m, cls, -900, y)
        for key, value in props.items():
            n.set_editor_property(key, value)
        return n

    pins = []
    for i, (key, tex) in enumerate(textures):
        kind = {'D': KIND.SAMPLERTYPE_COLOR, 'N': KIND.SAMPLERTYPE_NORMAL, 'H': KIND.SAMPLERTYPE_MASKS}[key[0]]
        pins.append((key, node(u.MaterialExpressionTextureSample, i * 220, texture=tex, sampler_type=kind),
                     'RGBA' if key == 'H' else 'RGB'))
    if colour:
        vc = node(u.MaterialExpressionVertexColor, 1200)
        both = edit.create_material_expression(m, u.MaterialExpressionAppendVector, -600, 1200)
        # Vertex colour gives RGB and A apart.
        if not (edit.connect_material_expressions(vc, '', both, 'A') and
                edit.connect_material_expressions(vc, 'A', both, 'B')):
            raise RuntimeError('Could not wire vertex colour')
        pins.append(('VC', both, ''))
    if tint:
        pins.append(('Tint', node(u.MaterialExpressionConstant3Vector, 1300, constant=u.LinearColor(*tint, 1)), ''))
    c = edit.create_material_expression(m, u.MaterialExpressionCustom, -300, 0)
    c.set_editor_property('code', code)
    c.set_editor_property('output_type', u.CustomMaterialOutputType.CMOT_FLOAT3)
    rows = []
    for key, _, _ in pins:
        p = u.CustomInput()
        p.set_editor_property('input_name', key)
        rows.append(p)
    c.set_editor_property('inputs', rows)
    extra = []
    for key, size in (('OutRough', 1), ('OutNormal', 3), ('OutAO', 1)):
        o = u.CustomOutput()
        o.set_editor_property('output_name', key)
        o.set_editor_property('output_type', getattr(u.CustomMaterialOutputType, 'CMOT_FLOAT%d' % size))
        extra.append(o)
    c.set_editor_property('additional_outputs', extra)
    for key, n, pin in pins:
        if not edit.connect_material_expressions(n, pin, c, key):
            raise RuntimeError('Could not wire ' + key)
    P = u.MaterialProperty
    for pin, target in (('', P.MP_BASE_COLOR), ('OutRough', P.MP_ROUGHNESS), ('OutNormal', P.MP_NORMAL),
                        ('OutAO', P.MP_AMBIENT_OCCLUSION)):
        if not edit.connect_material_property(c, pin, target):
            raise RuntimeError('Could not wire output ' + pin)
    # Dry bone and soil: almost no highlight, or wet-looking streaks appear.
    spec = edit.create_material_expression(m, u.MaterialExpressionConstant, -300, 400)
    spec.set_editor_property('r', .16)
    if not edit.connect_material_property(spec, '', P.MP_SPECULAR):
        raise RuntimeError('Could not wire specular')
    if not u.AshenMaterialLibrary.ensure_nanite_usage(m):
        raise RuntimeError('Could not set Nanite usage ' + name)
    if instanced:
        m.set_editor_property('used_with_instanced_static_meshes', True)
    save(m)
    return m


def nanite(mesh):
    s = editor.get_nanite_settings(mesh)
    s.enabled = True
    # Lumen, collision and distance fields use the fallback: keep it small.
    s.fallback_target = u.NaniteFallbackTarget.PERCENT_TRIANGLES
    s.fallback_percent_triangles = .03 if mesh.get_num_triangles(0) > 20000 else .3
    editor.set_nanite_settings(mesh, s, True)
    if not editor.get_nanite_settings(mesh).enabled:
        raise RuntimeError('Nanite disabled ' + mesh.get_name())


def slots(mesh):
    return [str(m.material_slot_name) for m in mesh.get_editor_property('static_materials')]


try:
    (base / 'ready.json').unlink(missing_ok=True)
    spec = json.loads((base / 'spec.json').read_text())
    if lib.does_directory_exist(ROOT) and not lib.delete_directory(ROOT):
        raise RuntimeError('Could not clear ' + ROOT)
    tex = lambda path: load(path, u.Texture2D)
    made = {}
    ground = mask('Terrain')
    for name in spec['terrain']:
        made['M_' + name] = material('M_' + name + '_Blend', TERRAIN, [
            ('DA', tex(STONE + 'Textures/' + name + '_D')), ('NA', tex(STONE + 'Textures/' + name + '_N')),
            ('DB', fine(name, 'D')), ('NB', fine(name, 'N')), ('H', ground)], colour=True)
    for name, folder, m in [(spec['pile'], STONE, 'Pile')] + [(n, DETAIL, n) for n in spec['models']]:
        made['M_' + name] = material('M_' + name, SOLID, [
            ('DA', fine(name, 'D')), ('NA', fine(name, 'N')),
            ('H', mask(m))])
    # Takes the flat bone slots out of the world sectors.
    hide = tools.create_asset('M_Hide', ROOT + '/Materials', u.Material, u.MaterialFactoryNew())
    hide.set_editor_property('blend_mode', u.BlendMode.BLEND_MASKED)
    zero = edit.create_material_expression(hide, u.MaterialExpressionConstant, -300, 0)
    if not edit.connect_material_property(zero, '', u.MaterialProperty.MP_OPACITY_MASK) or \
            not u.AshenMaterialLibrary.ensure_nanite_usage(hide):
        raise RuntimeError('Could not make M_Hide')
    save(hide)
    say('materials', len(made))
    total = 0
    # Loose bones first: they are small and fail early.
    objects = run_import(base / 'Loose.glb', ROOT + '/_Loose')
    pick = lambda end: next(o for o in objects if isinstance(o, u.Texture2D) and o.get_name().endswith(end))
    bone = material('M_LooseBone', LOOSE, [('DA', pick('_D')), ('NA', pick('_N'))], tint=(1.8, 1.7, 1.55), instanced=True)
    for t in (pick('_D'), pick('_N')):
        save(t)
    for mesh in [o for o in objects if isinstance(o, u.StaticMesh)]:
        mesh.set_material(0, bone)
        nanite(mesh)
        name = mesh.get_name()
        if not lib.rename_loaded_asset(mesh, ROOT + '/' + name):
            raise RuntimeError('Could not rename ' + name)
        save(mesh)
        say('loose', name)
    objects = [o for o in run_import(base / 'Meshes.glb', ROOT + '/_Import') if isinstance(o, u.StaticMesh)]
    names = {'Sector000': 'L00Stone'}
    if sorted(names.get(o.get_name(), o.get_name()) for o in objects) != sorted(spec['meshes']):
        raise RuntimeError('Imported meshes differ from spec.json')
    for mesh in objects:
        name = mesh.get_name()
        for i, key in enumerate(slots(mesh)):
            mesh.set_material(i, made[key])
        nanite(mesh)
        if not lib.rename_loaded_asset(mesh, ROOT + '/' + name):
            raise RuntimeError('Could not rename ' + name)
        save(mesh)
        low, high = u.AshenMaterialLibrary.get_vertex_alpha_range(mesh)
        say('mesh', name, round(low, 2), round(high, 2))
        total += 1
    (base / 'ready.json').write_text(json.dumps(dict(meshes=total)))
    say('READY', total)
except Exception:
    say(traceback.format_exc())
    raise
