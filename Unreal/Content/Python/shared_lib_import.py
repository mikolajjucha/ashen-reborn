"""Import the shared library (Private/Shared*, Tools/shared_lib.py) into UE.

/Game/SharedTex, /Game/SharedMats and /Game/SharedProps; names come from
Private/SharedMeta/manifest.json. Run by Tools/shared_lib_import.sh, never
while the game runs. Existing assets are skipped, so an interrupted import
goes on; delete a folder to rebuild it. Lit materials use the Look relief
and roughness where the library has them; joint_import.py opts selected static
instances into parallax masters. Other instances keep their existing graphs. Animated
textures are flipbooks and panners in the material itself. Decals are mesh
decals (as l01_decals_import.py), water follows l01_water_import.py. Sprites
do not face the camera here: the game code places them.
RB_SHARED_LIMIT=20,10 imports only that many materials and models (a trial).
RB_LEAVES=1 instead makes only the leaf twins of `shared_lib.py leaves` in
/Game/LeafLook (needs the shared and local libraries imported).
"""
import json
import os
import traceback
from pathlib import Path

import unreal as u

base = Path(os.environ['RB_BASE'])
out = Path(os.environ['RB_OUT'])
if Path(u.Paths.convert_relative_path_to_full(u.Paths.project_dir())).resolve() != Path(__file__).resolve().parents[2]:
    raise RuntimeError('wrong project')

TEX, MATS, PROPS = '/Game/SharedTex', '/Game/SharedMats', '/Game/SharedProps'
tools = u.AssetToolsHelpers.get_asset_tools()
edit = u.MaterialEditingLibrary
lib = u.EditorAssetLibrary


def say(*args):
    msg = ' '.join(map(str, args))
    u.log('Shared ' + msg)
    with (out / 'report').open('a') as f:
        print(msg, file=f)


def save(asset):
    if not lib.save_loaded_asset(asset, False):
        raise RuntimeError('Could not save ' + asset.get_path_name())


def import_files(rows, folder):
    """[(file, asset name)]; the assets each task made."""
    tasks = []
    for path, name in rows:
        task = u.AssetImportTask()
        task.filename = str(path)
        task.destination_path = folder
        if name:
            task.destination_name = name
        task.automated = True
        task.replace_existing = True
        task.save = False
        tasks.append(task)
    tools.import_asset_tasks(tasks)
    return [list(task.get_objects()) for task in tasks]


def textures(rows):
    """{name: (file, kind)}; kind D/E colour, N glTF normal, M masks."""
    missing = [(n, v) for n, v in sorted(rows.items()) if not lib.does_asset_exist(TEX + '/' + n)]
    packing = u.TextureCompressionSettings
    for at in range(0, len(missing), 100):
        part = missing[at:at + 100]
        import_files([(path, name) for name, (path, _) in part], TEX)
        for name, (_, kind) in part:
            t = lib.load_asset(TEX + '/' + name)
            if not isinstance(t, u.Texture2D):
                raise RuntimeError('Missing texture ' + name)
            t.set_editor_property('srgb', kind in 'DE')
            if kind == 'N':
                t.set_editor_property('compression_settings', packing.TC_NORMALMAP)
                t.set_editor_property('flip_green_channel', True)
            elif kind == 'M':
                t.set_editor_property('compression_settings', packing.TC_MASKS)
            save(t)
        u.SystemLibrary.collect_garbage()
        say('textures', at + len(part), '/', len(missing))


# Masters: (name, blend mode, family).
MASTERS = dict(
    solid=('M_Shared', 'BLEND_OPAQUE', 'lit'), masked=('M_Shared_Masked', 'BLEND_MASKED', 'lit'),
    blend=('M_Shared_Blend', 'BLEND_OPAQUE', 'lit'), translucent=('M_Shared_Translucent', 'BLEND_TRANSLUCENT', 'lit'),
    additive=('M_Shared_Additive', 'BLEND_ADDITIVE', 'unlit'), unlit=('M_Shared_Unlit', 'BLEND_TRANSLUCENT', 'unlit'),
    unlit_masked=('M_Shared_UnlitMasked', 'BLEND_MASKED', 'unlit'),
    unlit_opaque=('M_Shared_UnlitOpaque', 'BLEND_OPAQUE', 'unlit'),
    decal=('M_Shared_Decal', 'BLEND_TRANSLUCENT', 'decal'),
    decal_unlit=('M_Shared_DecalUnlit', 'BLEND_TRANSLUCENT', 'decal'),
    decal_modulate=('M_Shared_DecalModulate', 'BLEND_TRANSLUCENT', 'decal'),
    water=('M_Shared_Water', 'BLEND_TRANSLUCENT', 'water'), refract=('M_Shared_Refract', 'BLEND_TRANSLUCENT', 'refract'))

