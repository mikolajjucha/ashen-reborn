"""Install masonry variants of the original Look graph, retaining its weathering."""
import unreal as u
import shared_lib_import as shared

lib, edit = shared.lib, shared.edit
props = u.MaterialProperty
ROOT = '/Game/SurfaceLook/Masonry/'
CODE = (shared.base.parent/'Tools/map_look_mats_masonry.ush').read_text()

# The two Source layer orders are both used, including within a single map.
# Keep the original three inputs, with a tighter transition at the road edge.
BLEND = """
float edge = 4.*A*(1.-A);
float a = 1.-A + edge*(.7*HA + FIRST*.085*smoothstep(.55,.79,HA));
float b = A + edge*(.7*HB + SECOND*.085*smoothstep(.55,.79,HB));
float top = max(a,b)-.165;
return saturate(b-top)/(max(a-top,0.)+max(b-top,0.));
"""


def graph_nodes(mat):
    todo = [edit.get_material_property_input_node(mat,p)
            for p in (props.MP_BASE_COLOR,props.MP_NORMAL,props.MP_ROUGHNESS)]
    seen = set()
    while todo:
        n = todo.pop()
        if n and n not in seen:
            seen.add(n)
            yield n
            todo.extend(edit.get_inputs_for_material_expression(mat,n))


def patch(mat, second, blend):
    nodes = list(graph_nodes(mat))
    mask_name = 'Mask2' if second else 'Mask'
    mask = obj = weight = None
    for n in nodes:
        if isinstance(n,u.MaterialExpressionCustom):
            if set(map(str,edit.get_material_expression_input_names(n)))=={'A','HA','HB'}:
                weight = n
                n.set_editor_property('code',BLEND.replace('FIRST',str(int(not second))).replace('SECOND',str(int(second))))
        elif isinstance(n,u.MaterialExpressionTextureSampleParameter2D):
            if str(n.get_editor_property('parameter_name'))==mask_name:
                mask = n
        elif isinstance(n,u.MaterialExpressionTextureObjectParameter):
            if str(n.get_editor_property('parameter_name'))==mask_name:
                obj = n
    if not mask or not obj or (blend and not weight):
        raise RuntimeError('Unexpected joint graph '+mat.get_name())
    moved = edit.get_inputs_for_material_expression(mat,mask)[0]
    if not isinstance(moved,u.MaterialExpressionCustom):
        raise RuntimeError('Missing displaced UV on '+mat.get_name())
    final = edit.get_material_property_input_node(mat,props.MP_BASE_COLOR)
    if isinstance(final,u.MaterialExpressionCustom) and final.get_editor_property('description')=='MasonrySides':
        final.set_editor_property('code',CODE)
        return
    inputs = []
    def node(cls, **kw):
        item = edit.create_material_expression(mat,cls,400,3200+len(inputs)*140)
        for k,v in kw.items():
            item.set_editor_property(k,v)
        return item
    for name,p in [('C0',props.MP_BASE_COLOR),('N0',props.MP_NORMAL)]:
        inputs.append((name,edit.get_material_property_input_node(mat,p),
                       edit.get_material_property_input_node_output_name(mat,p)))
    if not blend:
        weight = node(u.MaterialExpressionConstant,r=1.)
    elif not second:
        inv = node(u.MaterialExpressionOneMinus)
        if not edit.connect_material_expressions(weight,'',inv,''):
            raise RuntimeError('Inverted weight')
        weight = inv
    inputs.extend([('M',mask,'RGBA'),('Height',obj,''),('UV',moved,''),('Weight',weight,''),
                   ('Eye',node(u.MaterialExpressionCameraPositionWS),''),
                   ('Pos',node(u.MaterialExpressionWorldPosition),'')])
    for key,kind in [('Dx',u.MaterialExpressionDDX),('Dy',u.MaterialExpressionDDY)]:
        inputs.append((key,next(n for n in nodes if isinstance(n,kind)),''))
    pins = []
    for name,_,_ in inputs:
        pin = u.CustomInput()
        pin.set_editor_property('input_name',name)
        pins.append(pin)
    kind = u.CustomMaterialOutputType.CMOT_FLOAT3
    bent = u.CustomOutput()
    bent.set_editor_property('output_type',kind)
    bent.set_editor_property('output_name','Bent')
    shader = node(u.MaterialExpressionCustom,description='MasonrySides',code=CODE,
                  inputs=pins,output_type=kind,additional_outputs=[bent])
    for name,src,pin in inputs:
        if not edit.connect_material_expressions(src,pin,shader,name):
            raise RuntimeError('Input '+name)
    if not (edit.connect_material_property(shader,'',props.MP_BASE_COLOR)
            and edit.connect_material_property(shader,'Bent',props.MP_NORMAL)):
        raise RuntimeError('Masonry outputs')


def variant(src,dst):
    asset = lib.load_asset(dst) if lib.does_asset_exist(dst) else lib.duplicate_asset(src,dst)
    if not asset:
        raise RuntimeError('Cannot duplicate '+src)
    return asset


def install(rows):
    index = shared.base/'SurfaceLook/index.txt'
    active = dict(line.split('\t') for line in index.read_text().splitlines() if line)
    masters = {}
    count = 0
    for key,row in rows.items():
        src = row['base']
        if (row['blend'] not in (0,1) or 1 not in (row['family'],row['other'])
                or not src.startswith('/Game/JointLook/') or '/SharedMats/' in src):
            continue
        base = lib.load_asset(src).get_editor_property('parent').get_path_name().split('.')[0]
        # Earlier MapLook masters use the same height/POM inputs under
        # their old names. L00Look stores metalness in alpha and stays out.
        if not base.lower().endswith(('_joint_solid','_joint_blend','_m_maplook','_m_maplook_blend')):
            shared.say('Keep original',src,base)
            continue
        second = row['family']!=1
        master = ROOT+base[6:].replace('/','_')+('_B' if second else '_A')
        if master not in masters:
            parent = variant(base,master)
            patch(parent,second,row['blend'])
            if not u.AshenMaterialLibrary.ensure_nanite_usage(parent):
                raise RuntimeError('Missing Nanite usage '+master)
            shared.save(parent)
            masters[master] = parent
        target = ROOT+'MI_'+key
        inst = variant(src,target)
        edit.set_material_instance_parent(inst,masters[master])
        shared.save(inst)
        for alias in row['aliases']:
            active[alias] = target
        count += 1
    tmp = index.with_suffix('.tmp')
    tmp.write_text(''.join(k+'\t'+v+'\n' for k,v in sorted(active.items())))
    tmp.replace(index)
    shared.say('READY surfaces',count,'masonry instances',len(masters),'masters',len(active),'slots')
