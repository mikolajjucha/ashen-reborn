"""Create /Game/<Tag>Look: base materials and one instance per map material.

Counterpart of l00_look_mats_import.py for the maps after L00 (data from
Tools/map_look_mats.py). Adds parallax in the grooves, detail that follows the
texture instead of the world axes, two-texture terrain and dithered painted
shadows. Instances keep the names of the imported materials; the game swaps
them by name (AshenLookMats.h). The imported <Tag>Materials are only read.

RB_OBJECTS=1 makes /Game/ObjLook instead: the same material for entities, break
parts and crates of every map (data from Tools/object_look.py). Those move, so
it has no floor grime and its broad variation follows the texture.
"""
import json
import os
import traceback
from pathlib import Path

import unreal as u

OBJECTS = os.environ.get('RB_OBJECTS') == '1'
tag = 'Obj' if OBJECTS else os.environ.get('RB_TAG', 'L01')
base = Path(os.environ['RB_BASE']) / (tag + 'Look')
out = Path(os.environ['RB_OUT'])
if Path(u.Paths.convert_relative_path_to_full(u.Paths.project_dir())).resolve() != Path(__file__).resolve().parents[2]:
    raise RuntimeError('wrong project')

ROOT = '/Game/%sLook' % tag
tools = u.AssetToolsHelpers.get_asset_tools()
edit = u.MaterialEditingLibrary
lib = u.EditorAssetLibrary

# Explicit mip levels: Nanite shades without pixel quads.
PARALLAX = r'''
float dist = length(WP - Cam);
float fade = saturate((1100.0 - dist) / 500.0);
// Seen = share of this layer; below 0.15 BLEND never shows it.
if (fade * Depth <= 0.01 || Seen <= 0.15) return UV;
float3 view = normalize(View);
float2 slide = view.xy / max(abs(view.z), 0.35) * Depth * fade / Size;
float w, h;
HeightMap.GetDimensions(w, h);
float lod = max(log2(dist * 0.0011 * w / Size.x), 0.0);
const int Steps = 8;
float last = 0.0, lastGap = 0.0;
for (int i = 0; i <= Steps; ++i)
{
    float deep = i / (float)Steps;
    float gap = deep - (1.0 - Texture2DSampleLevel(HeightMap, HeightMapSampler, UV - slide * deep, lod).a);
    if (gap >= 0.0)
    {
        deep = i == 0 ? 0.0 : lerp(last, deep, saturate(-lastGap / max(gap - lastGap, 1e-4)));
        return UV - slide * deep;
    }
    last = deep;
    lastGap = gap;
}
return UV - slide;
'''

