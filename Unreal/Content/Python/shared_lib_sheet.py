"""Preview of the imported library in neutral light (copy of the project only).

A blank unsaved level, planes for materials and the meshes themselves, three
orthographic captures into RB_OUT: materials.png, models.png, smooth.png and
cells.json (what is where). Run by Tools/shared_lib_sheet.sh with a renderer.
"""
import json
import os
import time
import traceback
from pathlib import Path

import unreal as u

base = Path(os.environ['RB_BASE'])
out = Path(os.environ['RB_OUT'])
manifest = json.loads((base / 'SharedMeta/manifest.json').read_text())
A = manifest['assets']
CELL = 220.


def say(*args):
    u.log('SHEET ' + ' '.join(map(str, args)))
    with (out / 'report').open('a') as f:
        print(*args, file=f)


def load(path):
    asset = u.EditorAssetLibrary.load_asset(path)
    if not asset:
        raise RuntimeError('Missing ' + path)
    return asset


def pick():
    """About 32 materials over every class, the most used first."""
    want = dict(opaque=5, masked=2, blend=2, translucent=2, decal=5, additive=4, sprite=2, unlit=2, cable=3,
                water=3, refract=1, sky=1)
    rows = sorted(((n, r) for n, r in A.items() if r['type'] == 'material'), key=lambda r: (-r[1]['used'], r[0]))
    chosen = []
    for cls, count in want.items():
        found = [(n, r) for n, r in rows if r['class'] == cls
                 and not any(x in n for x in ('dev_', 'sky_null', 'smokestack', 'blackgradient', 'cable_cable', 'sky_l06'))]
        # One of each way of drawing it first: animated, modulate, unlit.
        first = [(n, r) for n, r in found if r.get('flipbook')][:1]
        if cls == 'decal':
            first += [(n, r) for n, r in found if r['shader'] == 'decalmodulate'][:1]
        chosen += (first + [x for x in found if x not in first])[:count]
    return chosen


world = u.EditorLevelLibrary.get_editor_world
plane = None


def spawn(asset, location, rotation=None):
    actor = u.EditorLevelLibrary.spawn_actor_from_object(asset, location, rotation or u.Rotator())
    return actor


def quad(material, y, z, x=0., size=200.):
    # Local X to the right, local Y down: the picture as the file has it.
    facing = u.MathLibrary.make_rot_from_xy(u.Vector(0, 1, 0), u.Vector(0, 0, -1))
    a = spawn(plane, u.Vector(x, y, z), facing)
    a.set_actor_scale3d(u.Vector(size / 100, size / 100, 1))
    a.static_mesh_component.set_material(0, material)
    return a


def fitted(name, y, z):
    mesh = load('/Game/SharedProps/' + name)
    box = mesh.get_bounding_box()
    turn = u.MathLibrary.compose_rotators(u.Rotator(yaw=35, pitch=0, roll=0), u.Rotator(pitch=22, yaw=0, roll=0))
    spin = u.Transform(rotation=turn)
    corners = [u.MathLibrary.transform_location(spin, u.Vector(a, b, c)) for a in (box.min.x, box.max.x)
               for b in (box.min.y, box.max.y) for c in (box.min.z, box.max.z)]
    low = [min(getattr(p, k) for p in corners) for k in 'xyz']
    high = [max(getattr(p, k) for p in corners) for k in 'xyz']
    scale = 180. / max(high[1] - low[1], high[2] - low[2], 1e-3)
    mid = [(a + b) / 2 * scale for a, b in zip(low, high)]
    a = spawn(mesh, u.Vector(-mid[0], y - mid[1], z - mid[2]), turn)
    a.set_actor_scale3d(u.Vector(scale, scale, scale))


