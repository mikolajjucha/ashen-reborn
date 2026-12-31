import os, json, traceback
from pathlib import Path
import unreal as u

base = Path(os.environ['RB_BASE'])
out = Path(os.environ['RB_OUT'])
if Path(u.Paths.convert_relative_path_to_full(u.Paths.project_dir())).resolve() != Path(__file__).resolve().parents[2]:
    raise RuntimeError('wrong project')

def say(*args):
    msg = ' '.join(map(str, args))
    u.log('L00Materials ' + msg)
    with (out / 'report').open('a') as f:
        print(msg, file=f)

tools = u.AssetToolsHelpers.get_asset_tools()
edit = u.MaterialEditingLibrary

def import_one(path):
    # Reimporting over old assets keeps their material parents and slots, so
    # masked surfaces stay opaque. This folder is a rebuildable cache.
    folder = '/Game/L00Materials/' + path.stem
    if u.EditorAssetLibrary.does_directory_exist(folder) and not u.EditorAssetLibrary.delete_directory(folder):
        raise RuntimeError('Could not clear ' + folder)
    t = u.AssetImportTask()
    t.filename = str(path)
    t.destination_path = '/Game/L00Materials/' + path.stem
    t.automated = True
    t.replace_existing = True
    t.save = True
    tools.import_asset_tasks([t])
    rows = []
    for a in t.get_objects():
        if isinstance(a, u.StaticMesh):
            b = a.get_bounding_box()
            rows.append([a.get_path_name(), [b.min.x, b.min.y, b.min.z],
                         [b.max.x, b.max.y, b.max.z]])
    say('import', path.name, len(rows))
    if not rows:
        raise RuntimeError('No mesh ' + str(path))
    return rows

def fix_nanite_materials(folder):
    lib = u.EditorAssetLibrary
    fixed = 0
    for path in lib.list_assets(folder, recursive=True, include_folder=False):
        if '/Materials/' not in path:
            continue
        m = lib.load_asset(path)
        if not isinstance(m, (u.Material, u.MaterialInstanceConstant)):
            continue
        if not u.AshenMaterialLibrary.ensure_nanite_usage(m):
            raise RuntimeError('Could not set Nanite usage: ' + path)
        if not lib.save_loaded_asset(m, True):
            raise RuntimeError('Could not save material: ' + path)
        fixed += 1
    if not fixed:
        raise RuntimeError('No material assets found under ' + folder)
    say('nanite', folder, fixed)
    return fixed

def sample(material, path, x, y):
    texture = u.EditorAssetLibrary.load_asset(path)
    if not isinstance(texture, u.Texture2D):
        raise RuntimeError('Missing blend texture ' + path)
    node = edit.create_material_expression(material, u.MaterialExpressionTextureSample, x, y)
    node.set_editor_property('texture', texture)
    kinds = u.MaterialSamplerType
    packing = texture.get_editor_property('compression_settings')
    if packing == u.TextureCompressionSettings.TC_NORMALMAP:
        kind = kinds.SAMPLERTYPE_NORMAL
    elif packing == u.TextureCompressionSettings.TC_MASKS:
        kind = kinds.SAMPLERTYPE_MASKS
    elif texture.get_editor_property('srgb'):
        kind = kinds.SAMPLERTYPE_COLOR
    else:
        kind = kinds.SAMPLERTYPE_LINEAR_COLOR
    node.set_editor_property('sampler_type', kind)
    return node