HLSL = r'''
float3 an = abs(WN);
float2 planar = an.z > max(an.x, an.y) ? WP.xy : (an.x > an.y ? WP.yz : WP.xz);
float dist = length(WP - Cam);

// Broad variation over several metres hides the texture repeat.
float3 m1 = Texture2DSampleLevel(Macro, MacroSampler, planar / 1700.0, 0).rgb;
float3 m2 = Texture2DSampleLevel(Macro, MacroSampler, float2(WP.x + WP.z * 0.7, WP.y - WP.z * 0.4) / 530.0, 0).rgb;
float broad = (m1.r - 0.5) + (m2.g - 0.5) * 0.6;

// Surface grain in two sizes, along the fibres of the texture.
float2 cm = UV * Size;
float sa, ca;
sincos(Angle, sa, ca);
float2 along = float2(cm.x * ca + cm.y * sa, cm.y * ca - cm.x * sa);
float tile = Tile;
along /= tile;
if (DetailScale > 0.0)
{
    // The game's own $detail, laid as the game lays it.
    along = UV * DetailScale;
    tile = Size.x / DetailScale;
    sa = 0.0;
    ca = 1.0;
}
float lod = log2(max(dist * 0.0011 * 512.0 / tile, 1.0));
float3 big = Texture2DSampleLevel(Detail, DetailSampler, along / 3.1, max(lod - 1.63, 0.0)).rgb;
float3 fine = Texture2DSampleLevel(Detail, DetailSampler, along, lod).rgb;
float near1 = saturate((2200.0 - dist) / 1400.0);
float near2 = saturate((900.0 - dist) / 600.0);
// One size only for the game's own picture: enlarged it turns into stripes.
if (DetailScale > 0.0) { big = 0.5; fine.rg = lerp(0.5, fine.rg, 0.5); }
float2 bump = ((big.rg * 2.0 - 1.0) * 0.6 * near1 + (fine.rg * 2.0 - 1.0) * near2) * DetailNormal;
bump = float2(bump.x * ca - bump.y * sa, bump.y * ca + bump.x * sa);
float tone = (big.b - 0.5) * 0.8 * near1 + (fine.b - 0.5) * near2;

// Close up the game's picture runs out of texels (0: one per pixel, 1: one per
// 8 x 8) and blurs; there the grain takes over.
float blurred = saturate(log2(max(abs(GX.x * GY.y - GX.y * GY.x) * Texels, 1e-9)) / -6.0);
bump *= 1.0 + 1.6 * blurred;
tone *= 1.0 + 3.5 * blurred;

// Floor proximity: two slices of the atlas, bilinear inside each slice.
float3 g = (WP - FloorOrigin) / FloorCell - float3(0, 0, 0.5);
float2 gxy = clamp(g.xy, 0.5, FloorCells.xy - 0.5);
float z0 = fmod(max(floor(g.z), 0), FloorCells.z);
float z1 = fmod(z0 + 1, FloorCells.z);
float2 s0 = float2(fmod(z0, Columns), floor(z0 / Columns));
float2 s1 = float2(fmod(z1, Columns), floor(z1 / Columns));
float2 atlas = float2(Columns, Rows) * FloorCells.xy;
float low = lerp(Texture2DSampleLevel(Floor, FloorSampler, (s0 * FloorCells.xy + gxy) / atlas, 0).r,
                 Texture2DSampleLevel(Floor, FloorSampler, (s1 * FloorCells.xy + gxy) / atlas, 0).r,
                 saturate(frac(g.z)));
// Grime belongs on walls, not on the ground itself.
float wall = 1.0 - saturate(an.z * 1.6 - 0.3);

float cavity = Mask.r;
float patchiness = saturate((m2.b - 0.42) * 3.0);
float damp = saturate(Mask.b * (0.35 + 0.65 * low) + patchiness * 0.45 * low - 0.28) * 1.5;
damp = saturate(damp) * Wet * (0.35 + 0.65 * low);

float rough = Mask.g + broad * 0.14 - tone * 0.18;
rough = lerp(rough, max(rough * 0.6, 0.4), damp);
OutRough = clamp(rough, 0.34, 0.96);

float3 n = NC;
n.xy += bump * (1.0 - 0.5 * damp);
OutNormal = normalize(n);

OutAO = 1.0 - AO * cavity;
OutMetal = Metal * (1.0 - 0.45 * saturate(Mask.g * 2.0 - 0.8));

float shade = (1.0 + broad * 0.20) * (1.0 + tone * ToneAmount * 3.0) * (1.0 - 0.45 * AO * cavity) * Gain;
shade *= 1.0 - 0.12 * damp - 0.16 * low * wall * (0.5 + patchiness * 0.5);
return DC * Tint * shade;
'''


def without(code, start, end, new):
    """The code with everything from start up to end replaced."""
    a = code.index(start)
    return code[:a] + new + code[code.index(end, a):]


# Objects: nothing may depend on the place in the world but the distance.
OBJECT_HLSL = without(HLSL, 'float3 an =', 'float dist', 'float2 planar = UV * Size;\n')
OBJECT_HLSL = without(OBJECT_HLSL, 'float3 m2 =', 'float broad', 'float3 m2 = Texture2DSampleLevel(Macro, MacroSampler, '
                      'float2(planar.x - planar.y * 0.4, planar.y + planar.x * 0.7) / 530.0, 0).rgb;\n')
OBJECT_HLSL = without(OBJECT_HLSL, '// Floor proximity', 'float cavity', r'''
float low = 0.0;
float wall = 0.0;

''')

# The stones of one layer rise through the other instead of cross-fading.
BLEND = r'''
float edge = 4.0 * A * (1.0 - A);
float a = (1.0 - A) + HA * edge * 0.7;
float b = A + HB * edge * 0.7;
float top = max(a, b) - 0.22;
a = max(a - top, 0.0);
b = max(b - top, 0.0);
return b / (a + b);
'''