def build():
    global plane
    u.EditorLoadingAndSavingUtils.new_blank_map(False)
    plane = load('/Engine/BasicShapes/Plane')
    for yaw, pitch, lux in ((25, -35, 1.3), (-55, -15, .45)):
        light = u.EditorLevelLibrary.spawn_actor_from_class(u.DirectionalLight, u.Vector(), u.Rotator(yaw=yaw, pitch=pitch, roll=0))
        c = light.get_component_by_class(u.DirectionalLightComponent)
        c.set_editor_property('intensity', lux)
        c.set_editor_property('cast_shadows', False)
    sky = u.EditorLevelLibrary.spawn_actor_from_class(u.SkyLight, u.Vector(), u.Rotator())
    c = sky.get_component_by_class(u.SkyLightComponent)
    c.set_editor_property('source_type', u.SkyLightSourceType.SLS_SPECIFIED_CUBEMAP)
    c.set_editor_property('cubemap', load('/Engine/MapTemplates/Sky/DaylightAmbientCubemap'))
    c.set_editor_property('intensity', .5)

    cells = dict(materials=[], models=[], smooth=[])
    wall = next(n for n, r in sorted(A.items(), key=lambda r: -r[1]['used'])
                if r['type'] == 'material' and r['class'] == 'opaque' and 'freestone' in n and r.get('look'))
    grey = load('/Engine/EngineMaterials/WorldGridMaterial')
    # Each sheet sits far from the others, so one camera sees one of them.
    columns = 8
    for i, (name, row) in enumerate(pick()):
        y, z = (i % columns) * CELL, -(i // columns) * CELL
        material = load('/Game/SharedMats/' + name)
        if row['class'] in ('decal', 'translucent', 'refract', 'water', 'unlit', 'cable', 'masked'):
            # Water needs depth behind it to show its colour.
            quad(load('/Game/SharedMats/' + wall), y, z, 2500. if row['class'] == 'water' else 60.)
        quad(material, y, z, 0.)
        cells['materials'].append([name, row['class']])
    models = sorted(((n, r) for n, r in A.items() if r['type'] == 'model'), key=lambda r: (-r[1]['used'], r[0]))
    # Half rounded, half the rest, the most used of each.
    chosen = [m for m in models if m[1].get('smooth')][:15] + [m for m in models if not m[1].get('smooth')][:15]
    offset = 10000.
    for i, (name, row) in enumerate(chosen):
        y, z = offset + (i % 6) * CELL, -(i // 6) * CELL
        fitted(row['smooth']['asset'] if row.get('smooth') else name, y, z)
        cells['models'].append([name, 'wygładzony' if row.get('smooth') else 'bez zmian'])
    want = ('barrel01', 'freestone06', 'freestone08', 'life_potion', 'mana_potion', 'skel_crane', 'bread01_cooked',
            'baleofhemp', 'l6_jar_oil', 'ring02_small', 'mushroom', 'l11_vanne_manivelle')
    by_stem = {}
    for name, row in models:
        if row.get('smooth'):
            by_stem.setdefault(row['paths'][0].split('/')[-1][:-4], (name, row))
    offset = 20000.
    for i, stem in enumerate(s for s in want if s in by_stem):
        name, row = by_stem[stem]
        y, z = offset + (i % 3) * 2 * CELL + (i % 3) * 40, -(i // 3) * CELL
        fitted(name, y, z)
        fitted(row['smooth']['asset'], y + CELL, z)
        cells['smooth'].append([stem, row['smooth']['triangles_before'], row['smooth']['triangles']])
    (out / 'cells.json').write_text(json.dumps(cells, ensure_ascii=False))


def capture_setup(columns, rows, offset, px=260, gap=0.):
    w = world()
    width, height = columns * CELL + gap, rows * CELL
    centre = u.Vector(-2000, offset + width / 2 - CELL / 2, -(height / 2 - CELL / 2))
    actor = u.EditorLevelLibrary.spawn_actor_from_class(u.SceneCapture2D, centre, u.Rotator())
    c = actor.capture_component2d
    c.set_editor_property('projection_type', u.CameraProjectionMode.ORTHOGRAPHIC)
    c.set_editor_property('ortho_width', width)
    c.set_editor_property('capture_source', u.SceneCaptureSource.SCS_FINAL_COLOR_LDR)
    c.set_editor_property('capture_every_frame', False)
    c.set_editor_property('always_persist_rendering_state', True)
    rt = u.RenderingLibrary.create_render_target2d(w, int(width / CELL * px), int(height / CELL * px),
                                                   u.TextureRenderTargetFormat.RTF_RGBA8_SRGB)
    c.set_editor_property('texture_target', rt)
    return c, rt


state = dict(step=0, t=time.time(), captures=[], shot=0)


def tick(delta):
    try:
        if state['step'] == 0:
            if time.time() - state['t'] < 5:
                return
            u.SystemLibrary.execute_console_command(world(), 'r.TextureStreaming 0')
            u.SystemLibrary.execute_console_command(world(), 'r.EyeAdaptationQuality 0')
            build()
            state['captures'] = [('materials', *capture_setup(8, 4, 0.)), ('models', *capture_setup(6, 5, 10000.)),
                                 ('smooth', *capture_setup(6, 4, 20000., 300, 80.))]
            state.update(step=1, t=time.time())
        elif time.time() - state['t'] > 8:
            # The first captures ask for the shaders; the last one is kept.
            state.update(shot=state['shot'] + 1, t=time.time())
            for name, c, rt in state['captures']:
                c.capture_scene()
                if state['shot'] == 12:
                    u.RenderingLibrary.export_render_target(world(), rt, str(out), name + '.png')
            if state['shot'] == 12:
                say('READY')
                u.SystemLibrary.quit_editor()
    except Exception:
        say(traceback.format_exc())
        u.SystemLibrary.quit_editor()


u.register_slate_post_tick_callback(tick)
