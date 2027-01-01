"""Create /Game/NewGround/<Tag> from Private/NewGround/<Tag> (Tools/new_ground.sh).

Materials are M_SurfaceLook's own graph with three more things: the relief's
shade, half buried stones and a gain for the nearly black earth. The source
packages and /Game/SurfaceLook are only read.
"""
import re
import json
import os
import sys
import time
import traceback
from pathlib import Path

import unreal as u

sys.path.insert(0, str(Path(__file__).resolve().parent))
import shared_lib_import as shared

base, out, lib, edit, tools, say = shared.base, shared.out, shared.lib, shared.edit, shared.tools, shared.say
editor = u.get_editor_subsystem(u.StaticMeshEditorSubsystem)
ROOT = '/Game/NewGround'
DATA = base / 'NewGround'


def swap(text, old, new):
    if text.count(old) != 1:
        raise RuntimeError('SurfaceLook changed, cannot find: ' + old)
    return text.replace(old, new)


def shader(text):
    # The stones are real now: no parallax, and the joints are shaded by the mesh.
    text = swap(text, 'if (Depth>0. && Kind<1.5 && nearFade*(1.-w)>.04)', 'if (false)')
    # The sides of a stone are steep: the picture, drawn from above, runs down them in
    # streaks. They take its blurred colour and the grain of the scan from their own side.
    text = swap(text, 'if (bones) m = float4(1.-boneOcc,lerp(.9,m.b,w),0.,1.);', '''if (bones) m = float4(1.-boneOcc,lerp(.9,m.b,w),0.,1.);
float edge = bones ? 0. : blocks*(1.-smoothstep(.74,.95,face.z));
raw = lerp(raw,low,edge);
normal = lerp(normal,float3(0.,0.,1.),.9*edge);''')
    grain = 'float4 scan = Texture2DSampleLevel(Stone,StoneSampler,plane/171.+shift,max(0.,log2(dist*1.05/171.)));'
    text = swap(text, grain, grain + '''
    [branch] if (edge>.02) {
        float3 f = p/171.;
        float level = max(0.,log2(dist*1.05/171.));
        scan = lerp(scan, wt.x*Texture2DSampleLevel(Stone,StoneSampler,f.yz+shift,level)
                        + wt.y*Texture2DSampleLevel(Stone,StoneSampler,f.xz+shift,level)
                        + wt.z*Texture2DSampleLevel(Stone,StoneSampler,f.xy+shift,level), edge);
    }''')
    text = swap(text, 'colour *= base*exp2((tone+macro)*(1.-.88*preserve));', '''
float dirt = bones ? 1.-w : lerp(EarthA,EarthB,w);
colour *= base*exp2((tone+macro)*(1.-.88*preserve));
// Earth that is almost black in the picture: lift it, keep the hue.
float lit = dirt*(1.-Pebble);
// Between the bones the picture is black as well: lift only what is dark there.
float dark = bones ? max(dirt,1.-smoothstep(.02,.09,dot(colour,float3(.3,.59,.11)))) : 1.;
lit = bones ? dark*(1.-Pebble) : lit;
float bone = bones ? w*smoothstep(.05,.15,dot(colour,float3(.3,.59,.11)))*(1.-Pebble) : 0.;
colour = lerp(colour, colour*Gain + Gain*(bones?lerp(float3(.034,.0255,.0155),float3(.015,.0112,.0068),w):float3(.0125,.0095,.0058)), lit*(1.-bone)*step(1.01,Gain));
colour *= 1.+.55*bone;
// Half buried stones, one tone each, the grain of the scan on them.
float3 rockTone = lerp(float3(.105,.092,.074),float3(.27,.245,.205),Tone)*exp2(1.25*(detail.x+detail.y)+macro);
colour = lerp(colour,rockTone*(bones?1.55:1.),Pebble);
colour *= lerp(1.,.82+.36*Tone,blocks*(1.-Pebble)*(bones?0.:1.));
colour *= bones ? lerp(.18,1.,Paint) : Paint;''')
    text = swap(text, 'OutAO = bones ? boneOcc*lerp(.34,1.,Paint) : 1.-.45*m.r;',
                'OutAO = (bones ? boneOcc*lerp(.34,1.,Paint) : (1.-.25*m.r)*lerp(.45,1.,Paint));')
    return text


def library():
    """The functions of the SurfaceLook import, pointed at our own folder."""
    source = (Path(__file__).resolve().parent / 'map_look_mats_surface_import.py').read_text()
    # Only its functions: the calls at the end stay out.
    source, calls = re.subn(r"\n(if plan\.get\('masonry_only'\):\n.*|install\(\)\s*)\Z", "\n", source, flags=re.S)
    if calls != 1:
        raise RuntimeError('SurfaceLook changed, cannot find its last call')
    source = swap(source, "root = '/Game/SurfaceLook'", "root = '/Game/NewGround'")
    source = swap(source, "name = 'M_Surface'", "name = 'M_NewGround'")
    source = swap(source, "items.extend([('Weight',vc,'A'),('Paint',vc,'R')])",
                  "items.extend([('Weight',vc,'A'),('Paint',vc,'R'),('Pebble',vc,'G'),('Tone',vc,'B')])")
    source = swap(source, "Depth=0,BlendModeId=0).items():", "Depth=0,BlendModeId=0,EarthA=0,EarthB=0,Gain=1).items():")
    names = {'__file__': __file__, '__name__': 'surface_functions'}
    exec(compile(source, 'map_look_mats_surface_import.py', 'exec'), names)
    names['code'] = shader(names['code'])
    return names