DITHER = r'''
float2 p = Parameters.SvPosition.xy + (View.StateFrameIndexMod8) * 5.588238;
float noise = frac(52.9829189 * frac(dot(p, float2(0.06711056, 0.00583715))));
return lerp(Alpha, Alpha + noise - 0.5, Soft);
'''


def say(*args):
    msg = ' '.join(map(str, args))
    u.log(tag + 'Look ' + msg)
    with (out / 'report').open('a') as f:
        print(msg, file=f)


def textures(rows):
    """Import (file, asset name, kind) together; far faster than one by one."""
    tasks = []
    for path, name, _ in rows:
        task = u.AssetImportTask()
        task.filename = str(path)
        task.destination_path = ROOT + '/Textures'
        task.destination_name = name
        task.automated = True
        task.replace_existing = True
        task.save = False
        tasks.append(task)
    tools.import_asset_tasks(tasks)
    done = {}
    packing = u.TextureCompressionSettings
    for _, name, kind in rows:
        t = lib.load_asset(ROOT + '/Textures/' + name)
        if not isinstance(t, u.Texture2D):
            raise RuntimeError('Missing texture ' + name)
        t.set_editor_property('srgb', kind == 'D')
        if kind != 'D':
            t.set_editor_property('compression_settings', packing.TC_NORMALMAP if kind == 'N' else packing.TC_MASKS)
        # The files hold glTF (+Y up) normals.
        t.set_editor_property('flip_green_channel', kind == 'N')
        t.set_editor_property('lod_group', u.TextureGroup.TEXTUREGROUP_WORLD_NORMAL_MAP if kind == 'N'
                              else u.TextureGroup.TEXTUREGROUP_WORLD)
        if not lib.save_loaded_asset(t, False):
            raise RuntimeError('Could not save ' + name)
        done[name] = t
    return done


def original(row):
    path = '/Game/%sMaterials/%s/%s/Textures/%s_D' % (tag, row['group'], row['group'], row['texture'])
    t = lib.load_asset(path)
    if not isinstance(t, u.Texture2D):
        raise RuntimeError('Missing imported texture ' + path)
    return t


SCALARS = (('Tile', 'tile'), ('DetailNormal', 'detail_normal'), ('ToneAmount', 'detail_tone'), ('Wet', 'wet'),
           ('AO', 'ao'), ('Angle', 'angle'), ('Metal', 'metal'), ('Gain', 'gain'), ('DetailScale', 'detail_scale'))


