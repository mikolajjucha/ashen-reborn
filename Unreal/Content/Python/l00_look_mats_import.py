"""Create /Game/L00Look: two base materials and one instance per L00 material.

Instances keep the names of the imported ones; the game swaps them by name.
The imported L00Materials assets are only read.
"""
import json
import os
import traceback
from pathlib import Path

import unreal as u

base = Path(os.environ['RB_BASE']) / 'L00Look'
out = Path(os.environ['RB_OUT'])
if Path(u.Paths.convert_relative_path_to_full(u.Paths.project_dir())).resolve() != Path(__file__).resolve().parents[2]:
    raise RuntimeError('wrong project')

ROOT = '/Game/L00Look'
tools = u.AssetToolsHelpers.get_asset_tools()
edit = u.MaterialEditingLibrary
lib = u.EditorAssetLibrary

# World position is in centimetres. Explicit mip levels: Nanite shades without
# pixel quads, so projected lookups must not rely on screen derivatives.
HLSL = r'''
float3 an = abs(WN);
float2 planar = an.z > max(an.x, an.y) ? WP.xy : (an.x > an.y ? WP.yz : WP.xz);
float dist = length(WP - Cam);

// Broad variation over several metres hides the texture repeat.
float3 m1 = Texture2DSampleLevel(Macro, MacroSampler, planar / 900.0, 0).rgb;
float3 m2 = Texture2DSampleLevel(Macro, MacroSampler, float2(WP.x + WP.z * 0.7, WP.y - WP.z * 0.4) / 370.0, 0).rgb;
float broad = (m1.r - 0.5) + (m2.g - 0.5) * 0.6;

// Fine surface grain, only near the camera.
float fade = saturate((650.0 - dist) / 400.0);
float lod = log2(max(dist * 0.0016 / (Tile / 512.0), 1.0));
float3 fine = Texture2DSampleLevel(Detail, DetailSampler, planar / Tile, lod).rgb;
float2 bump = (fine.rg * 2.0 - 1.0) * DetailNormal * fade;
float tone = (fine.b - 0.5) * fade;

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

float cavity = Mask.r;
float patchiness = saturate((m2.b - 0.42) * 3.0);
float damp = saturate(Mask.b * (0.35 + 0.65 * low) + patchiness * 0.45 * low - 0.28) * 1.5;
damp = saturate(damp) * Wet * (0.35 + 0.65 * low);

float rough = Mask.g + broad * 0.14 - tone * 0.12;
rough = lerp(rough, max(rough * 0.55, 0.36), damp);
OutRough = clamp(rough, 0.3, 0.95);

float3 n = NC;
n.xy = n.xy * Strength + bump * (1.0 - 0.5 * damp);
OutNormal = normalize(n);

OutAO = 1.0 - AO * cavity;
OutMetal = Mask.a;

float shade = (1.0 + broad * 0.16) * (1.0 + tone * ToneAmount * 2.0) * (1.0 - 0.14 * AO * cavity) * (1.0 - 0.10 * damp) * 1.15;
return DC * shade;
'''


def say(*args):
    msg = ' '.join(map(str, args))
    u.log('L00Look ' + msg)
    with (out / 'report').open('a') as f:
        print(msg, file=f)


def texture(name, path, srgb, compression):
    task = u.AssetImportTask()
    task.filename = str(path)
    task.destination_path = ROOT + '/Textures'
    task.destination_name = name
    task.automated = True
    task.replace_existing = True
    task.save = False
    tools.import_asset_tasks([task])
    t = lib.load_asset(ROOT + '/Textures/' + name)
    if not isinstance(t, u.Texture2D):
        raise RuntimeError('Missing texture ' + name)
    t.set_editor_property('srgb', srgb)
    t.set_editor_property('compression_settings', compression)
    if not lib.save_loaded_asset(t, False):
        raise RuntimeError('Could not save ' + name)
    return t


