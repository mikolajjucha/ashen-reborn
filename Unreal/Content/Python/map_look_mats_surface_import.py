"""Install the side-by-side static surface library. Never rewrites source packages."""
import json
from pathlib import Path
import sys
import unreal as u

sys.path.insert(0,str(Path(__file__).resolve().parent))
import shared_lib_import as shared

lib, edit, tools = shared.lib, shared.edit, shared.tools
root = '/Game/SurfaceLook'
data = shared.base / 'SurfaceLook'
plan = json.loads((shared.out/'plan.json').read_text())
code = (shared.base.parent/'Tools/map_look_mats_surface.ush').read_text()
primary = ('D','N','Mask')
keys = primary + tuple(k+'2' for k in primary)


def load(path):
    asset = lib.load_asset(path)
    if not asset:
        raise RuntimeError('Missing '+path)
    return asset


def scans():
    files = [(data/f'T_Surface{i}.png',f'T_Surface{i}') for i in range(1,4)]
    result = {}
    for (path,name),parameter in zip(files,('Stone','Cliff','Earth')):
        if plan.get('repack') or not lib.does_asset_exist(root+'/'+name):
            shared.import_files([(path,name)],root)
        tex = load(root+'/'+name)
        tex.set_editor_property('srgb',False)
        tex.set_editor_property('compression_settings',u.TextureCompressionSettings.TC_MASKS)
        # World-space custom sampling has no reliable texture-streaming UVs.
        # All three BC3 chains together occupy 4 MiB.
        tex.set_editor_property('never_stream',True)
        shared.save(tex)
        result[parameter] = tex
    return result


def bindings(row):
    if row.get('pictures'):
        return {key:load(path) for key,path in row['pictures'].items()}
    mat = load(row['base'])
    tex = {}
    for key in keys:
        v = None
        if key in primary or row['blend']>0:
            v = edit.get_material_instance_texture_parameter_value(mat,key)
        if not v and key=='Mask2' and row['base'].startswith('/Game/SharedMats/'):
            v = tex['Mask']
        if not v and row['blend']<=0 and key.endswith('2'):
            v = tex[key[:-1]]
        if not v:
            raise RuntimeError('No '+key+' on '+row['base'])
        tex[key] = v
    return tex


def master(sample):
    name = 'M_Surface'
    path = root+'/'+name
    props = u.MaterialProperty
    if lib.does_asset_exist(path):
        mat = load(path)
        shader = edit.get_material_property_input_node(mat,props.MP_BASE_COLOR)
        shader.set_editor_property('code',code)
        for t in edit.get_inputs_for_material_expression(mat,shader):
            if isinstance(t,u.MaterialExpressionTextureObjectParameter):
                t.set_editor_property('texture',sample[str(t.get_editor_property('parameter_name'))])
        if not u.AshenMaterialLibrary.ensure_nanite_usage(mat):
            raise RuntimeError('Missing Nanite usage')
        shared.save(mat)
        return mat
    mat = tools.create_asset(name,root,u.Material,u.MaterialFactoryNew())
    mat.set_editor_property('two_sided',True)
    items = []

    def node(cls, **kw):
        n = edit.create_material_expression(mat,cls,-1050,140*len(items)-1500)
        for k,v in kw.items():
            n.set_editor_property(k,v)
        return n

    types = u.CustomMaterialOutputType
    st = u.MaterialSamplerType
    for k,t in sample.items():
        kind = st.SAMPLERTYPE_COLOR if k in ('D','D2') else st.SAMPLERTYPE_NORMAL if k in ('N','N2') else st.SAMPLERTYPE_MASKS
        items.append((k,node(u.MaterialExpressionTextureObjectParameter,parameter_name=k,texture=t,sampler_type=kind),''))
    for k,v in dict(Kind=1,KindB=1,Width=300,Height=300,Depth=0,BlendModeId=0).items():
        items.append((k,node(u.MaterialExpressionScalarParameter,parameter_name=k,default_value=float(v)),''))
    items.append(('Tint',node(u.MaterialExpressionVectorParameter,parameter_name='Tint',default_value=u.LinearColor(1,1,1,1)),''))
    items.append(('Zone',node(u.MaterialExpressionScalarParameter,parameter_name='WeatherMap',default_value=0.,
                              use_custom_primitive_data=True,primitive_data_index=4),''))
    items.append(('Geo',node(u.MaterialExpressionVertexNormalWS),''))
    items.append(('Pos',node(u.MaterialExpressionWorldPosition),''))
    items.append(('Eye',node(u.MaterialExpressionCameraPositionWS),''))
    vc = node(u.MaterialExpressionVertexColor)
    items.extend([('Weight',vc,'A'),('Paint',vc,'R')])
    uv = node(u.MaterialExpressionTextureCoordinate)
    items.append(('UV',uv,''))
    for k,cls in [('Dx',u.MaterialExpressionDDX),('Dy',u.MaterialExpressionDDY)]:
        derivative = node(cls)
        if not edit.connect_material_expressions(uv,'',derivative,''):
            raise RuntimeError(k)
        items.append((k,derivative,''))
    pins, more = [], []
    for key,_,_ in items:
        pin = u.CustomInput()
        pin.set_editor_property('input_name',key)
        pins.append(pin)
    for key,kind in [('Bent',types.CMOT_FLOAT3),('OutRough',types.CMOT_FLOAT1),('OutAO',types.CMOT_FLOAT1)]:
        out = u.CustomOutput()
        out.set_editor_property('output_type',kind)
        out.set_editor_property('output_name',key)
        more.append(out)
    shader = edit.create_material_expression(mat,u.MaterialExpressionCustom,-350,-300)
    for k,v in dict(description='SurfaceLook',code=code,output_type=types.CMOT_FLOAT3,inputs=pins,additional_outputs=more).items():
        shader.set_editor_property(k,v)
    for k,src,pin in items:
        if not edit.connect_material_expressions(src,pin,shader,k):
            raise RuntimeError('Input '+k)
    for k,prop in [('',props.MP_BASE_COLOR),('Bent',props.MP_NORMAL),('OutRough',props.MP_ROUGHNESS),('OutAO',props.MP_AMBIENT_OCCLUSION)]:
        if not edit.connect_material_property(shader,k,prop):
            raise RuntimeError('Output '+k)
    if not u.AshenMaterialLibrary.ensure_nanite_usage(mat):
        raise RuntimeError('Missing Nanite usage')
    shared.save(mat)
    return mat