# Texture scroll and flipbook cell of one slot.
MOVE = r"""
float2 p = UV + float2(SX, SY) * T;
if (Frames > 1.5)
{
    float f = floor(fmod(T * Fps, Frames));
    p = (frac(p) + float2(fmod(f, Cols), floor(f / Cols))) / float2(Cols, Rows);
}
return p;
"""
PULSE = 'return lerp(Lo, Hi, 0.5 + 0.5 * sin(6.2831853 * T * Rate));'
# DecalModulate multiplies the wall by 2*D: darken where D is below grey.
MODULATE = 'return saturate((0.5 - dot(C, float3(0.299, 0.587, 0.114))) * 2.2) * A;'


# Alpha of the packed look map. Use gradients of undisplaced UVs for both
# POM and the final textures. A fractional step count avoids a jump when the
# camera crosses the threshold between a front and an oblique view.
JOINT_POM = r"""
float fade = saturate((1100.0 - length(WP - Cam)) / 500.0);
float depthCm = Depth * fade * smoothstep(.05, .2, Seen);
[branch] if (depthCm < .01) return UV;
float3 dir = normalize(View);
float2 ray = dir.xy / max(.35, abs(dir.z)) * depthCm / max(Size, 1.);
float w, h;
Height.GetDimensions(w,h);
float2 dims = float2(w,h);
float lod = log2(max(1.,max(length(DX*dims),length(DY*dims))));
float steps = lerp(4.,8.,1.-smoothstep(.38,.93,abs(dir.z)));
float prev = 0., gap0 = 0.;
[loop] for (int i=0; i<=8; ++i)
{
    float z = min(1.,i/steps);
    float gap = z - (1. - Texture2DSampleLevel(Height,HeightSampler,UV-ray*z,lod).a);
    if (gap>=0.)
        return UV - ray * lerp(prev,z,saturate(-gap0/max(gap-gap0,.0001)));
    prev = z;
    gap0 = gap;
}
return UV - ray;
"""