def master(name, masked, blend, sample, floor, shared):
    path = ROOT + '/' + name
    material = tools.create_asset(name, ROOT, u.Material, u.MaterialFactoryNew())
    material.set_editor_property('two_sided', True)
    material.set_editor_property('blend_mode', u.BlendMode.BLEND_MASKED if masked else u.BlendMode.BLEND_OPAQUE)
    kinds = u.MaterialSamplerType
    kind_of = u.CustomMaterialOutputType
    props = u.MaterialProperty
    spot = [0]

    def node(cls, x, **values):
        spot[0] += 90
        n = edit.create_material_expression(material, cls, x, spot[0] - 1200)
        for key, value in values.items():
            n.set_editor_property(key, value)
        return n

    def wire(source, output, target, pin):
        if not edit.connect_material_expressions(source, output, target, pin):
            raise RuntimeError('Could not wire %s.%s' % (name, pin))

    def custom(code, kind, inputs, extra=()):
        c = node(u.MaterialExpressionCustom, -300, code=code, output_type=kind)
        pins, more = [], []
        for key, _, _ in inputs:
            pin = u.CustomInput()
            pin.set_editor_property('input_name', key)
            pins.append(pin)
        c.set_editor_property('inputs', pins)
        for key, value in extra:
            o = u.CustomOutput()
            o.set_editor_property('output_name', key)
            o.set_editor_property('output_type', value)
            more.append(o)
        if more:
            c.set_editor_property('additional_outputs', more)
        for key, source, output in inputs:
            wire(source, output, c, key)
        return c

    def scalar(key, value):
        return node(u.MaterialExpressionScalarParameter, -1100, parameter_name=key, default_value=float(value))

    wp = node(u.MaterialExpressionWorldPosition, -1500)
    cam = node(u.MaterialExpressionCameraPositionWS, -1500)
    normal = node(u.MaterialExpressionVertexNormalWS, -1500)
    uv = node(u.MaterialExpressionTextureCoordinate, -1700)
    ddx, ddy = node(u.MaterialExpressionDDX, -1500), node(u.MaterialExpressionDDY, -1500)
    wire(uv, '', ddx, '')
    wire(uv, '', ddy, '')
    view = node(u.MaterialExpressionTransform, -1500,
                transform_source_type=u.MaterialVectorCoordTransformSource.TRANSFORMSOURCE_WORLD,
                transform_type=u.MaterialVectorCoordTransform.TRANSFORM_TANGENT)
    wire(node(u.MaterialExpressionCameraVectorWS, -1700), '', view, '')
    pair = node(u.MaterialExpressionAppendVector, -1300)
    wire(scalar('SizeU', 300), '', pair, 'A')
    wire(scalar('SizeV', 300), '', pair, 'B')
    obj = u.MaterialExpressionTextureObjectParameter
    whole = node(u.MaterialExpressionConstant, -1500, r=1.)
    vertex = node(u.MaterialExpressionVertexColor, -1500) if blend else None

    def layer(suffix):
        seen = (whole, '')
        if blend:
            seen = (vertex, 'A')
            if not suffix:
                rest = node(u.MaterialExpressionOneMinus, -1400)
                wire(vertex, 'A', rest, '')
                seen = (rest, '')
        height = node(obj, -1300, parameter_name='Mask' + suffix, texture=sample['Mask'],
                      sampler_type=kinds.SAMPLERTYPE_MASKS)
        moved = custom(PARALLAX, kind_of.CMOT_FLOAT2, [
            ('UV', uv, ''), ('HeightMap', height, ''), ('View', view, ''), ('WP', wp, ''), ('Cam', cam, ''),
            ('Size', pair, ''), ('Depth', scalar('Depth' + suffix, 0), ''), ('Seen',) + seen])
        found = [moved]
        for key, tex, kind in (('D', sample['D'], kinds.SAMPLERTYPE_COLOR),
                               ('N', sample['N'], kinds.SAMPLERTYPE_NORMAL),
                               ('Mask', sample['Mask'], kinds.SAMPLERTYPE_MASKS)):
            t = node(u.MaterialExpressionTextureSampleParameter2D, -800, parameter_name=key + suffix, texture=tex,
                     sampler_type=kind, mip_value_mode=u.TextureMipValueMode.TMVM_DERIVATIVE)
            wire(moved, '', t, 'Coordinates')
            wire(ddx, '', t, 'DDX(UVs)')
            wire(ddy, '', t, 'DDY(UVs)')
            found.append(t)
        return found

    moved, d, n, mk = layer('')
    colour, bent, mask = (d, 'RGB'), (n, 'RGB'), (mk, 'RGBA')
    values = {key: (scalar(key, 1), '') for key, _ in SCALARS}
    if blend:
        _, d2, n2, mk2 = layer('2')
        weight = custom(BLEND, kind_of.CMOT_FLOAT1, [('A', vertex, 'A'), ('HA', mk, 'A'), ('HB', mk2, 'A')])

        def mix(a, b):
            m = node(u.MaterialExpressionLinearInterpolate, -500)
            wire(a[0], a[1], m, 'A')
            wire(b[0], b[1], m, 'B')
            wire(weight, '', m, 'Alpha')
            return m, ''
        colour, bent, mask = mix(colour, (d2, 'RGB')), mix(bent, (n2, 'RGB')), mix(mask, (mk2, 'RGBA'))
        for key in ('Wet', 'AO', 'Gain', 'DetailNormal', 'ToneAmount'):
            values[key] = mix(values[key], (scalar(key + '2', 1), ''))
    inputs = [('WP', wp, ''), ('WN', normal, ''), ('Cam', cam, ''), ('UV', moved, ''), ('Size', pair, ''),
              ('DC',) + colour, ('NC',) + bent, ('Mask',) + mask]
    for key, tex in (('Detail', 'stone'), ('Macro', 'macro')) + ((('Floor', 'floor'),) if floor else ()):
        inputs.append((key, node(obj, -1100, parameter_name=key, texture=shared[tex],
                                 sampler_type=kinds.SAMPLERTYPE_MASKS), ''))
    inputs += [(key,) + value for key, value in values.items()]
    inputs.append(('Tint', node(u.MaterialExpressionVectorParameter, -1100, parameter_name='Tint',
                                default_value=u.LinearColor(1, 1, 1, 1)), ''))
    for key, value in (('FloorOrigin', floor['origin']), ('FloorCell', floor['cell']),
                       ('FloorCells', floor['cells'])) if floor else ():
        inputs.append((key, node(u.MaterialExpressionConstant3Vector, -1100,
                                 constant=u.LinearColor(value[0], value[1], value[2], 1)), ''))
    for key, value in (('Columns', floor['columns']), ('Rows', floor['rows'])) if floor else ():
        inputs.append((key, node(u.MaterialExpressionConstant, -1100, r=float(value)), ''))
    inputs += [('GX', ddx, ''), ('GY', ddy, ''), ('Texels', scalar('Texels', 1048576), '')]
    final = custom(HLSL if floor else OBJECT_HLSL, kind_of.CMOT_FLOAT3, inputs, (
        ('OutRough', kind_of.CMOT_FLOAT1), ('OutNormal', kind_of.CMOT_FLOAT3),
        ('OutAO', kind_of.CMOT_FLOAT1), ('OutMetal', kind_of.CMOT_FLOAT1)))
    links = [(final, '', props.MP_BASE_COLOR), (final, 'OutRough', props.MP_ROUGHNESS),
             (final, 'OutNormal', props.MP_NORMAL), (final, 'OutAO', props.MP_AMBIENT_OCCLUSION),
             (final, 'OutMetal', props.MP_METALLIC),
             (node(u.MaterialExpressionConstant, -300, r=.5), '', props.MP_SPECULAR)]
    if masked:
        # Unmoved UV: Nanite evaluates the mask while rasterising, and the
        # parallax steps do not belong there.
        cut = node(u.MaterialExpressionTextureSampleParameter2D, -800, parameter_name='D', texture=sample['D'],
                   sampler_type=kinds.SAMPLERTYPE_COLOR, mip_value_mode=u.TextureMipValueMode.TMVM_DERIVATIVE)
        wire(uv, '', cut, 'Coordinates')
        wire(ddx, '', cut, 'DDX(UVs)')
        wire(ddy, '', cut, 'DDY(UVs)')
        links.append((custom(DITHER, kind_of.CMOT_FLOAT1, [('Alpha', cut, 'A'), ('Soft', scalar('Soft', 0), '')]),
                      '', props.MP_OPACITY_MASK))
    for source, output, target in links:
        if not edit.connect_material_property(source, output, target):
            raise RuntimeError('Could not wire output %s of %s' % (output, name))
    if not u.AshenMaterialLibrary.ensure_nanite_usage(material):
        raise RuntimeError('Could not set Nanite usage')
    if not lib.save_loaded_asset(material, False):
        raise RuntimeError('Could not save ' + name)
    return material