def install():
    textures = scans()
    defaults = dict(D=load('/Engine/EngineResources/WhiteSquareTexture'),
                    N=load('/Engine/EngineMaterials/DefaultNormal'),Mask=textures['Stone'])
    parent = master({**defaults,**{k+'2':v for k,v in defaults.items()},**textures})
    for key,row in plan['rows'].items():
        name = 'MI_'+key
        path = root+'/'+name
        inst = (load(path) if lib.does_asset_exist(path) else
                tools.create_asset(name,root,u.MaterialInstanceConstant,u.MaterialInstanceConstantFactoryNew()))
        edit.set_material_instance_parent(inst,parent)
        for slot,t in bindings(row).items():
            edit.set_material_instance_texture_parameter_value(inst,slot,t)
            if edit.get_material_instance_texture_parameter_value(inst,slot)!=t:
                raise RuntimeError('Texture '+key+' '+slot)
        values = dict(Kind=row['family'],KindB=row['other'],Width=row['size'][0],Height=row['size'][1],
                      Depth=row['depth'],BlendModeId=row['blend'])
        for slot,v in values.items():
            edit.set_material_instance_scalar_parameter_value(inst,slot,float(v))
            if abs(edit.get_material_instance_scalar_parameter_value(inst,slot)-v)>.01:
                raise RuntimeError('Scalar '+slot+' on '+key)
        edit.set_material_instance_vector_parameter_value(inst,'Tint',u.LinearColor(*row['tint'],1.))
        shared.save(inst)
    index = {}
    for group in plan['maps'].values():
        for src,dst in group.items():
            if index.setdefault(src,dst)!=dst or not lib.does_asset_exist(dst):
                raise RuntimeError('Inconsistent package '+src)
    # maps.json lists candidates, including disabled masonry from other maps.
    # A partial import must not enable an unselected candidate, or put a
    # previously approved joint variant back on the generic M_Surface.
    path = data/'index.txt'
    active = dict(line.split('\t') for line in path.read_text().splitlines() if line) if path.is_file() else {}
    selected = {root+'/MI_'+k:r for k,r in plan['rows'].items()}
    for src,dst in list(index.items()):
        row = selected.get(dst)
        if row and (row['blend']==2 or 1 not in (row['family'],row['other'])):
            continue
        old = active.get(src)
        if old and (not row or old.startswith(root+'/Masonry/')) and lib.does_asset_exist(old):
            index[src] = old
        else:
            del index[src]
    for name,value in [('maps.json',json.dumps(plan['maps'],sort_keys=True,indent=1)),
                       ('index.txt',''.join(k+'\t'+v+'\n' for k,v in sorted(index.items())))]:
        tmp = data/(name+'.tmp')
        tmp.write_text(value)
        tmp.replace(data/name)
    shared.say('READY surfaces',len(plan['rows']),'instances',len(index),'slots')


if plan.get('masonry_only'):
    import map_look_mats_masonry
    map_look_mats_masonry.install(plan['rows'])
else:
    install()