def nanite(mesh):
    s = editor.get_nanite_settings(mesh)
    s.enabled = True
    # Lumen and distance fields use the fallback: the flat shape is enough.
    s.fallback_target = u.NaniteFallbackTarget.PERCENT_TRIANGLES
    s.fallback_percent_triangles = .01 if mesh.get_num_triangles(0) > 100000 else .05
    editor.set_nanite_settings(mesh, s, True)
    if not editor.get_nanite_settings(mesh).enabled:
        raise RuntimeError('Nanite disabled ' + mesh.get_name())


def run_import(path, folder):
    return [o for group in shared.import_files([(path, None)], folder) for o in group if isinstance(o, u.StaticMesh)]


def hide():
    if lib.does_asset_exist(ROOT + '/M_Hide'):
        return
    m = tools.create_asset('M_Hide', ROOT, u.Material, u.MaterialFactoryNew())
    m.set_editor_property('blend_mode', u.BlendMode.BLEND_MASKED)
    zero = edit.create_material_expression(m, u.MaterialExpressionConstant, -300, 0)
    if not edit.connect_material_property(zero, '', u.MaterialProperty.MP_OPACITY_MASK) or \
            not u.AshenMaterialLibrary.ensure_nanite_usage(m):
        raise RuntimeError('Could not make M_Hide')
    shared.save(m)


def parent(names):
    load = names['load']
    scans = {k: load('/Game/SurfaceLook/T_Surface%d' % i) for i, k in enumerate(('Stone', 'Cliff', 'Earth'), 1)}
    flat = dict(D=load('/Engine/EngineResources/WhiteSquareTexture'), N=load('/Engine/EngineMaterials/DefaultNormal'), Mask=scans['Stone'])
    return names['master']({**flat, **{k + '2': v for k, v in flat.items()}, **scans})


def run(tag, names, top, rows):
    data, folder = DATA / tag, ROOT + '/' + tag
    (data / 'ready.json').unlink(missing_ok=True)
    spec = json.loads((data / 'spec.json').read_text())
    made = {}
    for key, info in spec['materials'].items():
        row = rows[key]
        path = folder + '/MI_' + key
        inst = names['load'](path) if lib.does_asset_exist(path) else \
            tools.create_asset('MI_' + key, folder, u.MaterialInstanceConstant, u.MaterialInstanceConstantFactoryNew())
        edit.set_material_instance_parent(inst, top)
        for slot, t in names['bindings'](row).items():
            edit.set_material_instance_texture_parameter_value(inst, slot, t)
        earth = [float(k == 'earth') for k in info['kinds']]
        for slot, v in dict(Kind=row['family'], KindB=row['other'], Width=row['size'][0], Height=row['size'][1], Depth=row['depth'],
                            BlendModeId=row['blend'], EarthA=earth[0], EarthB=earth[1], Gain=max(info['gain'])).items():
            edit.set_material_instance_scalar_parameter_value(inst, slot, float(v))
        edit.set_material_instance_vector_parameter_value(inst, 'Tint', u.LinearColor(*row['tint'], 1.))
        shared.save(inst)
        made['M_' + key] = inst
    start = time.time()
    if os.environ.get('RB_GROUND_MATERIALS') != '1':
        wanted = {s['mesh'] for s in spec['sectors'].values()}
        found = set()
        for file, relief in (('Meshes.glb', True), ('Decals.glb', False)):
            if (not relief and not spec['decals']) or (relief and os.environ.get('RB_GROUND_DECALS') == '1'):
                continue
            for mesh in run_import(data / file, folder + '/_Import'):
                name = mesh.get_name()
                if relief:
                    for i, m in enumerate(mesh.get_editor_property('static_materials')):
                        mesh.set_material(i, made[str(m.material_slot_name)])
                    nanite(mesh)
                    found.add(name)
                else:
                    s = editor.get_nanite_settings(mesh)      # it cannot draw mesh decals
                    s.enabled = False
                    editor.set_nanite_settings(mesh, s, True)
                target = folder + '/' + name
                if lib.does_asset_exist(target):
                    lib.delete_asset(target)
                if not lib.rename_loaded_asset(mesh, target):
                    raise RuntimeError('Could not rename ' + name)
                shared.save(mesh)
                if relief:
                    low, high = u.AshenMaterialLibrary.get_vertex_alpha_range(mesh)
                    say('mesh', tag, name, mesh.get_num_triangles(0), round(low, 2), round(high, 2))
        if found != wanted and os.environ.get('RB_GROUND_DECALS') != '1':
            raise RuntimeError('Meshes differ from spec.json: ' + str(found ^ wanted))
        if lib.does_directory_exist(folder + '/_Import'):
            lib.delete_directory(folder + '/_Import')
        keep = wanted | set(spec['decals']) | {'MI_' + k for k in spec['materials']}
        for path in lib.list_assets(folder, recursive=False):           # of an older division
            if path.split('.')[-1] not in keep:
                lib.delete_asset(path)
        if os.environ.get('RB_GROUND_KEEP') != '1':
            for file in ('Meshes.glb', 'Decals.glb'):
                (data / file).unlink(missing_ok=True)
    (data / 'ready.json').write_text(json.dumps(dict(sectors=len(spec['sectors']), stats=spec['stats'])))
    say('READY', tag, len(spec['sectors']), 'sectors', round(time.time() - start), 's')


try:
    plan = json.loads((out / 'plan.json').read_text())
    hide()
    library_ = library()
    top = parent(library_)
    for tag, rows in plan['rows'].items():
        run(tag, library_, top, rows)
except Exception:
    say(traceback.format_exc())
    raise
