"""Install new meshes and shared 4K materials, leaving source packages untouched."""
import hashlib
import json
import os
import traceback
from pathlib import Path
import unreal as u

root = Path(__file__).resolve().parents[1]
if Path(u.Paths.convert_relative_path_to_full(u.Paths.project_dir())).resolve()!=root/'Unreal':
    raise RuntimeError('Wrong project')
data = root/'Private/Skany'
out = Path(os.environ['RB_OUT'])
folder = '/Game/Skany'
lib = u.EditorAssetLibrary
edit = u.MaterialEditingLibrary
tools = u.AssetToolsHelpers.get_asset_tools()
editor = u.get_editor_subsystem(u.StaticMeshEditorSubsystem)
spec = json.loads((data/'spec.json').read_text())
index = json.loads((data/'sources.json').read_text())
installed = data/'installed.json'
previous = json.loads(installed.read_text()) if installed.exists() else {}


def say(*items):
    line = ' '.join(map(str,items))
    u.log('Scans '+line)
    with (out/'report').open('a') as f:
        print(line,file=f)


def save(asset):
    if not lib.save_loaded_asset(asset,False):
        raise RuntimeError('Cannot save '+asset.get_name())


def make(name,cls,factory):
    path = folder+'/'+name
    return lib.load_asset(path) if lib.does_asset_exist(path) else tools.create_asset(name,folder,cls,factory())


def imported(path,destination,name=''):
    job = u.AssetImportTask()
    job.filename = str(path)
    job.destination_path = destination
    if name:
        job.destination_name = name
    job.automated = job.replace_existing = True
    job.save = False
    tools.import_asset_tasks([job])
    return job.get_objects()


def textures(key):
    result = {}
    packing = u.TextureCompressionSettings
    for kind,ending,setting in [('D','diff',packing.TC_BC7),('N','nor_gl',packing.TC_NORMALMAP),
                                ('ARM','arm',packing.TC_BC7)]:
        path = f'textures/{key}_{ending}_4k.jpg'
        source = data/key/path
        if hashlib.sha256(source.read_bytes()).hexdigest()!=index[key]['files'][path]['sha256']:
            raise ValueError('Texture mismatch '+str(source))
        name = f'T_{key}_{kind}'
        dest = folder+'/Textures'
        if not lib.does_asset_exist(dest+'/'+name):
            imported(source,dest,name)
        tex = lib.load_asset(dest+'/'+name)
        settings = {'srgb':kind=='D','compression_settings':setting}
        if kind=='N':
            settings['flip_green_channel'] = True
        if any(tex.get_editor_property(k)!=v for k,v in settings.items()):
            for k,v in settings.items():
                tex.set_editor_property(k,v)
            save(tex)
        result[kind] = tex
    say('textures',key)
    return result