def original(row, suffix):
    path = '/Game/L00Materials/%s/%s/Textures/%s%s' % (row['group'], row['group'], row['texture'], suffix)
    t = lib.load_asset(path)
    if not isinstance(t, u.Texture2D):
        raise RuntimeError('Missing imported texture ' + path)
    return t


def master(name, masked, sample, floor, shared):
    path = ROOT + '/' + name
    material = lib.load_asset(path) if lib.does_asset_exist(path) else \
        tools.create_asset(name, ROOT, u.Material, u.MaterialFactoryNew())
    edit.delete_all_material_expressions(material)
    material.set_editor_property('two_sided', True)
    material.set_editor_property('blend_mode', u.BlendMode.BLEND_MASKED if masked else u.BlendMode.BLEND_OPAQUE)

    def node(cls, x, y, **props):
        n = edit.create_material_expression(material, cls, x, y)
        for key, value in props.items():
            n.set_editor_property(key, value)
        return n

    def param(name, y, tex, kind, cls=u.MaterialExpressionTextureSampleParameter2D):
        return node(cls, -1200, y, parameter_name=name, texture=tex, sampler_type=kind)

    kinds = u.MaterialSamplerType
    d = param('D', -600, sample['D'], kinds.SAMPLERTYPE_COLOR)
    n = param('N', -380, sample['N'], kinds.SAMPLERTYPE_NORMAL)
    mk = param('Mask', -160, sample['Mask'], kinds.SAMPLERTYPE_MASKS)
    obj = u.MaterialExpressionTextureObjectParameter
    detail = param('Detail', 60, shared['stone'], kinds.SAMPLERTYPE_LINEAR_COLOR, obj)
    macro = param('Macro', 200, shared['macro'], kinds.SAMPLERTYPE_LINEAR_COLOR, obj)
    atlas = param('Floor', 340, shared['floor'], kinds.SAMPLERTYPE_LINEAR_COLOR, obj)
    inputs = [('WP', node(u.MaterialExpressionWorldPosition, -900, 480), ''),
              ('WN', node(u.MaterialExpressionVertexNormalWS, -900, 560), ''),
              ('Cam', node(u.MaterialExpressionCameraPositionWS, -900, 640), ''),
              ('DC', d, 'RGB'), ('NC', n, 'RGB'), ('Mask', mk, 'RGBA'),
              ('Detail', detail, ''), ('Macro', macro, ''), ('Floor', atlas, '')]
    y = 720
    for key, value in (('Tile', 70.0), ('DetailNormal', .5), ('ToneAmount', .08), ('Wet', 1.0),
                       ('AO', .5), ('Strength', 1.2)):
        inputs.append((key, node(u.MaterialExpressionScalarParameter, -900, y,
                                 parameter_name=key, default_value=value), ''))
        y += 80
    nx, ny, nz = floor['cells']
    for key, value in (('FloorOrigin', floor['origin']), ('FloorCell', floor['cell']),
                       ('FloorCells', [nx, ny, nz])):
        inputs.append((key, node(u.MaterialExpressionConstant3Vector, -900, y,
                                 constant=u.LinearColor(value[0], value[1], value[2], 1)), ''))
        y += 80
    for key, value in (('Columns', floor['columns']), ('Rows', floor['rows'])):
        inputs.append((key, node(u.MaterialExpressionConstant, -900, y, r=float(value)), ''))
        y += 80

    custom = node(u.MaterialExpressionCustom, -300, 0, code=HLSL,
                  output_type=u.CustomMaterialOutputType.CMOT_FLOAT3)
    pins = []
    for key, _, _ in inputs:
        pin = u.CustomInput()
        pin.set_editor_property('input_name', key)
        pins.append(pin)
    custom.set_editor_property('inputs', pins)
    extra = []
    for key, kind in (('OutRough', u.CustomMaterialOutputType.CMOT_FLOAT1),
                      ('OutNormal', u.CustomMaterialOutputType.CMOT_FLOAT3),
                      ('OutAO', u.CustomMaterialOutputType.CMOT_FLOAT1),
                      ('OutMetal', u.CustomMaterialOutputType.CMOT_FLOAT1)):
        o = u.CustomOutput()
        o.set_editor_property('output_name', key)
        o.set_editor_property('output_type', kind)
        extra.append(o)
    custom.set_editor_property('additional_outputs', extra)
    for key, source, output in inputs:
        if not edit.connect_material_expressions(source, output, custom, key):
            raise RuntimeError('Could not wire input ' + key)
    props = u.MaterialProperty
    for output, target in (('', props.MP_BASE_COLOR), ('OutRough', props.MP_ROUGHNESS),
                           ('OutNormal', props.MP_NORMAL), ('OutAO', props.MP_AMBIENT_OCCLUSION),
                           ('OutMetal', props.MP_METALLIC)):
        if not edit.connect_material_property(custom, output, target):
            raise RuntimeError('Could not wire output ' + (output or 'colour'))
    spec = node(u.MaterialExpressionConstant, -300, 500, r=0.5)
    edit.connect_material_property(spec, '', props.MP_SPECULAR)
    if masked and not edit.connect_material_property(d, 'A', props.MP_OPACITY_MASK):
        raise RuntimeError('Could not wire opacity mask')
    if not u.AshenMaterialLibrary.ensure_nanite_usage(material):
        raise RuntimeError('Could not set Nanite usage')
    if not lib.save_loaded_asset(material, False):
        raise RuntimeError('Could not save ' + name)
    return material


