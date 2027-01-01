"""UE -ExecutePythonScript after the regular water imports. RB_PRIVATE = export root."""
import json
import os
from pathlib import Path
import unreal as u

assets = u.EditorAssetLibrary
edit = u.MaterialEditingLibrary
tools = u.AssetToolsHelpers.get_asset_tools()


def build(folder, suffix, vmt, texture, under=None):
    dest = '/Game/WaterLook/' + folder
    name = 'M_Water' + suffix
    path = dest + '/' + name
    if assets.does_asset_exist(path):
        mat = assets.load_asset(path)
        edit.delete_all_material_expressions(mat)
    else:
        mat = tools.create_asset(name, dest, u.Material, u.MaterialFactoryNew())
    mat.set_editor_property('blend_mode', u.BlendMode.BLEND_TRANSLUCENT)
    mat.set_editor_property('translucency_lighting_mode', u.TranslucencyLightingMode.TLM_SURFACE_PER_PIXEL_LIGHTING)
    mat.set_editor_property('screen_space_reflections', True)
    mat.set_editor_property('refraction_method', u.RefractionMode.RM_PIXEL_NORMAL_OFFSET)
    mat.set_editor_property('two_sided', True)

    def node(kind, **props):
        expr = edit.create_material_expression(mat, getattr(u, 'MaterialExpression' + kind), -200, 0)
        for key, value in props.items():
            expr.set_editor_property(key, value)
        return expr

    def wire(src, dst, pin):
        if not edit.connect_material_expressions(src, '', dst, pin):
            raise ValueError(pin)
        return dst

    def output(expr, prop):
        if not edit.connect_material_property(expr, '', getattr(u.MaterialProperty, 'MP_' + prop)):
            raise ValueError(prop)

    def scalar(x):
        return node('Constant', r=float(x))

    def rgb(values):
        return node('Constant3Vector', constant=u.LinearColor(*values, 1))

    def op(kind, a, b):
        return wire(b, wire(a, node(kind), 'A'), 'B')

    def mul(a, b):
        return op('Multiply', a, b)

    def sat(a):
        return wire(a, node('Saturate'), '')

    def vector(value):
        return [float(x) for x in value.strip('[]{} ').split()]

    # Continuous world coordinates in cm, independent of BSP face UV seams.
    xy = wire(node('WorldPosition'), node('ComponentMask', r=True, g=True, b=False, a=False), '')
    # VMT pairs describe the same plane from above and below. For strongly
    # reflective water use a common profile so triangle order cannot tint it.
    reflect = max(0., min(2., float(vmt.get('$reflectamount', 1)) - 1.))
    if reflect < 1:
        reflect = 0.
    waves = []
    for i, (period, angle, drift) in enumerate(((860., .073, '[.02 .02 0]'), (271., -.141, '[-.05 .05 0]'))):
        if reflect and not i:
            # Stretch only the long swell. Short ripples keep their original scale.
            period *= 1 + .38 * reflect
        uv = mul(xy, scalar(1 / period))
        rot = wire(uv, node('Rotator', speed=1.), 'Coordinate')
        wire(scalar(angle * 6.2831853), rot, 'Time')
        if reflect and not i:
            # Slowly bend both axes of the swell without an extra texture read.
            phase = wire(mul(xy, scalar(1 / 2381.)), node('Sine'), '')
            rot = op('Add', rot, mul(phase, scalar(.13)))
        if i:
            # Distort the short waves with the long swell to break repeated crests.
            offset = wire(waves[0], node('ComponentMask', r=True, g=True, b=False, a=False), '')
            rot = op('Add', rot, mul(offset, scalar(.65)))
        sx, sy = vector(vmt.get('$scroll' + str(i + 1), drift))[:2]
        pan = wire(rot, node('Panner', speed_x=sx, speed_y=sy), 'Coordinate')
        sample = node('TextureSample', texture=texture, sampler_type=u.MaterialSamplerType.SAMPLERTYPE_NORMAL)
        waves.append(wire(pan, sample, 'Coordinates'))
    normal = op('Add', waves[0], mul(waves[1], scalar(.72)))
    output(wire(mul(normal, rgb((1.65, 1.65, 1.))), node('Normalize'), ''), 'NORMAL')
    output(scalar(.22 - .032 * reflect), 'ROUGHNESS')
    output(scalar(.28 + .11 * reflect), 'SPECULAR')

    fog = [(c / 255.) ** 2.2 for c in vector(vmt['$fogcolor'])]
    start, end = (2.54 * float(vmt[k]) for k in ('$fogstart', '$fogend'))
    if under:
        lower = [(c / 255.) ** 2.2 for c in vector(under['$fogcolor'])]
        fog = [.55 * a + .45 * b for a, b in zip(fog, lower)]
    # DepthFade measures view-space thickness. Offset the linear VMT ramp
    # before clamping, including negative fogstart in very turbid volumes.
    distance = max(1., end - start)
    fade = node('DepthFade', fade_distance_default=max(1., end))
    ramp = sat(op('Subtract', mul(fade, scalar(max(1., end) / distance)), scalar(start / distance)))
    if under:
        # Keep both original visibility ranges, including the shallow shelf.
        lo, hi = (2.54 * float(under[k]) for k in ('$fogstart', '$fogend'))
        other = node('DepthFade', fade_distance_default=max(1., hi))
        second = sat(mul(op('Subtract', mul(other, scalar(max(1., hi))), scalar(lo)),
                         scalar(1 / max(1., hi - lo))))
        ramp = mul(op('Add', ramp, second), scalar(.5))
    contact = op('Subtract', scalar(1), node('DepthFade', fade_distance_default=48.))
    ripple = wire(waves[1], node('ComponentMask', r=True, g=False, b=False, a=False), '')
    foam = mul(mul(contact, contact), sat(op('Add', scalar(.22), mul(ripple, scalar(6.)))))
    # Dark, partly transparent wet strip on the submerged side of the bank.
    wet = mul(contact, scalar(.44))
    body = mul(rgb(fog), op('Subtract', scalar(1), wet))
    output(op('Add', body, mul(foam, rgb((.46, .43, .39)))), 'BASE_COLOR')
    density = op('Add', scalar(.18), mul(ramp, scalar(.68)))
    edge = node('DepthFade', fade_distance_default=4.)
    output(wire(sat(op('Add', density, op('Add', wet, mul(foam, scalar(.24))))), edge, 'Opacity'), 'OPACITY')
    grazing = node('Fresnel', exponent=3., base_reflect_fraction=.03)
    mirror = mul(grazing, rgb((.052, .059, .058)))
    if reflect:
        # Cool sky fill at grazing angles. The darker the body, the more
        # visible this reflected light. Keep the shoreline out of the mask.
        tint = vmt.get('$reflecttint', '[1 1 1]')
        scale = 255. if tint.startswith('{') else 1.
        sky = [c / scale * k for c, k in zip(vector(tint), (.46, .89, .93))]
        strength = min(1., reflect) * (.018 + .096 * max(0., 1 - max(fog) * 14))
        crest = wire(waves[0], node('ComponentMask', r=False, g=True, b=False, a=False), '')
        glint = sat(op('Subtract', mul(op('Add', crest, ripple), scalar(9.)), scalar(.60)))
        light = op('Add', scalar(strength), mul(mul(glint, glint), scalar(.061 * reflect)))
        mask = mul(grazing, node('DepthFade', fade_distance_default=145.))
        mirror = op('Add', mirror, mul(rgb(sky), mul(light, mask)))
    output(op('Add', mul(body, scalar(.37)), mirror), 'EMISSIVE_COLOR')
    output(scalar(1. + .018 * float(vmt.get('$refractamount', 0))), 'REFRACTION')
    edit.layout_material_expressions(mat)
    if not assets.save_loaded_asset(mat, False):
        raise RuntimeError(path)
    u.log('WaterLook saved ' + path)


