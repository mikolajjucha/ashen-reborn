"""/Game/Street/M_Street: street light from the lightmap grid (Tools/l01_street.py, AshenSky.h)."""
import os
from pathlib import Path

import unreal as u

tools = u.AssetToolsHelpers.get_asset_tools()
edit = u.MaterialEditingLibrary
lib = u.EditorAssetLibrary
path = '/Game/Street/M_Street'
m = lib.load_asset(path) or tools.create_asset('M_Street', '/Game/Street', u.Material, u.MaterialFactoryNew())
edit.delete_all_material_expressions(m)
m.set_editor_property('material_domain', u.MaterialDomain.MD_POST_PROCESS)
m.set_editor_property('blendable_location', u.BlendableLocation.BL_SCENE_COLOR_BEFORE_DOF)


def node(kind, **props):
    n = edit.create_material_expression(m, getattr(u, 'MaterialExpression' + kind))
    for key, value in props.items():
        n.set_editor_property(key, value)
    return n


def scene(name):
    return node('SceneTexture', scene_texture_id=getattr(u.SceneTextureId, 'PPI_' + name))


def vector(name):
    return node('VectorParameter', parameter_name=name, default_value=u.LinearColor(1, 1, 1, 1))


def scalar(name, value):
    return node('ScalarParameter', parameter_name=name, default_value=value)


custom = node('Custom', output_type=u.CustomMaterialOutputType.CMOT_FLOAT3)
# Six slabs along z, one per side of the normal (+x -x +y -y +z -z, Source axes);
# values are square roots. Only opaque surfaces have a diffuse colour, so the sky
# and flames stay as they are. Fog: half transmission after FogHalf cm.
custom.set_editor_property('code', '''
float3 p = (LWCToFloat(World) * float3(1, -1, 1) / 2.54 + float3(1408, 320, -416) - Origin.rgb) / Cell;
float3 size = Size.rgb;
float3 edge = min(p, size - p);
float inside = saturate(min(edge.x, min(edge.y, edge.z)) * .5);
if (inside <= 0) return Colour.rgb;
float3 n = Normal.rgb * float3(1, -1, 1);
p += n * .1;
float3 w = n * n;
float3 uvw = float3(p.xy / size.xy, clamp(p.z, .5, size.z - .5) / (size.z * 6.));
float3 e = 0;
for (int i = 0; i < 3; i++)
{
    float side = i * 2 + (n[i] < 0 ? 1 : 0);
    float3 s = Texture3DSampleLevel(Grid, GridSampler, float3(uvw.xy, uvw.z + side / 6.), 0).rgb;
    e += w[i] * s * s;
}
float fog = max(.1, exp2(-max(Depth.r - FogStart, 0) / FogHalf));
return Colour.rgb + Diffuse.rgb * Occlusion.r * e * (Level * inside * fog);
''')
sources = [('Colour', scene('POST_PROCESS_INPUT0'), 'Color'), ('Depth', scene('SCENE_DEPTH'), 'Color'),
           ('Normal', scene('WORLD_NORMAL'), 'Color'), ('Diffuse', scene('DIFFUSE_COLOR'), 'Color'),
           ('Occlusion', scene('MATERIAL_AO'), 'Color'), ('World', node('WorldPosition'), ''),
           ('Grid', node('TextureObjectParameter', parameter_name='Grid',
                         texture=u.load_asset('/Engine/EngineResources/DefaultVolumeTexture'),
                         sampler_type=u.MaterialSamplerType.SAMPLERTYPE_LINEAR_COLOR), ''),
           ('Origin', vector('Origin'), ''), ('Size', vector('Size'), ''), ('Cell', scalar('Cell', 64.), ''),
           ('Level', scalar('Level', 0.), ''), ('FogStart', scalar('FogStart', 2540.), ''),
           ('FogHalf', scalar('FogHalf', 8890.), '')]
pins = []
for name, _, _ in sources:
    pin = u.CustomInput()
    pin.set_editor_property('input_name', name)
    pins.append(pin)
custom.set_editor_property('inputs', pins)
for name, source, out in sources:
    if not edit.connect_material_expressions(source, out, custom, name):
        raise RuntimeError('wiring ' + name)
if not edit.connect_material_property(custom, '', u.MaterialProperty.MP_EMISSIVE_COLOR):
    raise RuntimeError('output')
if not lib.save_loaded_asset(m, False):
    raise RuntimeError('cannot save')
(Path(os.environ['RB_OUT']) / 'ready').write_text('ok\n')
