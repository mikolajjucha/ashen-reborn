"""Reimport geometry into existing packages, leaving material bindings intact."""
import hashlib
import json
import os
from pathlib import Path
import time
import traceback

import unreal as u

root = Path(__file__).resolve().parents[1]
if Path(u.Paths.convert_relative_path_to_full(u.Paths.project_dir())).resolve() != root/'Unreal':
    raise RuntimeError('Wrong UE project')
out = Path(os.environ["RB_OUT"])
work = Path(os.environ["RB_GRID_WORK"])
assets = u.EditorAssetLibrary
editor = u.get_editor_subsystem(u.StaticMeshEditorSubsystem)


def report(line):
    print(line, flush=True)
    with (out/"report").open("a") as f:
        print(line, file=f)


def state(mesh):
    slots = [(str(m.material_slot_name), m.material_interface.get_path_name() if m.material_interface else '')
             for m in mesh.get_editor_property('static_materials')]
    return (slots, editor.get_nanite_settings(mesh).enabled, u.AshenMaterialLibrary.get_vertex_alpha_range(mesh))


def run():
    failed = []
    for name in os.environ["RB_GRID_MAPS"].split():
        d = work/name
        jobs = json.loads((d/'jobs.json').read_text())
        for i,j in enumerate(jobs):
            if os.environ.get('RB_GRID_BASE') and 'Materials/' not in j['asset']:
                continue
            if os.environ.get('RB_GRID_KIND') and j['mode']!=int(os.environ['RB_GRID_KIND']):
                continue
            path = j['asset']
            data = d/j['file']
            stamp = hashlib.sha256(data.read_bytes()).hexdigest()
            mark = d/(j['file']+'.done')
            if mark.exists() and mark.read_text() == stamp and (
                    j['mode']!=1 or (d/(j['file']+'.ue')).exists()):
                continue
            start = time.monotonic()
            mesh = assets.load_asset(path)
            if not isinstance(mesh,u.StaticMesh):
                raise RuntimeError(path)
            before = state(mesh)
            n = u.AshenTerrainImport.import_grid(mesh,str(data))
            if os.environ.get('RB_GRID_BASE') and n!=0:
                raise RuntimeError(f'LOD0 audit {path} unexpected changes {n}')
            if n<0:
                failed.append(path)
                report(f'FAIL {path} {n}/{j["count"]}')
                continue
            if state(mesh) != before:
                raise RuntimeError('Slots, Nanite or vertex alpha changed '+path)
            if n and not assets.save_loaded_asset(mesh,False):
                raise RuntimeError('Save '+path)
            report(f'OK {path} changed={n} slots={len(before[0])} nanite={before[1]} alpha={before[2]} seconds={time.monotonic()-start:.3f}')
            mark.write_text(stamp)
            if (i+1)%12 == 0:
                u.SystemLibrary.collect_garbage()
        u.SystemLibrary.collect_garbage()
    if failed:
        raise RuntimeError(f'{len(failed)} incomplete assets')
    report('READY')


try:
    run()
except Exception:
    report(traceback.format_exc())
    raise