class Graph:
    def __init__(self, name, mode, folder=MATS):
        self.name = name
        self.material = tools.create_asset(name, folder, u.Material, u.MaterialFactoryNew())
        self.material.set_editor_property('two_sided', True)
        self.material.set_editor_property('blend_mode', getattr(u.BlendMode, mode))
        self.spot = 0

    def node(self, kind, x=-600, **values):
        self.spot += 90
        n = edit.create_material_expression(self.material, getattr(u, 'MaterialExpression' + kind), x, self.spot - 900)
        for key, value in values.items():
            n.set_editor_property(key, value)
        return n

    def wire(self, source, target, pin):
        if not edit.connect_material_expressions(source[0], source[1], target, pin):
            raise RuntimeError('Could not wire %s.%s' % (self.name, pin))

    def op(self, kind, a, b=None, pins=('A', 'B'), **values):
        n = self.node(kind, -300, **values)
        self.wire(a, n, pins[0])
        if b:
            self.wire(b, n, pins[1])
        return n, ''

    def mul(self, a, b):
        return self.op('Multiply', a, b)

    def mix(self, a, b, weight):
        m = self.op('LinearInterpolate', a, b)
        self.wire(weight, m[0], 'Alpha')
        return m

    def const(self, value):
        return self.node('Constant', -900, r=float(value)), ''

    def scalar(self, key, value):
        return self.node('ScalarParameter', -900, parameter_name=key, default_value=float(value)), ''

    def vector(self, key, value):
        return self.node('VectorParameter', -900, parameter_name=key, default_value=u.LinearColor(*value)), ''

    def custom(self, code, kind, inputs):
        c = self.node('Custom', -400, code=code, output_type=getattr(u.CustomMaterialOutputType, 'CMOT_FLOAT%d' % kind))
        pins = []
        for key, _ in inputs:
            pin = u.CustomInput()
            pin.set_editor_property('input_name', key)
            pins.append(pin)
        c.set_editor_property('inputs', pins)
        for key, source in inputs:
            self.wire(source, c, key)
        return c, ''

    def moving(self, suffix, uv=None):
        """(uv, ddx, ddy) of one slot with its scroll and flipbook."""
        if not hasattr(self, 'time'):
            self.time = (self.node('Time', -1500), '')
            self.uv = (self.node('TextureCoordinate', -1500), '')
        uv = uv or self.uv
        values = {k: self.scalar(k + suffix, d) for k, d in
                  (('SX', 0), ('SY', 0), ('Cols', 1), ('Rows', 1), ('Frames', 1), ('Fps', 0))}
        moved = self.custom(MOVE, 2, [('UV', uv), ('T', self.time)] + list(values.items()))
        grid = self.op('AppendVector', values['Cols'], values['Rows'])
        ddx = self.op('Divide', self.op('DDX', uv, pins=('',)), grid)
        ddy = self.op('Divide', self.op('DDY', uv, pins=('',)), grid)
        return moved, ddx, ddy

    def sample(self, key, texture, kind, where=None):
        t = self.node('TextureSampleParameter2D', -200, parameter_name=key, texture=texture,
                      sampler_type=getattr(u.MaterialSamplerType, 'SAMPLERTYPE_' + kind))
        if where:
            t.set_editor_property('mip_value_mode', u.TextureMipValueMode.TMVM_DERIVATIVE)
            for source, pin in zip(where, ('Coordinates', 'DDX(UVs)', 'DDY(UVs)')):
                self.wire(source, t, pin)
        return t

    def joint_uv(self, suffix, masks, seen):
        uv = (self.node('TextureCoordinate', -1500), '')
        dx = self.op('DDX', uv, pins=('',))
        dy = self.op('DDY', uv, pins=('',))
        view = self.op('Transform', (self.node('CameraVectorWS'), ''), pins=('',),
                       transform_source_type=u.MaterialVectorCoordTransformSource.TRANSFORMSOURCE_WORLD,
                       transform_type=u.MaterialVectorCoordTransform.TRANSFORM_TANGENT)
        height = self.node('TextureObjectParameter', -900, parameter_name='Height' + suffix,
                           texture=masks, sampler_type=u.MaterialSamplerType.SAMPLERTYPE_MASKS)
        size = self.op('AppendVector', self.scalar('SizeU'+suffix, 300), self.scalar('SizeV'+suffix, 300))
        moved = self.custom(JOINT_POM, 2, [('UV', uv), ('DX', dx), ('DY', dy),
                            ('Height', (height, '')), ('View', view), ('Seen', seen),
                            ('WP', (self.node('WorldPosition'), '')),
                            ('Cam', (self.node('CameraPositionWS'), '')), ('Size', size),
                            ('Depth', self.scalar('Depth'+suffix, 0))])
        return moved, dx, dy

    def pulse(self):
        return self.custom(PULSE, 1, [('Lo', self.scalar('PulseMin', 1)), ('Hi', self.scalar('PulseMax', 1)),
                                      ('Rate', self.scalar('PulseRate', 1)), ('T', self.time)])

    def out(self, source, prop):
        if not edit.connect_material_property(source[0], source[1], getattr(u.MaterialProperty, 'MP_' + prop)):
            raise RuntimeError('Could not wire %s of %s' % (prop, self.name))


