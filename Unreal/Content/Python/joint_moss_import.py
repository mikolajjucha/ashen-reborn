"""Append one weathering pass to the selected opaque world materials."""
import json
from pathlib import Path
import sys
import unreal as u

sys.path.insert(0, str(Path(__file__).resolve().parent))
import shared_lib_import as shared

lib, edit = shared.lib, shared.edit
data = shared.base / "JointMoss"
plan = json.loads((shared.out/"plan.json").read_text())
profiles = json.loads((data/"profiles.json").read_text())
root = "/Game/JointLook/Moss/"
props = u.MaterialProperty
typ = u.CustomMaterialOutputType.CMOT_FLOAT3

HLSL = """
Bent = N0.rgb;
float3 albedo = C0.rgb;
[branch] if (Zone < .5 || Surface < .5) return albedo;
static const float4 rects[32] = { RECT_ARRAY };
static const float4 maps[32] = { MAP_ARRAY };
// Values 32..63 are reserved for the offline mask capture (no map uses them).
static const int slots[32] = { SLOT_ARRAY };
int id = int(Zone+.5)%32;
int cell = slots[id];
float4 cfg = maps[id];
float3 toEye = Eye-Pos;
float dist = length(toEye);
[branch] if (dist >= cfg.w) return albedo;
float3 face = dot(Geo,toEye)<0 ? -Geo : Geo;
float wall = 1-smoothstep(.15,.80,abs(face.z));
float4 r = rects[id];
// Query beside the wall, not the roof directly above the wall plane.
float2 uv = (Pos.xy + 96.*face.xy*wall - r.xy)*r.zw;
float2 tile = float2(cell%6,cell/6);
float2 atlas = (tile + clamp(uv,.0007,.9993))/float2(6,3);
// R = height in front, G = nearby upper edge, B = drop, A = quiet ground.
float4 cover = Texture2DSampleLevel(Cover,CoverSampler,atlas,0);
float dz = (cfg.x + cover.r*cfg.y) - Pos.z;
float lip = (cfg.x + cover.g*cfg.y) - Pos.z;
float openAir = 1.-smoothstep(42.,135.,dz);
float gain = cfg.z * openAir * (1.-smoothstep(.60*cfg.w,cfg.w,dist));
[branch] if (gain <= 0. || face.z < -.15 || cover.r==0.) return albedo;

// World-space projection with consistent scale on vertical faces.
float2 plane = abs(face.x)>abs(face.y) ? Pos.yz : Pos.xz;
float2 pt = abs(face.z)>.65 ? Pos.xy : plane;
float2 coord = pt/125.;
float4 moss = Texture2DSampleLevel(Scan,ScanSampler,coord,max(0.,log2(max(dist*.005,1.))));
struct Pattern {
    float hash(float2 ij) {
        float3 v = frac(ij.xyx * float3(.1031,.1030,.0973));
        v += dot(v,v.yzx+33.33);
        return frac((v.x+v.y)*v.z);
    }
    float noise(float2 p) {
        float2 i=floor(p), f=frac(p);
        f=f*f*(3.-2.*f);
        return lerp(lerp(hash(i),hash(i+float2(1,0)),f.x),
                    lerp(hash(i+float2(0,1)),hash(i+1.),f.x),f.y);
    }
} p;
float large = p.noise(pt/365.+float2(.35,.76));
float spot = p.noise(pt/46.+large);
float grain = (moss.b-.32)*1.15;
float patch = .69*large+.31*spot + grain;
float wet = saturate(M.b*1.7);
float joint = saturate(max(M.r*1.9,1.15-M.a*1.8));
float up = saturate(face.z+wall*max(0.,N0.y));
bool roof = abs(Surface-2.)<.1 || Surface>4.5;
bool wood = abs(Surface-4.)<.1;
float rich = patch+.08*wet+.08*joint+.03*up;

// Damp skirting and moss over the top of a low wall. Their bounds are
// measured in centimetres from the street and lip, not in texture repeats.
float band = 24.+68.*saturate((patch-.18)*1.55);
float foot = (1.-smoothstep(band-15.,band+8.,-dz))*smoothstep(.31,.50,rich);
float rim = smoothstep(-24.,-4.,lip)*(1.-smoothstep(6.,41.+spot*22.,lip));
float flank = max(foot,rim*smoothstep(.22,.51,rich));
flank = max(flank,smoothstep(.665,.82,rich)*(.76+.24*joint));
float shelter = smoothstep(25.,103.,lip);
float gaps = smoothstep(.44,.67,rich+.13*shelter)*(.15+.85*joint);
float carpet = smoothstep(.73,.88,rich+.09*shelter);
float ground = max(max(gaps,carpet),cover.b*smoothstep(.32,.54,rich));
// Damp decking grows in patches behind the lip of a quay. Keep the
// middle of a path open and preserve the relief of the original boards.
if (wood) {
    float growth = smoothstep(.49,.72,rich+.085*cover.b+.035*shelter);
    ground = max(ground,growth*(.73+.27*saturate(cover.b*2.+joint)));
}
ground *= lerp(.13,1.,cover.a);
float amount = lerp(ground,flank,wall);
if (roof) {
    // At the eaves the atlas drops by substantially more than one tile.
    float2 pitch = Surface<4.5 ? float2(10.,12.) : float2(Surface>5.5 ? 12. : 16.,6.);
    float2 shingle=TileUV*pitch+float2(0.,.59);
    shingle.x += .5*fmod(abs(floor(shingle.y)),2.);
    float2 border=abs(frac(shingle)-.5);
    float variation=(p.hash(floor(shingle))-.5)*(1.-smoothstep(.37,.50,max(border.x,border.y)));
    albedo *= 1.+gain*variation*float3(1.05,.86,.63)*(.72+.28*M.a);
    amount = max(smoothstep(.71,.85,rich),smoothstep(.35,.60,rich)*cover.b);
}
amount = saturate(gain*amount*(wood?.97:1.14));
// The two diagnostic colours encode the high-coverage mask and its valid
// outdoor support independently of the RGB difference being measured.
if (Zone>31.5) return amount>=.65 ? float3(1.,0.,1.) : float3(0.,.9,1.);
float lum = dot(albedo,float3(.25,.60,.15));
float chroma = saturate((moss.a-.25)*2.);
float3 olive = lerp(float3(.21,.36,.065),float3(.125,.34,.028),chroma);
float3 patina = (lum+.019)*olive*clamp(.025+2.35*moss.b,.33,1.36);
albedo=lerp(albedo,patina,amount);
Bent = normalize(N0.rgb + float3((moss.rg*2.-1.)*amount*1.22,0.));

// A drip starts under a ledge. Change width and length along the wall.
float lines=p.noise(plane/float2(16.,178.)+spot*.14);
float depth=53.+150.*lines;
float runoff=smoothstep(-3.,8.,lip)*(1.-smoothstep(depth*.54,depth,lip));
float streak=smoothstep(.30,.75,lines+grain*.36)*(.73+.27*wet);
albedo *= 1.-gain*wall*streak*runoff*.85;
return albedo;
"""