def build_blends(blends):
    """Two-texture terrain materials driven by vertex alpha, as in Source."""
    lib = u.EditorAssetLibrary
    folder = '/Game/L00Materials/L00Stone/L00Stone/'
    built = {}
    for first, second in sorted(blends.items()):
        name = 'M_' + first + '_Blend'
        path = folder + 'Materials/' + name
        material = lib.load_asset(path) if lib.does_asset_exist(path) else \
            tools.create_asset(name, folder + 'Materials', u.Material, u.MaterialFactoryNew())
        edit.delete_all_material_expressions(material)
        material.set_editor_property('two_sided', True)
        weight = edit.create_material_expression(material, u.MaterialExpressionVertexColor, -900, 700)
        props = u.MaterialProperty
        for row, (suffix, outputs) in enumerate((
                ('_D', (('RGB', props.MP_BASE_COLOR),)),
                ('_N', (('RGB', props.MP_NORMAL),)),
                ('_ORM', (('G', props.MP_ROUGHNESS), ('B', props.MP_METALLIC))))):
            a = sample(material, folder + 'Textures/' + first + suffix, -900, row * 220)
            b = sample(material, '/Game/L00Materials/L00Blend/L00Blend/Textures/' + second + suffix,
                       -650, row * 220)
            for column, (output, target) in enumerate(outputs):
                mix = edit.create_material_expression(
                    material, u.MaterialExpressionLinearInterpolate, -300, row * 220 + column * 100)
                if not (edit.connect_material_expressions(a, output, mix, 'A')
                        and edit.connect_material_expressions(b, output, mix, 'B')
                        and edit.connect_material_expressions(weight, 'A', mix, 'Alpha')
                        and edit.connect_material_property(mix, '', target)):
                    raise RuntimeError('Could not wire blend ' + name)
        if not u.AshenMaterialLibrary.ensure_nanite_usage(material):
            raise RuntimeError('Could not set Nanite usage: ' + name)
        # No recompile here: this import runs without a renderer, so the
        # shaders are built when the material is first loaded by the game.
        if not lib.save_loaded_asset(material, False):
            raise RuntimeError('Could not save ' + name)
        built['M_' + first] = material
    slots = 0
    for path in lib.list_assets(folder + 'StaticMeshes', recursive=True, include_folder=False):
        mesh = lib.load_asset(path)
        if not isinstance(mesh, u.StaticMesh):
            continue
        changed = False
        for index, slot in enumerate(mesh.get_editor_property('static_materials')):
            current = slot.get_editor_property('material_interface')
            if current and current.get_name() in built:
                mesh.set_material(index, built[current.get_name()])
                changed = True
                slots += 1
        if changed:
            low, high = u.AshenMaterialLibrary.get_vertex_alpha_range(mesh)
            say('blend', mesh.get_name(), round(low, 3), round(high, 3))
            if not lib.save_loaded_asset(mesh, False):
                raise RuntimeError('Could not save ' + path)
    if blends and not slots:
        raise RuntimeError('No mesh uses a blend material')
    say('blends', len(built), 'slots', slots)

def match_scene_names():
    """The scene knows the first world sector by its file name, L00Stone."""
    lib = u.EditorAssetLibrary
    folder = '/Game/L00Materials/L00Stone/L00Stone/StaticMeshes/'
    if not lib.rename_asset(folder + 'Sector000', folder + 'L00Stone'):
        raise RuntimeError('Could not rename the first sector')
    if not lib.save_asset(folder + 'L00Stone', False):
        raise RuntimeError('Could not save the first sector')
    say('sector', 'Sector000 -> L00Stone')

def expected_names(glb):
    with glb.open('rb') as stream:
        header = stream.read(20)
        doc = json.loads(stream.read(int.from_bytes(header[12:16], 'little')))
    return [n.get('name') for n in doc.get('nodes', []) if n.get('mesh') is not None]

try:
    src = base / 'L00Materials'
    ready = src / 'ready.json'
    ready.unlink(missing_ok=True)
    data = {}
    material_count = 0
    blends = json.loads((src / 'blends.json').read_text())
    for group in ('L00Stone', 'Details', 'Fittings') + (('L00Blend',) if blends else ()):
        glb = src / (group + '.glb')
        expected = expected_names(glb)
        rows = import_one(glb)
        names = [r[0].rsplit('.', 1)[-1] for r in rows]
        if len(names) != len(expected) or set(names) != set(expected):
            raise RuntimeError('Imported mesh names do not match GLB nodes: ' + group)
        material_count += fix_nanite_materials('/Game/L00Materials/' + group)
        data[group] = rows
    build_blends(blends)
    if any('Sector000.' in r[0] for r in data['L00Stone']):
        match_scene_names()
    (out / 'meshes.json').write_text(json.dumps(data))
    # The readiness marker is written atomically, only after every group
    # imported, saved and passed its name and Nanite checks.
    tmp = src / 'ready.json.tmp'
    tmp.write_text(json.dumps(dict(groups=list(data), materials=material_count)))
    tmp.replace(ready)
    say('READY', material_count)
except Exception:
    say(traceback.format_exc())
    raise
