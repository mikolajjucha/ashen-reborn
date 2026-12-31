"""Create /Game/L00Walls from Private/L00Walls (Tools/l00_walls.sh).

Whole sectors with real stone relief; the imported L00Materials and L00Look
assets are only read. RB_WALLS_ONLY="Sector003 ..." replaces just those meshes.
"""
import json
import os
import traceback
from pathlib import Path

import unreal as u

base = Path(os.environ['RB_BASE']) / 'L00Walls'
out = Path(os.environ['RB_OUT'])
if Path(u.Paths.convert_relative_path_to_full(u.Paths.project_dir())).resolve() != Path(__file__).resolve().parents[2]:
    raise RuntimeError('wrong project')

ROOT = '/Game/L00Walls'
ORIGINAL = '/Game/L00Materials/L00Stone/L00Stone/StaticMeshes/'
KEEP = ('bones', 'metal', 'wood', 'frieze', 'ornament', 'relief', 'water', 'spider', 'coffin', 'parquet',
        'border', 'templearch', 'intwall', 'pillar', 'flashback', 'stonesquare', 'templeceiling', 'blend')
tools = u.AssetToolsHelpers.get_asset_tools()
edit = u.MaterialEditingLibrary
lib = u.EditorAssetLibrary
editor = u.get_editor_subsystem(u.StaticMeshEditorSubsystem)


def say(*args):
    msg = ' '.join(map(str, args))
    u.log('L00Walls ' + msg)
    with (out / 'report').open('a') as f:
        print(msg, file=f)


def save(asset):
    if not lib.save_loaded_asset(asset, False):
        raise RuntimeError('Could not save ' + asset.get_path_name())


def master():
    """The L00Look stone, times the dirt and wear kept in the vertex colour."""
    path = ROOT + '/M_L00Walls'
    if lib.does_asset_exist(path):
        return lib.load_asset(path)
    m = lib.duplicate_asset('/Game/L00Look/M_L00Look', path)
    P = u.MaterialProperty
    colour = edit.get_material_property_input_node(m, P.MP_BASE_COLOR)
    vc = edit.create_material_expression(m, u.MaterialExpressionVertexColor, -300, 700)
    gain = edit.create_material_expression(m, u.MaterialExpressionMultiply, 0, 700)
    gain.set_editor_property('const_b', 1.25)
    tint = edit.create_material_expression(m, u.MaterialExpressionMultiply, 200, 0)
    ok = edit.connect_material_expressions(vc, 'R', gain, 'A') and \
        edit.connect_material_expressions(colour, '', tint, 'A') and \
        edit.connect_material_expressions(gain, '', tint, 'B') and \
        edit.connect_material_property(tint, '', P.MP_BASE_COLOR)
    if not ok or not u.AshenMaterialLibrary.ensure_nanite_usage(m):
        raise RuntimeError('Could not make M_L00Walls')
    save(m)
    return m


def stone(name, parent):
    """W_ keeps the game's own swap by name (AshenLookMats.h) away from it."""
    path = ROOT + '/Materials/W_' + name[2:]
    if lib.does_asset_exist(path):
        return lib.load_asset(path)
    old = '/Game/L00Look/Instances/' + name
    if not lib.does_asset_exist(old):
        return None
    inst = lib.duplicate_asset(old, path)
    edit.set_material_instance_parent(inst, parent)
    # The mesh now carries the joints; the picture's normal only adds grain.
    value = edit.get_material_instance_scalar_parameter_value(inst, 'Strength')
    edit.set_material_instance_scalar_parameter_value(inst, 'Strength', value * .75)
    save(inst)
    return inst


def slots(mesh):
    return [str(m.material_slot_name) for m in mesh.get_editor_property('static_materials')]


def install(name, parent):
    task = u.AssetImportTask()
    task.filename = str(base / (name + '.glb'))
    task.destination_path = ROOT + '/_Import/' + name
    task.automated = True
    task.replace_existing = True
    task.save = False
    tools.import_asset_tasks([task])
    mesh, = [o for o in task.get_objects() if isinstance(o, u.StaticMesh)]
    old = lib.load_asset(ORIGINAL + name)
    if not isinstance(old, u.StaticMesh):
        raise RuntimeError('Missing base mesh ' + name)
    known = {str(m.material_slot_name): m.material_interface for m in old.get_editor_property('static_materials')}
    for i, key in enumerate(slots(mesh)):
        m = None if any(k in key for k in KEEP) else stone(key, parent)
        mesh.set_material(i, m or known[key])
    s = editor.get_nanite_settings(mesh)
    s.enabled = True
    s.fallback_target = u.NaniteFallbackTarget.PERCENT_TRIANGLES
    s.fallback_percent_triangles = .03
    editor.set_nanite_settings(mesh, s, True)
    if not editor.get_nanite_settings(mesh).enabled:
        raise RuntimeError('Nanite disabled ' + name)
    path = ROOT + '/' + name
    if lib.does_asset_exist(path) and not lib.delete_asset(path):
        raise RuntimeError('Cannot replace ' + path)
    if not lib.rename_loaded_asset(mesh, path):
        raise RuntimeError('Cannot rename ' + path)
    save(mesh)
    say('mesh', name, 'fallback', mesh.get_num_triangles(0))


def overlays():
    """Blood and dirt cut to the new surface, with the materials of L00Extras."""
    task = u.AssetImportTask()
    task.filename = str(base / 'Decals.glb')
    task.destination_path = ROOT + '/_Import/Decals'
    task.automated = True
    task.replace_existing = True
    task.save = False
    tools.import_asset_tasks([task])
    meshes = {o.get_name(): o for o in task.get_objects() if isinstance(o, u.StaticMesh)}
    if sorted(meshes) != sorted(spec['decals']):
        raise RuntimeError('Overlays differ from spec.json: %s' % sorted(meshes))
    for name, mesh in meshes.items():
        old = lib.load_asset('/Game/L00Extras/Extras/StaticMeshes/' + name)
        mesh.set_editor_property('static_materials', old.get_editor_property('static_materials'))
        # Mesh decals cannot be Nanite. Most of them is nearly flat, so few triangles do.
        n = editor.get_nanite_settings(mesh)
        n.enabled = False
        editor.set_nanite_settings(mesh, n, True)
        full = mesh.get_num_triangles(0)
        if full > 20000:
            r = u.StaticMeshReductionOptions()
            r.set_editor_property('auto_compute_lod_screen_size', False)
            r.set_editor_property('reduction_settings', [u.StaticMeshReductionSettings(
                percent_triangles=max(.12, 20000 / full), screen_size=1.)])
            editor.set_lods(mesh, r)
        path = ROOT + '/' + name
        if lib.does_asset_exist(path) and not lib.delete_asset(path):
            raise RuntimeError('Cannot replace ' + path)
        if not lib.rename_loaded_asset(mesh, path):
            raise RuntimeError('Cannot rename ' + path)
        save(mesh)
        say('overlay', name, mesh.get_num_triangles(0))


try:
    spec = json.loads((base / 'spec.json').read_text())
    names = spec['sectors']
    only = os.environ.get('RB_WALLS_ONLY', '').split()
    if not only and lib.does_directory_exist(ROOT) and not lib.delete_directory(ROOT):
        raise RuntimeError('Could not clear ' + ROOT)
    parent = master()
    for name in [n for n in only or names if n != '-']:
        install(name, parent)
    if not only or '-' in only:
        overlays()
    # Leftovers of the importer: unused copies of materials.
    lib.delete_directory(ROOT + '/_Import')
    say('READY', len(only or names))
except Exception:
    say(traceback.format_exc())
    raise
