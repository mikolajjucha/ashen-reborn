"""Install only selected Nanite meshes. Reuse the original L00 material assets."""
import json
import os
from pathlib import Path
import unreal as u

src = Path(os.environ['RB_BASE']) / 'L00Refine'
project = Path(u.Paths.convert_relative_path_to_full(u.Paths.project_dir())).resolve()
if project != Path(os.environ['ASHEN_PROJECT']).resolve().parent:
    raise RuntimeError('wrong project')

lib = u.EditorAssetLibrary
tools = u.AssetToolsHelpers.get_asset_tools()
editor = u.get_editor_subsystem(u.StaticMeshEditorSubsystem)
folder = '/Game/L00Refine/'
original = '/Game/L00Materials/L00Stone/L00Stone/StaticMeshes/'


def slots(mesh):
    return [str(m.material_slot_name) for m in mesh.get_editor_property('static_materials')]


def install(name):
    if name != 'L00Stone' and not (name.startswith('Sector') and name[6:].isdigit()):
        raise ValueError(name)
    base = lib.load_asset(original + name)
    if not isinstance(base, u.StaticMesh):
        raise RuntimeError('Missing base mesh ' + name)
    task = u.AssetImportTask()
    task.filename = str(src / (name + '.glb'))
    task.destination_path = folder + '_Import/' + name
    task.automated = True
    task.replace_existing = True
    task.save = False
    tools.import_asset_tasks([task])
    mesh, = [obj for obj in task.get_objects() if isinstance(obj, u.StaticMesh)]
    if slots(mesh) != slots(base):
        raise RuntimeError(f'{name} slots {slots(mesh)} != {slots(base)}')
    mesh.set_editor_property('static_materials', base.get_editor_property('static_materials'))
    settings = editor.get_nanite_settings(mesh)
    settings.enabled = True
    editor.set_nanite_settings(mesh, settings, True)
    if not editor.get_nanite_settings(mesh).enabled:
        raise RuntimeError('Nanite disabled ' + name)
    path = folder + name
    if lib.does_asset_exist(path) and not lib.delete_asset(path):
        raise RuntimeError('Cannot replace ' + path)
    if not lib.rename_loaded_asset(mesh, path) or not lib.save_loaded_asset(mesh, False):
        raise RuntimeError('Cannot save ' + path)
    u.log(f'Refine saved {path} slots={len(slots(mesh))} Nanite=1')


names = json.loads((src / 'selection.json').read_text())
for name in names:
    install(name)
(Path(os.environ['RB_OUT']) / 'ready.json').write_text(json.dumps(names))
