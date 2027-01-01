"""Check of the imported break kit in UE: whole and pulled apart, from the
parts and offsets of break.json (copy of the project only). RB_OUT/kits.png."""
import json
import os
import time
import traceback
from pathlib import Path

import unreal as u

base = Path(os.environ['RB_BASE'])
out = Path(os.environ['RB_OUT'])
doc = json.loads((base / 'BreakKitsHard/break.json').read_text())
KEYS = ('models/props/tools/humans/pottery01.mdl', 'models/props/tools/humans/plates/plate02.mdl',
        'models/props/furnitures/humans/bottel/bottel_03.mdl', 'models/props/tools/humans/pot01.mdl',
        'models/props/debris/skeleton/cr_skel_crane.mdl', 'models/props/debris/skeleton/cr_skel_thorax.mdl',
        'L00/*13', 'L01/*120')
CELL = 220.
world = u.EditorLevelLibrary.get_editor_world


def say(*args):
    u.log('SHEET ' + ' '.join(map(str, args)))
    with (out / 'report').open('a') as f:
        print(*args, file=f)


def load(path):
    asset = u.EditorAssetLibrary.load_asset(path)
    if not asset:
        raise RuntimeError('Missing ' + path)
    return asset


def spawn(asset, location, rotation=None):
    return u.EditorLevelLibrary.spawn_actor_from_object(asset, location, rotation or u.Rotator())


def place(parts, y, z, spread):
    """One family fitted into a cell; spread > 1 pulls the parts apart."""
    turn = u.MathLibrary.compose_rotators(u.Rotator(yaw=35, pitch=0, roll=0), u.Rotator(pitch=22, yaw=0, roll=0))
    spin = u.Transform(rotation=turn)
    meshes = [load('/Game/BreakKitsHard/Break/StaticMeshes/' + p['mesh']) for p in parts]
    points, origins = [], []
    for p, m in zip(parts, meshes):
        box = m.get_bounding_box()
        origins.append(u.Vector(*p['at']))
        for a in (box.min.x, box.max.x):
            for b in (box.min.y, box.max.y):
                for c in (box.min.z, box.max.z):
                    points.append(u.MathLibrary.transform_location(spin, origins[-1] + u.Vector(a, b, c)))
    low = [min(getattr(p, k) for p in points) for k in 'xyz']
    high = [max(getattr(p, k) for p in points) for k in 'xyz']
    scale = 190. / max(high[1] - low[1], high[2] - low[2], 1e-3) / (1. if spread == 1 else 1.7)
    mid = [(a + b) / 2 for a, b in zip(low, high)]
    centre = u.MathLibrary.transform_location(spin, u.Vector())
    middle = u.Vector(*mid)
    for at, mesh in zip(origins, meshes):
        seen = u.MathLibrary.transform_location(spin, at)
        x, dy, dz = ((seen.x - middle.x) * spread, (seen.y - middle.y) * spread, (seen.z - middle.z) * spread)
        a = spawn(mesh, u.Vector(x * scale, y + dy * scale, z + dz * scale), turn)
        a.set_actor_scale3d(u.Vector(scale, scale, scale))


def build():
    u.EditorLoadingAndSavingUtils.new_blank_map(False)
    plane = load('/Engine/BasicShapes/Plane')
    for yaw, pitch, lux in ((25, -35, 2.2), (-55, -15, .9)):
        light = u.EditorLevelLibrary.spawn_actor_from_class(u.DirectionalLight, u.Vector(), u.Rotator(yaw=yaw, pitch=pitch, roll=0))
        c = light.get_component_by_class(u.DirectionalLightComponent)
        c.set_editor_property('intensity', lux)
        c.set_editor_property('cast_shadows', False)
    sky = u.EditorLevelLibrary.spawn_actor_from_class(u.SkyLight, u.Vector(), u.Rotator())
    c = sky.get_component_by_class(u.SkyLightComponent)
    c.set_editor_property('source_type', u.SkyLightSourceType.SLS_SPECIFIED_CUBEMAP)
    c.set_editor_property('cubemap', load('/Engine/MapTemplates/Sky/DaylightAmbientCubemap'))
    c.set_editor_property('intensity', .8)
    grid = load('/Engine/EngineMaterials/WorldGridMaterial')
    facing = u.MathLibrary.make_rot_from_xy(u.Vector(0, 1, 0), u.Vector(0, 0, -1))
    wall = spawn(plane, u.Vector(900, 1.5 * CELL, -1.5 * CELL), facing)
    wall.set_actor_scale3d(u.Vector(12, 12, 1))
    for i, key in enumerate(KEYS):
        parts = doc['families'][key]['parts']
        y, z = (i % 2) * 2 * CELL, -(i // 2) * CELL
        place(parts, y, z, 1.)
        place(parts, y + CELL, z, 1.9)
        say(key, len(parts))


def capture_setup(columns, rows, offset, px=400):
    w = world()
    width, height = columns * CELL, rows * CELL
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
            state['captures'] = [('kits', *capture_setup(4, 4, 0.))]
            state.update(step=1, t=time.time())
        elif time.time() - state['t'] > 8:
            # The first captures ask for the shaders; the last one is kept.
            state.update(shot=state['shot'] + 1, t=time.time())
            for name, c, rt in state['captures']:
                c.capture_scene()
                if state['shot'] == 7:
                    u.RenderingLibrary.export_render_target(world(), rt, str(out), name + '.png')
            if state['shot'] == 7:
                say('READY')
                u.SystemLibrary.quit_editor()
    except Exception:
        say(traceback.format_exc())
        u.SystemLibrary.quit_editor()


u.register_slate_post_tick_callback(tick)