def instance(row, parent, pictures, numbers):
    inst = tools.create_asset(row['name'], ROOT + '/Instances', u.MaterialInstanceConstant,
                              u.MaterialInstanceConstantFactoryNew())
    edit.set_material_instance_parent(inst, parent)
    numbers = dict({key: row[field] for key, field in SCALARS},
                   SizeU=row['size'][0], SizeV=row['size'][1], Depth=row['depth'], **numbers)
    if row['cutoff'] is not None:
        numbers['Soft'] = 1. if row['soft'] else 0.
        over = inst.get_editor_property('base_property_overrides')
        over.set_editor_property('override_opacity_mask_clip_value', True)
        over.set_editor_property('opacity_mask_clip_value', .5 if row['soft'] else float(row['cutoff']))
        inst.set_editor_property('base_property_overrides', over)
    for key, value in pictures.items():
        edit.set_material_instance_texture_parameter_value(inst, key, value)
    for key, value in numbers.items():
        edit.set_material_instance_scalar_parameter_value(inst, key, float(value))
    edit.set_material_instance_vector_parameter_value(inst, 'Tint', u.LinearColor(*row['tint'], 1))
    if not lib.save_loaded_asset(inst, False):
        raise RuntimeError('Could not save ' + row['name'])


def objects(spec):
    """/Game/ObjLook: pictures of the shared library (/Game/SharedTex) or of this folder."""
    files = {}
    for row in spec['materials']:
        for name, kind in ((row['colour'], 'D'), (row['mask'], 'M'), (row['relief'], 'N')):
            path = base / ('SharedTex' if kind == 'D' else 'SharedLook/textures') / (name + '.png')
            if row['own'] and path.is_file():
                files[name] = (path, name, kind)
        name = 'T_shared_detail_' + row['detail']
        if not lib.does_asset_exist('/Game/SharedTex/' + name):
            files[name] = (base / 'SharedLook' / ('detail_%s.png' % row['detail']), name, 'M')
    queue = list(files.values())
    for at in range(0, len(queue), 80):
        textures(queue[at:at + 80])
        u.SystemLibrary.collect_garbage()
    say('textures', len(files))

    def texture(name):
        folder = ROOT + '/Textures/' if name in files else '/Game/SharedTex/'
        t = lib.load_asset(folder + name)
        if not isinstance(t, u.Texture2D):
            raise RuntimeError('Missing texture ' + folder + name)
        return t
    first = spec['materials'][0]
    sample = dict(D=texture(first['colour']), N=texture(first['relief']), Mask=texture(first['mask']))
    shared = dict(stone=texture('T_shared_detail_stone'), macro=texture('T_shared_macro'))
    masters = [master(name, masked, False, sample, None, shared)
               for name, masked in (('M_ObjLook', False), ('M_ObjLook_Masked', True))]
    for count, row in enumerate(spec['materials']):
        instance(row, masters[row['cutoff'] is not None],
                 dict(Detail=texture('T_shared_detail_' + row['detail']), D=texture(row['colour']),
                      N=texture(row['relief']), Mask=texture(row['mask'])), dict(Texels=row['texels']))
        if count % 100 == 99:
            u.SystemLibrary.collect_garbage()
    say('READY', len(spec['materials']), 'textures', len(files))