def master(defaults, chips=False, bed=False):
    name = 'M_Scans_Bed' if bed else ('M_Scans_Detail' if chips else 'M_Scans')
    m = make(name,u.Material,u.MaterialFactoryNew)
    m.set_editor_property('two_sided',bed)
    m.set_editor_property('used_with_instanced_static_meshes',True)
    edit.delete_all_material_expressions(m)
    prop = u.MaterialProperty
    kind = u.MaterialSamplerType
    items = []
    def node(cls,**properties):
        n = edit.create_material_expression(m,cls,-900,-740+len(items)*310)
        for k,v in properties.items():
            n.set_editor_property(k,v)
        return n
    if bed:
        items.append(('BedColor',node(u.MaterialExpressionTextureObjectParameter,parameter_name='BedColor',
                                      texture=defaults['D'],sampler_type=kind.SAMPLERTYPE_COLOR),''))
    else:
        for key,sample in [('D',kind.SAMPLERTYPE_COLOR),('N',kind.SAMPLERTYPE_NORMAL),
                           ('ARM',kind.SAMPLERTYPE_LINEAR_COLOR)]:
            items.append((key,node(u.MaterialExpressionTextureSampleParameter2D,parameter_name=key,
                                   texture=defaults[key],sampler_type=sample),'RGB'))
        for param in ('Gain','Grade'):
            items.append((param,node(u.MaterialExpressionVectorParameter,parameter_name=param,
                                     default_value=u.LinearColor(1,1,1,1)),''))
        for param in ('Growth','Cut'):
            items.append((param,node(u.MaterialExpressionScalarParameter,parameter_name=param,
                                     default_value=0.),''))
        items.append(('Hue',node(u.MaterialExpressionVertexColor),''))
    for param,path in [('Fine','/Game/SurfaceLook/T_Surface1'),('Joint','/Game/SurfaceLook/T_Surface2')]:
        tex = lib.load_asset(path)
        if not tex:
            raise RuntimeError('Missing shared CC0 surface '+path)
        items.append((param,node(u.MaterialExpressionTextureObjectParameter,parameter_name=param,
                                 texture=tex,sampler_type=kind.SAMPLERTYPE_MASKS),''))
    for param,cls in [('Geo',u.MaterialExpressionVertexNormalWS),('Pos',u.MaterialExpressionWorldPosition),
                      ('Eye',u.MaterialExpressionCameraPositionWS)]:
        items.append((param,node(cls),''))
    inputs,extra = [],[]
    types = u.CustomMaterialOutputType
    for key,_,_ in items:
        pin = u.CustomInput()
        pin.set_editor_property('input_name',key)
        inputs.append(pin)
    for name,kind in [('Bent',types.CMOT_FLOAT3),('OutRough',types.CMOT_FLOAT1),('OutAO',types.CMOT_FLOAT1)]:
        pin = u.CustomOutput()
        pin.set_editor_property('output_type',kind)
        pin.set_editor_property('output_name',name)
        extra.append(pin)
    op = edit.create_material_expression(m,u.MaterialExpressionCustom,-350,-260)
    for k,v in dict(code=(root/'Tools/skany.ush').read_text().replace('IS_SUBSTRATE',str(int(bed))),description='Scans',
                    output_type=types.CMOT_FLOAT3,inputs=inputs,additional_outputs=extra).items():
        op.set_editor_property(k,v)
    for key,n,pin in items:
        if not edit.connect_material_expressions(n,pin,op,key):
            raise RuntimeError('Input '+key)
    for key,p in [('',prop.MP_BASE_COLOR),('Bent',prop.MP_NORMAL),('OutRough',prop.MP_ROUGHNESS),('OutAO',prop.MP_AMBIENT_OCCLUSION)]:
        if not edit.connect_material_property(op,key,p):
            raise RuntimeError('Output '+key)
    if chips:
        # Keep the main wall material opaque and free of vertex deformation.
        connections = {
            'Pivot':node(u.MaterialExpressionPerInstanceCustomData3Vector,data_index=0),
            'Pos':node(u.MaterialExpressionWorldPosition,world_position_shader_offset=
                       u.WorldPositionIncludedOffsets.WPT_EXCLUDE_ALL_SHADER_OFFSETS),
            'Cam':node(u.MaterialExpressionCameraPositionWS)}
        pins = []
        for key in connections:
            pin = u.CustomInput()
            pin.set_editor_property('input_name',key)
            pins.append(pin)
        fade = node(u.MaterialExpressionCustom,code=
            'return smoothstep(1650., 2800., length(Pivot-Cam)) * (Pivot-Pos);',
            output_type=types.CMOT_FLOAT3,inputs=pins)
        for key,source in connections.items():
            if not edit.connect_material_expressions(source,'',fade,key):
                raise RuntimeError('Detail fade '+key)
        if not edit.connect_material_property(fade,'',prop.MP_WORLD_POSITION_OFFSET):
            raise RuntimeError('Detail fade')
    if not u.AshenMaterialLibrary.ensure_nanite_usage(m):
        raise RuntimeError('Cannot enable Nanite')
    save(m)
    return m


def materials():
    textures_by_scan = {key:textures(key) for key in sorted({s['scan'] for s in spec['materials'].values()})}
    parent = master(next(iter(textures_by_scan.values())))
    detail = master(next(iter(textures_by_scan.values())),True) if any(k.startswith('M_SC_spall_') for k in spec['materials']) else None
    bed = master(next(iter(textures_by_scan.values())),bed=True)
    instances = {}
    for sector in spec['sectors'].values():
        tag = sector['tag']
        for slot in sector['slots']:
            suffix = slot.removeprefix('M_')
            key = 'M_SC_bed_'+suffix
            if key in instances:
                continue
            base = f'/Game/{tag}Materials/{tag}Stone/{tag}Stone/Textures/{suffix}_D'
            albedo = lib.load_asset(base)
            if not albedo:
                raise RuntimeError('Missing local cliff texture '+base)
            inst = make('MI_'+key[2:],u.MaterialInstanceConstant,u.MaterialInstanceConstantFactoryNew)
            edit.set_material_instance_parent(inst,bed)
            edit.set_material_instance_texture_parameter_value(inst,'BedColor',albedo)
            save(inst)
            instances[key] = inst
    for key,row in spec['materials'].items():
        inst = make('MI_'+key[2:],u.MaterialInstanceConstant,u.MaterialInstanceConstantFactoryNew)
        edit.set_material_instance_parent(inst,detail if key.startswith('M_SC_spall_') else parent)
        for pin,tex in textures_by_scan[row['scan']].items():
            edit.set_material_instance_texture_parameter_value(inst,pin,tex)
        edit.set_material_instance_vector_parameter_value(inst,'Gain',u.LinearColor(*row['gain'],1))
        cut = 1. if key.startswith(('M_SC_lip_','M_SC_spall_')) else 0.
        edit.set_material_instance_scalar_parameter_value(inst,'Cut',cut)
        save(inst)
        instances[key] = inst
    say('materials',len(instances))
    return instances