def constants(field):
    return ",\n".join("float4("+",".join("%.10g"%x for x in profiles.get(str(i),{}).get(field,[0]*4))+")"
                      for i in range(32))


def texture(name,cover):
    task = u.AssetImportTask()
    task.filename = str(data/(name+".png"))
    task.destination_path = root.rstrip("/")
    task.destination_name = name
    task.automated = True
    task.replace_existing = True
    task.save = False
    shared.tools.import_asset_tasks([task])
    tex = lib.load_asset(root+name)
    if not tex or tex not in task.get_objects():
        raise RuntimeError("Import failed "+name)
    comp = u.TextureCompressionSettings
    tex.set_editor_property("srgb",False)
    tex.set_editor_property("compression_settings",comp.TC_EDITOR_ICON if cover else comp.TC_MASKS)
    if cover:
        tex.set_editor_property("mip_gen_settings",u.TextureMipGenSettings.TMGS_NO_MIPMAPS)
        tex.set_editor_property("never_stream",True)
    shared.save(tex)
    return tex


def patch(mat,scan,cover):
    code = HLSL.replace("RECT_ARRAY",constants("rect")).replace("MAP_ARRAY",constants("data"))
    code = code.replace("SLOT_ARRAY",",".join(str(profiles.get(str(i),{}).get("slot",0)) for i in range(32)))
    old = edit.get_material_property_input_node(mat,props.MP_BASE_COLOR)
    if isinstance(old,u.MaterialExpressionCustom) and old.get_editor_property("description")=="JointMoss":
        old.set_editor_property("code",code)
        cover_node = edit.get_inputs_for_material_expression(mat,old)[-1]
        cover_node.set_editor_property("sampler_type",u.MaterialSamplerType.SAMPLERTYPE_LINEAR_COLOR)
    else:
        def node(cls, y, **values):
            n = edit.create_material_expression(mat,cls,-600,1600+y)
            for key,value in values.items():
                n.set_editor_property(key,value)
            return n

        def original(prop):
            return edit.get_material_property_input_node(mat,prop),edit.get_material_property_input_node_output_name(mat,prop)

        # Reuse the already sampled (and on local blends, mixed) Mask.
        names = list(edit.get_material_expression_input_names(old))
        if "Mask" in names:
            mask = edit.get_inputs_for_material_expression(mat,old)[names.index("Mask")]
        else:
            todo = [edit.get_material_property_input_node(mat,props.MP_ROUGHNESS)]
            seen = set()
            while todo:
                mask = todo.pop()
                if not mask or mask in seen:
                    continue
                seen.add(mask)
                if (isinstance(mask,u.MaterialExpressionTextureSampleParameter2D)
                        and str(mask.get_editor_property("parameter_name"))=="Mask"):
                    break
                todo.extend(edit.get_inputs_for_material_expression(mat,mask))
            else:
                raise RuntimeError("Missing world Mask in "+mat.get_name())
        mask_slot = "RGBA" if isinstance(mask,u.MaterialExpressionTextureSample) else ""
        sampler = u.MaterialSamplerType
        inputs = [
            ("C0",*original(props.MP_BASE_COLOR)),("N0",*original(props.MP_NORMAL)),("M",mask,mask_slot),
            ("Zone",node(u.MaterialExpressionScalarParameter,0,parameter_name="WeatherMap",default_value=0.,
                         use_custom_primitive_data=True,primitive_data_index=4),""),
            ("Surface",node(u.MaterialExpressionScalarParameter,130,parameter_name="MossKind",default_value=0.),""),
            ("Pos",node(u.MaterialExpressionWorldPosition,260),""),
            ("Eye",node(u.MaterialExpressionCameraPositionWS,390),""),
            ("Geo",node(u.MaterialExpressionVertexNormalWS,520),""),
            ("TileUV",node(u.MaterialExpressionTextureCoordinate,650),""),
            ("Scan",node(u.MaterialExpressionTextureObject,800,texture=scan,sampler_type=sampler.SAMPLERTYPE_MASKS),""),
            ("Cover",node(u.MaterialExpressionTextureObject,1080,texture=cover,sampler_type=sampler.SAMPLERTYPE_LINEAR_COLOR),"")]
        pins = []
        for name,_,_ in inputs:
            pin = u.CustomInput()
            pin.set_editor_property("input_name",name)
            pins.append(pin)
        out = u.CustomOutput()
        out.set_editor_property("output_name","Bent")
        out.set_editor_property("output_type",typ)
        final = node(u.MaterialExpressionCustom,1420,description="JointMoss",code=code,output_type=typ,
                     inputs=pins,additional_outputs=[out])
        for name,source,slot in inputs:
            if not edit.connect_material_expressions(source,slot,final,name):
                raise RuntimeError("Missing connection "+name+" "+str(slot))
        for slot,prop in [("",props.MP_BASE_COLOR),("Bent",props.MP_NORMAL)]:
            if not edit.connect_material_property(final,slot,prop):
                raise RuntimeError("Missing output "+slot)
    shared.save(mat)


def install():
    scan = texture("T_MossScan",False)
    cover = texture("T_MossCover",True)
    masters = {}
    for path,kind in plan["instances"].items():
        inst = lib.load_asset(path)
        parent = inst.get_editor_property("parent")
        src = parent.get_path_name().split(".")[0]
        dest = src if src.startswith(root) else root+src[6:].replace("/","_")
        if dest not in masters:
            shared.say("Installing",dest)
            mat = lib.load_asset(dest) if lib.does_asset_exist(dest) else lib.duplicate_asset(src,dest)
            patch(mat,scan,cover)
            masters[dest] = mat
        if src!=dest:
            edit.set_material_instance_parent(inst,masters[dest])
        edit.set_material_instance_scalar_parameter_value(inst,"MossKind",float(kind))
        if edit.get_material_instance_scalar_parameter_value(inst,"MossKind")!=kind:
            raise RuntimeError("Missing parameter "+path)
        shared.save(inst)
    shared.say("READY moss",len(masters),len(plan["instances"]))


install()