def world(spec):
    names = {}
    for row in spec['materials']:
        for one in filter(None, (row, row['second'])):
            names[one['texture']] = one
    files = [(base / ('detail_%s.png' % k), 'T_Detail_' + k, 'M') for k in spec['details']]
    files += [(base / 'macro.png', 'T_Macro', 'M'), (base / 'floor.png', 'T_Floor', 'M')]
    files += [(base / 'textures' / ('%s_%s.png' % (t, k)), '%s_%s' % (t, k), k) for t in names for k in 'MN']
    made = textures(files)
    shared = {k: made['T_Detail_' + k] for k in spec['details']}
    shared.update(macro=made['T_Macro'], floor=made['T_Floor'])
    # A map may have no material with a look (L06_A, L06_C): no masters then.
    first = next(iter(spec['materials']), None)
    masters = {}
    if first:
        sample = dict(D=original(first), N=made[first['texture'] + '_N'], Mask=made[first['texture'] + '_M'])
        for key, name, masked, blend in (('solid', 'M_MapLook', False, False), ('masked', 'M_MapLook_Masked', True, False),
                                         ('blend', 'M_MapLook_Blend', False, True)):
            masters[key] = master(name, masked, blend, sample, spec['floor'], shared)
    for row in spec['materials']:
        masked = row['cutoff'] is not None
        numbers = {}
        pictures = dict(Detail=shared[row['detail']])
        for suffix, one in (('', row), ('2', row['second'])):
            if not one:
                continue
            pictures.update({'D' + suffix: original(one), 'N' + suffix: made[one['texture'] + '_N'],
                             'Mask' + suffix: made[one['texture'] + '_M']})
            if suffix:
                numbers.update(Depth2=one['depth'], Wet2=one['wet'], AO2=one['ao'], Gain2=one['gain'],
                               DetailNormal2=one['detail_normal'], ToneAmount2=one['detail_tone'])
        numbers['Texels'] = row.get('texels', row['pixels'] ** 2)
        instance(row, masters['blend' if row['second'] else 'masked' if masked else 'solid'], pictures, numbers)
    say('READY', len(spec['materials']), 'textures', len(made))


if __name__ == '__main__':
    try:
        look = json.loads((base / 'spec.json').read_text())
        if lib.does_asset_exist(ROOT + ('/M_ObjLook' if OBJECTS else '/M_MapLook')):
            raise RuntimeError('Not empty: ' + ROOT)
        (objects if OBJECTS else world)(look)
    except Exception:
        say(traceback.format_exc())
        raise