try:
    spec = json.loads((base / 'spec.json').read_text())
    if lib.does_directory_exist(ROOT) and not lib.delete_directory(ROOT):
        raise RuntimeError('Could not clear ' + ROOT)
    masks = u.TextureCompressionSettings.TC_MASKS
    shared = {k: texture('T_Detail_' + k, base / ('detail_%s.png' % k), False, masks)
              for k in ('stone', 'wood', 'metal')}
    shared['macro'] = texture('T_Macro', base / 'macro.png', False, masks)
    shared['floor'] = texture('T_Floor', base / 'floor.png', False, masks)
    masked_textures = {}
    for row in spec['materials']:
        masked_textures[row['name']] = texture(
            row['texture'] + '_M', base / 'masks' / (row['texture'] + '_M.png'), False, masks)
    first = spec['materials'][0]
    sample = dict(D=original(first, '_D'), N=original(first, '_N'), Mask=masked_textures[first['name']])
    masters = {False: master('M_L00Look', False, sample, spec['floor'], shared),
               True: master('M_L00Look_Masked', True, sample, spec['floor'], shared)}
    for row in spec['materials']:
        inst = tools.create_asset(row['name'], ROOT + '/Instances', u.MaterialInstanceConstant,
                                  u.MaterialInstanceConstantFactoryNew())
        masked = row['cutoff'] is not None
        edit.set_material_instance_parent(inst, masters[masked])
        for key, value in (('D', original(row, '_D')), ('N', original(row, '_N')),
                           ('Mask', masked_textures[row['name']]), ('Detail', shared[row['detail']])):
            edit.set_material_instance_texture_parameter_value(inst, key, value)
        for key, field in (('Tile', 'tile'), ('DetailNormal', 'detail_normal'), ('ToneAmount', 'detail_tone'),
                           ('Wet', 'wet'), ('AO', 'ao'), ('Strength', 'strength')):
            edit.set_material_instance_scalar_parameter_value(inst, key, float(row[field]))
        if masked:
            over = inst.get_editor_property('base_property_overrides')
            over.set_editor_property('override_opacity_mask_clip_value', True)
            over.set_editor_property('opacity_mask_clip_value', float(row['cutoff']))
            inst.set_editor_property('base_property_overrides', over)
        if not lib.save_loaded_asset(inst, False):
            raise RuntimeError('Could not save ' + row['name'])
    say('READY', len(spec['materials']))
except Exception:
    say(traceback.format_exc())
    raise
