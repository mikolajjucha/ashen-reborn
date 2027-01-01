import os, json, traceback
from pathlib import Path
import unreal as u

base = Path(os.environ['RB_BASE'])
out = Path(os.environ['RB_OUT'])
tag = os.environ.get('RB_TAG', 'L01')  # Tools/maps.py
if Path(u.Paths.convert_relative_path_to_full(u.Paths.project_dir())).resolve() != Path(__file__).resolve().parents[2]:
    raise RuntimeError('wrong project')

def say(*args):
    msg = ' '.join(map(str, args))
    u.log(tag + 'Materials ' + msg)
    with (out / 'report').open('a') as f:
        print(msg, file=f)

tools = u.AssetToolsHelpers.get_asset_tools()
edit = u.MaterialEditingLibrary

def import_one(path):
    folder = f'/Game/{tag}Materials/' + path.stem
    if u.EditorAssetLibrary.does_directory_exist(folder) and not u.EditorAssetLibrary.delete_directory(folder):
        raise RuntimeError('Could not clear ' + folder)
    t = u.AssetImportTask()
    t.filename = str(path)
    t.destination_path = f'/Game/{tag}Materials/' + path.stem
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

def check_slots(folder):
    """Zaden slot siatki nie moze zostac z materialem domyslnym."""
    lib = u.EditorAssetLibrary
    bad, slots = [], 0
    for path in lib.list_assets(folder, recursive=True, include_folder=False):
        mesh = lib.load_asset(path)
        if not isinstance(mesh, u.StaticMesh):
            continue
        for slot in mesh.get_editor_property('static_materials'):
            slots += 1
            m = slot.get_editor_property('material_interface')
            if m is None or m.get_name() in ('DefaultMaterial', 'WorldGridMaterial'):
                bad.append(path)
    if bad:
        raise RuntimeError('Default material slots: ' + ', '.join(bad[:5]))
    say('slots-ok', folder, slots)
    return slots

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
    lib = u.EditorAssetLibrary
    folder = f'/Game/{tag}Materials/{tag}Stone/{tag}Stone/'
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
            b = sample(material, f'/Game/{tag}Materials/{tag}Blend/{tag}Blend/Textures/' + second + suffix,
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
        if changed and not lib.save_loaded_asset(mesh, False):
            raise RuntimeError('Could not save ' + path)
    if blends and not slots:
        raise RuntimeError('No mesh uses a blend material')
    say('blends', len(built), 'slots', slots)

def expected_names(glb):
    with glb.open('rb') as stream:
        header = stream.read(20)
        doc = json.loads(stream.read(int.from_bytes(header[12:16], 'little')))
    return [n.get('name') for n in doc.get('nodes', []) if n.get('mesh') is not None]

try:
    src = base / f'{tag}Materials'
    ready = src / 'ready.json'
    ready.unlink(missing_ok=True)
    data = {}
    material_count = 0
    slot_count = 0
    manifest = json.loads((src / 'manifest.json').read_text())
    blends = manifest.get('blends') or {}
    for group in (f'{tag}Stone', f'{tag}Details') + ((f'{tag}Blend',) if blends else ()):
        glb = src / (group + '.glb')
        # A map may have no models of its own (all of them in the shared library).
        if group.endswith('Details') and not glb.is_file():
            say('no-own-models', group)
            continue
        expected = expected_names(glb)
        rows = import_one(glb)
        names = [r[0].rsplit('.', 1)[-1] for r in rows]
        # A GLB with a single mesh gets the file name, not the node name.
        if not len(names) == len(expected) == 1 and \
                (len(names) != len(expected) or set(names) != set(expected)):
            raise RuntimeError('Imported mesh names do not match GLB nodes: ' + group)
        # The scene names the node: rename the single mesh back to it.
        if len(names) == 1 and names != expected and not group.endswith('Blend'):
            old = rows[0][0].rsplit('.', 1)[0]
            new = old.rsplit('/', 1)[0] + '/' + expected[0]
            if not u.EditorAssetLibrary.rename_asset(old, new):
                raise RuntimeError('Cannot rename ' + old)
            rows[0][0] = new + '.' + expected[0]
            u.EditorAssetLibrary.save_asset(new)
        material_count += fix_nanite_materials(f'/Game/{tag}Materials/' + group)
        slot_count += check_slots(f'/Game/{tag}Materials/' + group)
        data[group] = rows
    build_blends(blends)
    check_slots(f'/Game/{tag}Materials/{tag}Stone')
    (out / 'meshes.json').write_text(json.dumps(data))
    tmp = src / 'ready.json.tmp'
    tmp.write_text(json.dumps(dict(groups=list(data), materials=material_count, slots=slot_count)))
    tmp.replace(ready)
    say('READY', material_count, 'slots', slot_count)
except Exception:
    say(traceback.format_exc())
    raise
