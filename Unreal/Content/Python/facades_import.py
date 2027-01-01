"""Create /Game/<Tag>Facades from Private/<Tag>Facades (Tools/facades.sh), many maps
in one editor run (RB_TAGS="L01 L05A ...").

The materials are those of the sector each mesh replaces (<Tag>Materials, or
<Tag>Walls for the W_ ones); nothing else is created or changed. Nanite, no
lightmap UVs, no collision. A mesh whose .glb is the one already imported is
skipped, so a stopped run goes on where it was (marks: <Tag>Facades/marks.json).
"""
import hashlib
import json
import os
import traceback
from pathlib import Path

import unreal as u

base = Path(os.environ['RB_BASE'])
out = Path(os.environ['RB_OUT'])
project = Path(u.Paths.convert_relative_path_to_full(u.Paths.project_dir())).resolve()
if project != Path(__file__).resolve().parents[2]:
    raise RuntimeError('wrong project')
tools = u.AssetToolsHelpers.get_asset_tools()
lib = u.EditorAssetLibrary
editor = u.get_editor_subsystem(u.StaticMeshEditorSubsystem)


def say(*args):
    msg = ' '.join(map(str, args))
    u.log('Facades ' + msg)
    with (out / 'report').open('a') as f:
        print(msg, file=f)


def slots(tag, name):
    """Slot name -> material of the meshes this one stands in for."""
    known = {}
    for path in ('/Game/%sMaterials/%sStone/%sStone/StaticMeshes/%s' % (tag, tag, tag, name),
                 '/Game/%sMaterials/%sStone/%sStone/%s' % (tag, tag, tag, name),
                 '/Game/%sWalls/%s' % (tag, name)):
        if lib.does_asset_exist(path):
            mesh = lib.load_asset(path)
            for m in mesh.get_editor_property('static_materials'):
                if m.material_interface:
                    known[str(m.material_slot_name)] = known[m.material_interface.get_name()] = m.material_interface
    if not known:
        raise RuntimeError('Missing base mesh ' + name)
    return known


def install(tag, names):
    """One batch. Each step is done for all meshes before the next one, because the
    editor builds them side by side and only waits when a mesh is touched again."""
    root = '/Game/%sFacades' % tag
    tasks = []
    for name in names:
        task = u.AssetImportTask()
        task.filename = str(base / (tag + 'Facades') / (name + '.glb'))
        task.destination_path = root + '/_Import/' + name
        task.automated = True
        task.replace_existing = True
        task.save = False
        tasks.append(task)
    tools.import_asset_tasks(tasks)
    made = {}
    for name, task in zip(names, tasks):
        mesh, = [o for o in task.get_objects() if isinstance(o, u.StaticMesh)]
        known = slots(tag, name)
        s = editor.get_nanite_settings(mesh)
        s.enabled = True
        s.fallback_target = u.NaniteFallbackTarget.PERCENT_TRIANGLES
        s.fallback_percent_triangles = .1
        editor.set_nanite_settings(mesh, s, False)
        rows = list(mesh.get_editor_property('static_materials'))
        for row in rows:
            row.material_interface = known[str(row.material_slot_name)]
        mesh.set_editor_property('static_materials', rows)
        made[name] = mesh
    for name, mesh in made.items():
        b = editor.get_lod_build_settings(mesh, 0)
        b.generate_lightmap_u_vs = False
        editor.set_lod_build_settings(mesh, 0, b)
    for name, mesh in made.items():
        for i, row in enumerate(mesh.get_editor_property('static_materials')):
            if mesh.get_material(i) is None or str(row.material_slot_name) not in slots(tag, name):
                raise RuntimeError('Slot without a material: %s %s' % (name, row.material_slot_name))
        if not editor.get_nanite_settings(mesh).enabled:
            raise RuntimeError('No Nanite: ' + name)
        path = root + '/' + name
        if lib.does_asset_exist(path) and not lib.delete_asset(path):
            raise RuntimeError('Cannot replace ' + path)
        if not lib.rename_loaded_asset(mesh, path):
            raise RuntimeError('Cannot rename ' + path)
        if not lib.save_loaded_asset(mesh, False):
            raise RuntimeError('Could not save ' + path)


try:
    for tag in os.environ['RB_TAGS'].split():
        folder = project / 'Content' / (tag + 'Facades')
        spec = json.loads((base / (tag + 'Facades') / 'spec.json').read_text())['sectors']
        marks_file = folder / 'marks.json'
        marks = json.loads(marks_file.read_text()) if marks_file.is_file() else {}
        mark = {n: hashlib.sha1((base / (tag + 'Facades') / (n + '.glb')).read_bytes()).hexdigest() for n in spec}
        todo = [n for n in spec if marks.get(n) != mark[n] or not (folder / (n + '.uasset')).is_file()]
        only = os.environ.get('RB_FACADES_SECTORS', '').split()     # a trial on a few meshes
        todo = [n for n in todo if not only or n in only]
        for i in range(0, len(todo), 12):
            names = todo[i:i + 12]
            install(tag, names)
            marks.update({n: mark[n] for n in names})
            marks_file.write_text(json.dumps(marks, indent=1))
            say('mesh', tag, 'batch', i // 12, len(names))
            u.SystemLibrary.collect_garbage()
        for name in [n for n in marks if n not in spec]:
            lib.delete_asset('/Game/%sFacades/%s' % (tag, name))
            del marks[name]
            marks_file.write_text(json.dumps(marks, indent=1))
        lib.delete_directory('/Game/%sFacades/_Import' % tag)
        u.SystemLibrary.collect_garbage()
        say('DONE', tag, 'sectors', len(spec), 'new', len(todo))
    say('READY')
except Exception:
    say(traceback.format_exc())
    raise
