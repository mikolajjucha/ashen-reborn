"""Create /Game/L00PropTex: larger textures and child instances of the prop
materials. Parents keep every setting; only their textures are overridden.
The game swaps slots by the parent's path (AshenPropTex.h).
"""
import json
import os
import traceback
from pathlib import Path

import unreal as u

base = Path(os.environ['RB_BASE']) / 'L00PropTex'
out = Path(os.environ['RB_OUT'])
if Path(u.Paths.convert_relative_path_to_full(u.Paths.project_dir())).resolve() != Path(__file__).resolve().parents[2]:
    raise RuntimeError('wrong project')

ROOT = '/Game/L00PropTex'
tools = u.AssetToolsHelpers.get_asset_tools()
edit = u.MaterialEditingLibrary
lib = u.EditorAssetLibrary


def say(*args):
    msg = ' '.join(map(str, args))
    u.log('L00PropTex ' + msg)
    with (out / 'report').open('a') as f:
        print(msg, file=f)


def texture(name, like):
    task = u.AssetImportTask()
    task.filename = str(base / (name + '.png'))
    task.destination_path = ROOT + '/Textures'
    task.destination_name = name
    task.automated = True
    task.replace_existing = True
    task.save = False
    tools.import_asset_tasks([task])
    t = lib.load_asset(ROOT + '/Textures/' + name)
    if not isinstance(t, u.Texture2D):
        raise RuntimeError('Missing texture ' + name)
    for key in ('srgb', 'compression_settings', 'flip_green_channel', 'lod_group', 'address_x', 'address_y'):
        t.set_editor_property(key, like.get_editor_property(key))
    # DXT1 blocks would undo half of the upscale.
    if name.endswith('_D'):
        t.set_editor_property('compression_settings', u.TextureCompressionSettings.TC_BC7)
    if not lib.save_loaded_asset(t, False):
        raise RuntimeError('Could not save ' + name)
    return t


try:
    rows = json.loads((base / 'spec.json').read_text())
    done = 0
    for row in rows:
        parent = lib.load_asset(row['parent'])
        if not parent:
            say('skip, no parent', row['parent'])
            continue
        inst = tools.create_asset(row['key'], ROOT + '/Instances', u.MaterialInstanceConstant,
                                  u.MaterialInstanceConstantFactoryNew())
        edit.set_material_instance_parent(inst, parent)
        used, made = [], {}
        for name in edit.get_texture_parameter_names(parent):
            if isinstance(parent, u.MaterialInstanceConstant):
                old = edit.get_material_instance_texture_parameter_value(parent, name)
            else:
                old = edit.get_material_default_texture_parameter_value(parent, name)
            if not old:
                continue
            for suffix in row['maps']:
                if old.get_name().endswith('_' + suffix):
                    if suffix not in made:
                        made[suffix] = texture(row['key'] + '_' + suffix, old)
                    edit.set_material_instance_texture_parameter_value(inst, name, made[suffix])
                    used.append('%s=%s' % (name, suffix))
        say(row['key'], used)
        if set(made) != set(row['maps']):
            raise RuntimeError('Maps not matched: ' + row['key'])
        if not lib.save_loaded_asset(inst, False):
            raise RuntimeError('Could not save ' + row['key'])
        done += 1
    say('READY', done)
except Exception:
    say(traceback.format_exc())
    raise