for params in sorted(Path(os.environ['RB_PRIVATE']).glob('*Water/params.json')):
    folder = params.parent.name
    if os.getenv('RB_WATER_FOLDER', folder) != folder:
        continue
    report = json.loads(params.read_text())
    rows = [('', report)] if '$fogcolor' in report else [('_' + k, v['params']) for k, v in report.items()]
    pairs = {}
    for key, row in report.items():
        if not isinstance(row, dict) or 'params' not in row:
            continue
        top = row['params']
        bottom = top.get('$bottommaterial', '').lower()
        if float(top.get('$reflectamount', 1)) < 2:
            continue
        for other, candidate in report.items():
            if bottom and candidate['material'].lower() == bottom and top.get('$normalmap') == candidate['params'].get('$normalmap'):
                pairs['_' + key] = pairs['_' + other] = (top, candidate['params'])
    for suffix, vmt in rows:
        if suffix.endswith('_skybox') or not (params.parent / ('surface' + suffix + '.bin')).is_file():
            continue
        src = '/Game/' + folder + '/T_Waves_N' + suffix
        if assets.does_asset_exist(src):
            surface, under = pairs.get(suffix, (vmt, None))
            build(folder, suffix, surface, assets.load_asset(src), under)
        else:
            u.log_warning('WaterLook missing normal ' + src)