def install(name,row,instances,table):
    source = data/(name+'.glb')
    if hashlib.sha256(source.read_bytes()).hexdigest()!=row['sha256']:
        raise RuntimeError('Stale '+name)
    known = dict(instances)
    if 'slots' in row:
        tag,sector = row['tag'],row['name']
        src = f'/Game/{tag}Materials/{tag}Stone/{tag}Stone/StaticMeshes/{sector}'
        for asset in (src,f'/Game/{tag}Walls/{sector}',f'/Game/{tag}Facades/{sector}'):
            if not lib.does_asset_exist(asset):
                if asset==src:
                    raise RuntimeError('Missing source '+asset)
                continue
            old = lib.load_asset(asset)
            slots = {}
            for original in old.get_editor_property('static_materials'):
                if not original.material_interface:
                    continue
                slot = str(original.material_slot_name)
                for k in (slot,original.material_interface.get_name()):
                    known.setdefault(k,original.material_interface)
                    slots[k] = slot
            table[asset] = dict(slots=[slots[s] for s in row['slots']],grade=row['grade'],instances=row['instances'])
            say('mask',asset,table[asset]['slots'])
    else:
        if previous.get('library',{}).get(name)==row and lib.does_asset_exist(folder+'/'+name):
            say('shared',name)
            return
    path = folder+'/'+name
    mesh, = [a for a in imported(source,folder+'/_Import/'+name) if isinstance(a,u.StaticMesh)]
    entries = list(mesh.get_editor_property('static_materials'))
    for entry in entries:
        key = str(entry.material_slot_name)
        if key not in known:
            raise RuntimeError('Unknown slot '+key+' in '+name+' '+str(list(known)))
        entry.material_interface = known[key]
    mesh.set_editor_property('static_materials',entries)
    s = editor.get_nanite_settings(mesh)
    s.enabled = True
    s.position_precision = 6
    s.fallback_target = u.NaniteFallbackTarget.PERCENT_TRIANGLES
    s.fallback_percent_triangles = .035
    editor.set_nanite_settings(mesh,s,False)
    b = editor.get_lod_build_settings(mesh,0)
    b.generate_lightmap_u_vs = False
    b.use_full_precision_u_vs = True
    editor.set_lod_build_settings(mesh,0,b)
    actual = editor.get_nanite_settings(mesh)
    if not actual.enabled or actual.position_precision!=6:
        raise RuntimeError('Invalid Nanite settings '+name)
    for i,entry in enumerate(mesh.get_editor_property('static_materials')):
        if mesh.get_material(i)!=known[str(entry.material_slot_name)]:
            raise RuntimeError('Changed material '+name)
    if lib.does_asset_exist(path) and not lib.delete_asset(path):
        raise RuntimeError('Cannot replace '+path)
    if not lib.rename_loaded_asset(mesh,path):
        raise RuntimeError('Cannot move '+name)
    save(mesh)
    say(name,'triangles',row['triangles'],'slots',len(entries),'Nanite',actual.enabled,'precision',actual.position_precision)


def main():
    instances = materials()
    table = {}
    for key,row in {**spec['library'],**spec['sectors']}.items():
        install(key,row,instances,table)
        u.SystemLibrary.collect_garbage()
    if lib.does_directory_exist(folder+'/_Import'):
        lib.delete_directory(folder+'/_Import')
    p = data/'table.json'
    stamp = dict(materials=spec['materials'],library=spec['library'],
                 sectors={k:{field:v[field] for field in ('slots','sha256')}
                          for k,v in spec['sectors'].items()})
    (data/'installed.json').write_text(json.dumps(stamp,indent=2)+'\n')
    p.with_suffix('.next').write_text(json.dumps(table,separators=(',',':'))+'\n')
    p.with_suffix('.next').replace(p)
    say('READY')


try:
    main()
except Exception:
    say(traceback.format_exc())
    raise