def master(key, name, mode, family, white, flat, masks, joints=False):
    if joints:
        if key not in ('solid','masked','blend'):
            raise ValueError(key)
        name += '_Joint'
    path = MATS + '/' + name
    if lib.does_asset_exist(path):
        return lib.load_asset(path)
    g = Graph(name, mode)
    m = g.material
    translucent = mode == 'BLEND_TRANSLUCENT'
    if family == 'unlit':
        m.set_editor_property('shading_model', u.MaterialShadingModel.MSM_UNLIT)
    if family == 'decal':
        m.set_editor_property('material_domain', u.MaterialDomain.MD_DEFERRED_DECAL)
    else:
        m.set_editor_property('used_with_instanced_static_meshes', True)
    if translucent and family in ('lit', 'water', 'refract'):
        m.set_editor_property('translucency_lighting_mode',
                              u.TranslucencyLightingMode.TLM_SURFACE_PER_PIXEL_LIGHTING)
    tint = g.vector('Tint', (1, 1, 1, 1))
    if family == 'water':
        water(g, flat)
    else:
        weight = (g.node('VertexColor'), 'A') if key == 'blend' else None
        if joints:
            g.time = (g.node('Time', -1500), '')
            seen = g.op('OneMinus', weight, pins=('',)) if weight else g.const(1)
            where_d = g.joint_uv('', masks, seen)
        else:
            where_d = g.moving('D')
        d = g.sample('D', white, 'COLOR', where_d)
        colour, alpha = (d, 'RGB'), (d, 'A')
        if family == 'decal':
            if key == 'decal_modulate':
                g.out(g.mul(g.mul(colour, tint), g.const(.4)), 'BASE_COLOR')
                g.out(g.custom(MODULATE, 1, [('C', colour), ('A', alpha)]), 'OPACITY')
                g.out(g.const(.9), 'ROUGHNESS')
            else:
                if key == 'decal_unlit':
                    # Source draws these unlit: take the wall out and add the texture.
                    g.out(g.const(0), 'BASE_COLOR')
                    g.out(g.mul(g.mul(colour, tint), g.const(.6)), 'EMISSIVE_COLOR')
                else:
                    g.out(g.mul(colour, tint), 'BASE_COLOR')
                    g.out(g.const(.9), 'ROUGHNESS')
                g.out(alpha, 'OPACITY')
        elif family == 'unlit':
            g.out(g.mul(g.mul(g.mul(colour, tint), g.scalar('Boost', 1)), g.pulse()), 'EMISSIVE_COLOR')
            if translucent or key == 'additive':
                g.out(alpha, 'OPACITY')
            elif mode == 'BLEND_MASKED':
                g.out(alpha, 'OPACITY_MASK')
        else:
            where_n = where_d if joints else g.moving('N')
            n = (g.sample('N', flat, 'NORMAL', where_n), 'RGB')
            if family == 'refract':
                g.out(g.mul(colour, tint), 'BASE_COLOR')
                g.out(n, 'NORMAL')
                g.out(g.const(.1), 'ROUGHNESS')
                g.out(g.scalar('Opacity', .35), 'OPACITY')
                g.out(g.scalar('Refraction', 1.05), 'REFRACTION')
                m.set_editor_property('refraction_method', u.RefractionMode.RM_PIXEL_NORMAL_OFFSET)
                m.set_editor_property('screen_space_reflections', True)
            else:
                blend = key == 'blend'
                if blend:
                    second = g.joint_uv('2', masks, weight) if joints else None
                    colour = g.mix(colour, (g.sample('D2', white, 'COLOR', second), 'RGB'), weight)
                    n = g.mix(n, (g.sample('N2', flat, 'NORMAL', second), 'RGB'), weight)
                mask = g.sample('Mask', masks, 'MASKS', where_d if joints else None)
                use = g.scalar('UseMask', 0)
                rough = g.mix(g.scalar('Roughness', .88), (mask, 'G'), use)
                cavity = g.mul((mask, 'R'), g.mul(use, g.scalar('AO', .7)))
                if joints:
                    # No floor atlas in the shared graph. Match the Look
                    # contact term and compensate its average per material.
                    shade = g.custom('return (1.-.45*C)*Gain;', 1,
                                     [('C',cavity), ('Gain',g.scalar('Gain',1))])
                    if blend:
                        mask2 = g.sample('Mask2', masks, 'MASKS', second)
                        use2 = g.mul(g.scalar('UseMask2',0), weight)
                        cavity2 = g.mul((mask2,'R'),g.scalar('AO2',.7))
                        shade2 = g.custom('return (1.-.45*C)*Gain;', 1,
                                          [('C',cavity2), ('Gain',g.scalar('Gain2',1))])
                        shade = g.mix(shade,shade2,use2)
                        rough = g.mix(rough,(mask2,'G'),use2)
                        cavity = g.mix(cavity,cavity2,use2)
                    colour = g.mul(colour,shade)
                g.out(g.mul(colour, tint), 'BASE_COLOR')
                g.out(n, 'NORMAL')
                g.out(rough, 'ROUGHNESS')
                g.out(g.scalar('Metallic', 0), 'METALLIC')
                g.out(g.op('OneMinus', cavity, pins=('',)), 'AMBIENT_OCCLUSION')
                glow = (g.sample('E', white, 'COLOR', where_d), 'RGB')
                g.out(g.mul(g.mul(glow, g.scalar('Glow', 0)), g.pulse()), 'EMISSIVE_COLOR')
                if mode == 'BLEND_MASKED':
                    g.out(alpha, 'OPACITY_MASK')
                elif translucent:
                    g.out(alpha, 'OPACITY')
    if mode in ('BLEND_OPAQUE', 'BLEND_MASKED') and not u.AshenMaterialLibrary.ensure_nanite_usage(m):
        raise RuntimeError('Could not set Nanite usage')
    save(m)
    return m


