"""Create /Game/<Tag>Walls from Private/<Tag>Walls (Tools/map_walls.sh).

Whole sectors that take the place of the <Tag>Materials ones; those and
<Tag>Look are only read. Every mesh is set up before its single build: Nanite,
no lightmap UVs, no collision. RB_WALLS_ONLY="L01_A_Sector050 ..." replaces
just those meshes.
"""
import json
import os
import traceback
from pathlib import Path

import unreal as u

tag = os.environ.get('RB_TAG', 'L01')
base = Path(os.environ['RB_BASE']) / (tag + 'Walls')
out = Path(os.environ['RB_OUT'])
if Path(u.Paths.convert_relative_path_to_full(u.Paths.project_dir())).resolve() != Path(__file__).resolve().parents[2]:
    raise RuntimeError('wrong project')

ROOT = '/Game/%sWalls' % tag
ORIGINAL = '/Game/%sMaterials/%sStone/%sStone/StaticMeshes/' % (tag, tag, tag)
tools = u.AssetToolsHelpers.get_asset_tools()
edit = u.MaterialEditingLibrary
lib = u.EditorAssetLibrary
editor = u.get_editor_subsystem(u.StaticMeshEditorSubsystem)


def say(*args):
    msg = ' '.join(map(str, args))
    u.log(tag + 'Walls ' + msg)
    with (out / 'report').open('a') as f:
        print(msg, file=f)


def save(asset):
    if not lib.save_loaded_asset(asset, False):
        raise RuntimeError('Could not save ' + asset.get_path_name())


def stone(name):
    """W_x: the look of M_x with half its parallax: the mesh has the large shapes,
    the picture keeps the fine carving."""
    path = ROOT + '/Materials/' + name
    if lib.does_asset_exist(path):
        return lib.load_asset(path)
    old = '/Game/%sLook/Instances/M_%s' % (tag, name[2:])
    if not lib.does_asset_exist(old):
        raise RuntimeError('Missing ' + old)
    inst = lib.duplicate_asset(old, path)
    deep = edit.get_material_instance_scalar_parameter_value(inst, 'Depth')
    edit.set_material_instance_scalar_parameter_value(inst, 'Depth', deep * .5)
    save(inst)
    return inst


def install(name):
    old = lib.load_asset(ORIGINAL + name)
    if not isinstance(old, u.StaticMesh):
        raise RuntimeError('Missing base mesh ' + name)
    known = {}
    for m in old.get_editor_property('static_materials'):
        known[str(m.material_slot_name)] = known[m.material_interface.get_name()] = m.material_interface
    task = u.AssetImportTask()
    task.filename = str(base / (name + '.glb'))
    task.destination_path = ROOT + '/_Import/' + name
    task.automated = True
    task.replace_existing = True
    task.save = False
    tools.import_asset_tasks([task])
    mesh, = [o for o in task.get_objects() if isinstance(o, u.StaticMesh)]
    for i, slot in enumerate(mesh.get_editor_property('static_materials')):
        key = str(slot.material_slot_name)
        mesh.set_material(i, stone(key) if key.startswith('W_') else known[key])
    b = editor.get_lod_build_settings(mesh, 0)
    b.generate_lightmap_u_vs = False
    editor.set_lod_build_settings(mesh, 0, b)
    s = editor.get_nanite_settings(mesh)
    s.enabled = True
    s.fallback_target = u.NaniteFallbackTarget.PERCENT_TRIANGLES
    s.fallback_percent_triangles = .03
    editor.set_nanite_settings(mesh, s, True)
    path = ROOT + '/' + name
    if lib.does_asset_exist(path) and not lib.delete_asset(path):
        raise RuntimeError('Cannot replace ' + path)
    if not lib.rename_loaded_asset(mesh, path):
        raise RuntimeError('Cannot rename ' + path)
    save(mesh)
    say('mesh', name, 'fallback', mesh.get_num_triangles(0))


try:
    spec = json.loads((base / 'spec.json').read_text())
    only = os.environ.get('RB_WALLS_ONLY', '').split()
    names = [n for n in spec if not only or n in only]
    for name in names:
        install(name)
    lib.delete_directory(ROOT + '/_Import')
    say('READY', len(names))
except Exception:
    say(traceback.format_exc())
    raise