def water(g, flat):
    """The graph of l01_water_import.py with its VMT numbers as parameters."""
    g.material.set_editor_property('screen_space_reflections', True)
    g.material.set_editor_property('refraction_method', u.RefractionMode.RM_PIXEL_NORMAL_OFFSET)
    waves = []
    base_uv = (g.node('TextureCoordinate', -1500), '')
    for i, scale in ((1, 3.0), (2, 5.3)):
        uv = g.mul(base_uv, g.const(scale))
        waves.append((g.sample('N', flat, 'NORMAL', g.moving(str(i), uv)), 'RGB'))
    bent = g.mul(g.op('Add', *waves), (g.node('Constant3Vector', -900, constant=u.LinearColor(1.7, 1.7, .5, 1)), ''))
    g.out(g.op('Normalize', bent, pins=('VectorInput',)), 'NORMAL')
    fog = g.vector('FogColor', (.02, .03, .03, 1))
    reflect = g.scalar('Reflect', 1)
    g.out(fog, 'BASE_COLOR')
    g.out(g.const(.09), 'ROUGHNESS')
    g.out(g.mul(reflect, g.const(.45)), 'SPECULAR')
    g.out(g.scalar('Refraction', 1.035), 'REFRACTION')
    fade = g.op('DepthFade', g.scalar('Depth', 600), pins=('FadeDistance',))
    body = g.op('Add', g.mul(fade, g.const(.54)), g.const(.19))
    g.out(g.op('DepthFade', body, g.const(22), pins=('Opacity', 'FadeDistance')), 'OPACITY')
    grazing = g.node('Fresnel', -900, exponent=3., base_reflect_fraction=.045)
    mirror = g.mul(g.mul((grazing, ''), reflect),
                   (g.node('Constant3Vector', -900, constant=u.LinearColor(.13, .18, .2, 1)), ''))
    g.out(g.op('Add', mirror, g.mul(fog, g.const(.45))), 'EMISSIVE_COLOR')


def parent_of(row, on_models):
    cls, cut = row['class'], row['cutoff'] is not None
    if cls in ('opaque', 'eyes', 'cable'):
        return 'masked' if cut else 'solid'
    if cls == 'masked':
        return 'masked'
    if cls == 'blend':
        return 'blend' if 'D2' in row['textures'] else 'solid'
    if cls == 'translucent':
        return 'masked' if on_models else 'translucent'
    if cls in ('additive', 'sprite'):
        return 'additive' if cls == 'additive' or row.get('blend') == 'additive' else 'unlit'
    if cls == 'unlit':
        if cut:
            return 'unlit_masked'
        return 'unlit' if '$translucent' in row['params'] else 'unlit_opaque'
    if cls == 'sky':
        return 'unlit_opaque'
    if cls == 'decal':
        if row['shader'] in ('decalmodulate', 'modulate'):
            return 'decal_modulate'
        return 'decal_unlit' if row['shader'].startswith('unlit') else 'decal'
    return cls     # water, refract


def number(value, default=0.):
    try:
        return float(str(value).strip().strip('[]{}').split()[0])
    except (ValueError, IndexError):
        return default


def settings(row, kind):
    """(textures, scalars, vectors) of one instance."""
    pictures = {slot: TEX + '/' + t for slot, t in row['textures'].items()}
    params = row['params']
    numbers, vectors = {}, dict(Tint=list(row['tint']) + [1])
    if kind in ('solid', 'masked', 'blend', 'translucent'):
        numbers.update(Roughness=row['roughness'], Metallic=row['metallic'], Glow=1. if 'E' in pictures else 0.,
                       UseMask=0.)
        look = row.get('look')
        if look:
            pictures.update(Mask=TEX + '/' + look['mask'])
            if 'N' not in row.get('flipbook', {}):
                pictures['N'] = TEX + '/' + look['relief']
            numbers.update(UseMask=1., AO=look['ao'])
            if look.get('second'):
                pictures['N2'] = TEX + '/' + look['second']['relief']
    flip = row.get('flipbook', {})
    scroll = row.get('scroll')
    if scroll:
        slot = 'N' if 'bump' in scroll[2] or 'normal' in scroll[2] or kind in ('water', 'refract') else 'D'
        if kind == 'water':
            vectors['_scroll'] = scroll[:2]
        else:
            numbers.update({'SX' + slot: scroll[0], 'SY' + slot: scroll[1]})
    for slot, grid in flip.items():
        for suffix in ('12' if kind == 'water' else slot):
            numbers.update({'Cols' + suffix: grid['cols'], 'Rows' + suffix: grid['rows'],
                            'Frames' + suffix: grid['frames'], 'Fps' + suffix: grid['fps']})
    pulse = row.get('pulse')
    if pulse and pulse['var'].split('[')[0] in ('$alpha', '$selfillumtint', '$color'):
        numbers.update(PulseMin=pulse['min'], PulseMax=pulse['max'], PulseRate=1. / pulse['period'])
    if kind == 'water':
        fog = [float(x) for x in str(params.get('$fogcolor', '{30 42 37}')).strip('[]{} ').split()]
        vectors['FogColor'] = [(v / 255.) ** 2.2 for v in fog] + [1]
        reflect = str(params.get('$reflecttint', '[1 1 1]')).strip('[]{} ').split()
        numbers['Reflect'] = number(params.get('$reflectamount'), 1.) * sum(map(float, reflect)) / 3
        numbers['Refraction'] = 1. + .035 * number(params.get('$refractamount'), 1.)
        numbers['Depth'] = max(2.54 * (number(params.get('$fogend'), 250.) - number(params.get('$fogstart'))), 50.)
        for i, default in ((1, (.02, .02)), (2, (-.02, .015))):
            key = '$scroll%d' % i
            v = [float(x) for x in str(params[key]).strip('[]{} ').split()[:2]] if key in params else default
            numbers.update({'SX%d' % i: v[0], 'SY%d' % i: v[1]})
        vectors.pop('_scroll', None)
    if kind == 'refract':
        numbers['Refraction'] = 1. + .5 * min(abs(number(params.get('$refractamount'), .1)), .4)
    return pictures, numbers, vectors


def instances(manifest, masters, on_models):
    done = 0
    for name, row in sorted(manifest['assets'].items()):
        if row['type'] != 'material' or lib.does_asset_exist(MATS + '/' + name):
            continue
        kind = parent_of(row, name in on_models)
        inst = tools.create_asset(name, MATS, u.MaterialInstanceConstant, u.MaterialInstanceConstantFactoryNew())
        edit.set_material_instance_parent(inst, masters[kind])
        pictures, numbers, vectors = settings(row, kind)
        for slot, path in pictures.items():
            texture = lib.load_asset(path)
            if not texture:
                raise RuntimeError('Missing texture ' + path)
            edit.set_material_instance_texture_parameter_value(inst, slot, texture)
        for key, value in numbers.items():
            edit.set_material_instance_scalar_parameter_value(inst, key, float(value))
        for key, value in vectors.items():
            edit.set_material_instance_vector_parameter_value(inst, key, u.LinearColor(*value))
        if kind in ('masked', 'unlit_masked'):
            over = inst.get_editor_property('base_property_overrides')
            over.set_editor_property('override_opacity_mask_clip_value', True)
            over.set_editor_property('opacity_mask_clip_value', float(row['cutoff'] or .25))
            inst.set_editor_property('base_property_overrides', over)
        save(inst)
        done += 1
        if done % 100 == 0:
            u.SystemLibrary.collect_garbage()
            say('instances', done)
    say('instances new', done)


def see_through(manifest, label, on_models):
    row = manifest['assets'].get(label)
    return bool(row) and MASTERS[parent_of(row, label in on_models)][1] in ('BLEND_TRANSLUCENT', 'BLEND_ADDITIVE')


def props(manifest, on_models):
    """The original meshes and their rounded twins."""
    files = {}
    for name, row in manifest['assets'].items():
        if row['type'] != 'model':
            continue
        for asset, glb in [(name, row['glb'])] + ([(row['smooth']['asset'], row['smooth']['glb'])]
                                                  if row.get('smooth') else []):
            if not lib.does_asset_exist(PROPS + '/' + asset):
                files.setdefault(glb, []).append(asset)
    for glb, names in sorted(files.items()):
        staging = PROPS + '/_Import'
        lib.delete_directory(staging)
        made = import_files([(base / glb, None)], staging)[0]
        meshes = {a.get_name(): a for a in made if isinstance(a, u.StaticMesh)}
        for name in names:
            mesh = meshes.get(name)
            if not mesh:
                raise RuntimeError('Missing imported mesh %s of %s' % (name, glb))
            clear = False
            for i, slot in enumerate(mesh.get_editor_property('static_materials')):
                label = str(slot.get_editor_property('imported_material_slot_name'))
                if not lib.does_asset_exist(MATS + '/' + label):
                    raise RuntimeError('Slot without material %s %s' % (name, label))
                mesh.set_material(i, lib.load_asset(MATS + '/' + label))
                clear = clear or see_through(manifest, label, on_models)
            if clear:
                nanite = mesh.get_editor_property('nanite_settings')
                nanite.enabled = False
                mesh.set_editor_property('nanite_settings', nanite)
            save(mesh)
            if not lib.rename_asset(mesh.get_path_name().split('.')[0], PROPS + '/' + name):
                raise RuntimeError('Could not move ' + name)
        # Only the grey placeholder materials of the GLB are left.
        lib.delete_directory(staging)
        u.SystemLibrary.collect_garbage()
        say('props', glb, len(names))


def trial(manifest, materials_, models_):
    """A small cut of the manifest: a few materials of every class, few models."""
    assets = manifest['assets']
    by_class = {}
    for name, row in sorted(assets.items(), key=lambda r: (-r[1]['used'], r[0])):
        if row['type'] == 'material':
            by_class.setdefault(row['class'], []).append(name)
    queue = [n for i in range(materials_) for c in sorted(by_class) for n in by_class[c][i:i + 1]]
    keep = set(queue[:materials_])
    rows = sorted((r for r in assets.items() if r[1]['type'] == 'model'),
                  key=lambda r: (not r[1].get('smooth'), -r[1]['used'], r[0]))[:models_]
    for name, row in rows:
        keep.add(name)
        keep.update(row['slots'])
    manifest['assets'] = {n: assets[n] for n in keep}
    used = set()
    for row in manifest['assets'].values():
        used.update(row.get('textures', {}).values())
    manifest['textures'] = {n: manifest['textures'][n] for n in used}


# --- foliage twins of leaves (Private/LeafLook/list.json) --------------------

LEAF = '/Game/LeafLook'
# Normals leave the middle of the crown and lean up, so the sun and the sky
# reach a card whichever side the camera sees. A world space normal is not
# flipped on back faces.
LEAF_NORMAL = r"""
float3 out_ = normalize(WP - Centre + float3(0, 0, .01));
return normalize(lerp(out_, float3(0, 0, 1), Up));
"""
# The phase changes slowly over a crown: cards sway, they do not tear.
LEAF_WIND = r"""
float phase = dot(WP, float3(.021, .017, .013));
float s = sin(T * 1.7 + phase), f = sin(T * 3.1 + phase * 2.3);
return float3(.9 * s + .25 * f, .45 * s, .3 * f) * Amp;
"""


def foliage_master(white):
    g = Graph('M_Shared_Foliage', 'BLEND_MASKED', LEAF)
    m = g.material
    m.set_editor_property('shading_model', u.MaterialShadingModel.MSM_TWO_SIDED_FOLIAGE)
    m.set_editor_property('tangent_space_normal', False)
    m.set_editor_property('used_with_instanced_static_meshes', True)
    m.set_editor_property('max_world_position_offset_displacement', 6.)
    d = g.sample('D', white, 'COLOR')
    colour = g.mul(g.mul((d, 'RGB'), g.vector('Tint', (1, 1, 1, 1))), g.scalar('Gain', 1))
    g.out(colour, 'BASE_COLOR')
    g.out(g.mul(colour, g.scalar('Transmission', .3)), 'SUBSURFACE_COLOR')
    g.out((d, 'A'), 'OPACITY_MASK')
    g.out(g.scalar('Roughness', .85), 'ROUGHNESS')
    g.out(g.const(.15), 'SPECULAR')
    where = (g.node('WorldPosition', world_position_shader_offset=
                    u.WorldPositionIncludedOffsets.WPT_EXCLUDE_ALL_SHADER_OFFSETS), '')
    g.out(g.custom(LEAF_NORMAL, 3, [('WP', where), ('Centre', (g.node('ObjectPositionWS'), '')),
                                    ('Up', g.scalar('Up', .6))]), 'NORMAL')
    g.out(g.custom(LEAF_WIND, 3, [('WP', where), ('T', (g.node('Time', -1500), '')),
                                  ('Amp', g.scalar('Wind', 1.5))]), 'WORLD_POSITION_OFFSET')
    if not u.AshenMaterialLibrary.ensure_nanite_usage(m):
        raise RuntimeError('Could not set Nanite usage')
    save(m)
    return m


def import_foliage():
    """One instance in /Game/LeafLook per listed material, at the same path
    below it. The originals stay; AshenLookMats.h swaps at load."""
    rows = json.loads((base / 'LeafLook/list.json').read_text())
    index = base / 'LeafLook/instances.txt'
    index.unlink(missing_ok=True)
    lib.delete_directory(LEAF)
    white = lib.load_asset('/Engine/EngineResources/WhiteSquareTexture')
    parent = foliage_master(white)
    done, missing = [], []
    for asset, row in sorted(rows.items()):
        texture = lib.load_asset(row['d']) if lib.does_asset_exist(row['d']) else None
        if not texture or not lib.does_asset_exist(asset):
            missing.append(asset)
            continue
        folder, name = asset.replace('/Game/', LEAF + '/', 1).rsplit('/', 1)
        inst = tools.create_asset(name, folder, u.MaterialInstanceConstant, u.MaterialInstanceConstantFactoryNew())
        edit.set_material_instance_parent(inst, parent)
        edit.set_material_instance_texture_parameter_value(inst, 'D', texture)
        edit.set_material_instance_vector_parameter_value(inst, 'Tint', u.LinearColor(*row['tint'], 1))
        for key, value in (('Gain', 'gain'), ('Transmission', 'transmission'), ('Up', 'up'),
                           ('Wind', 'wind_cm'), ('Roughness', 'roughness')):
            edit.set_material_instance_scalar_parameter_value(inst, key, float(row[value]))
        over = inst.get_editor_property('base_property_overrides')
        over.set_editor_property('override_opacity_mask_clip_value', True)
        over.set_editor_property('opacity_mask_clip_value', float(row['cutoff']))
        inst.set_editor_property('base_property_overrides', over)
        save(inst)
        done.append(asset)
    index.write_text(''.join(a + '\n' for a in done))
    for asset in missing:
        say('leaf missing', asset)
    say('READY leaves', len(done), 'missing', len(missing))


def import_library():
    manifest = json.loads((base / 'SharedMeta/manifest.json').read_text())
    if os.environ.get('RB_SHARED_LIMIT'):
        trial(manifest, *map(int, os.environ['RB_SHARED_LIMIT'].split(',')))
    files = {n: (base / t['file'], t['kind']) for n, t in manifest['textures'].items()}
    for row in manifest['assets'].values():
        for spec in (row.get('look'), (row.get('look') or {}).get('second')):
            if spec:
                files[spec['mask']] = (base / 'SharedLook/textures' / (spec['mask'] + '.png'), 'M')
                files[spec['relief']] = (base / 'SharedLook/textures' / (spec['relief'] + '.png'), 'N')
    for spec in (base / 'SharedLook').glob('*.png'):
        files['T_shared_' + spec.stem] = (spec, 'M')
    textures(files)
    white = lib.load_asset('/Engine/EngineResources/WhiteSquareTexture')
    flat = lib.load_asset('/Engine/EngineMaterials/DefaultNormal')
    masks = lib.load_asset(TEX + '/T_shared_macro')
    if not lib.does_asset_exist(TEX + '/T_shared_macro'):
        raise RuntimeError('No T_shared_macro')
    masters = {key: master(key, *spec, white, flat, masks) for key, spec in MASTERS.items()}
    on_models = {s for r in manifest['assets'].values() if r['type'] == 'model' for s in r['slots']}
    instances(manifest, masters, on_models)
    props(manifest, on_models)
    say('READY', len(manifest['assets']), 'textures', len(files))
if __name__ == '__main__':
    try:
        import_foliage() if os.environ.get('RB_LEAVES') == '1' else import_library()
    except Exception:
        say(traceback.format_exc())
        raise
