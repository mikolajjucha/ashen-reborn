from glb import *
import disp_grid
import re,collections,io,sys,zipfile
from PIL import Image,ImageOps
from codec import decode,files,get
import os
import entlump
root=Path(os.environ["RB_HOST"])/"game"
b=(root/'ashen_r2/maps/l00.bsp').read_bytes()
def lump(i):
 if i==0 and (e:=entlump.override()):return e[0]
 p,n=struct.unpack_from('<ii',b,8+i*16);return b[p:p+n]
def items(i,fmt):return list(struct.iter_unpack('<'+fmt,lump(i)))
def enc(im):
 buf=io.BytesIO();im.save(buf,'PNG',compress_level=2);return buf.getvalue()
def gl(p,origin=(1408,320,-416)):
 v=(np.asarray(p,dtype=float)-np.asarray(origin))*0.0254
 return v[..., [0,2,1]]*[1,1,-1]
_SURFACES=[('wood_table_worn','wood|plank|barrel|door|beam'),('rusty_metal_02','metal|chain|iron|grill'),('rock_surface','mud|ground|soil|gravel|bones|earth|dirt'),('rock_boulder_cracked','cliff|brokenwall|rock|cave'),('rock_04','pave|floor|sandstone|stairs|ground'),('grey_plaster_02','plaster|flashback|ceiling'),('old_sandstone_02','stone|wall|border|arch')]
def _basekey(s):
 # Frozen rule of the base Lab conversion: its imported material set and the
 # L01_A material count check depend on it.
 for k,pat in _SURFACES:
  if re.search(pat,s):return k
 return 'old_sandstone_02'
def matkey(s):
 # "environment" is not iron and a doorway is an opening, not a wooden door.
 s=re.sub('environments?|door_?ways?|door_?frames?','',s.lower().replace('\\','/'))
 # The file name says more about the surface than its folders.
 for part in (s.rsplit('/',1)[-1],s):
  for k,pat in _SURFACES:
   if re.search(pat,part):return k
 return 'old_sandstone_02'
def bake(f,name,base=None,normal=None,n=1024,substrate=None,exact=False):
 k=substrate or matkey(name)
 def rgb(tag):
  im=Image.open(Path(os.environ["RB_PBR"])/(k+"-"+tag+".jpg")).convert('RGB')
  if exact:
   im.thumbnail((n,n),Image.Resampling.LANCZOS);return im
  return im.resize((n,n),Image.Resampling.LANCZOS)
 al=base.convert('RGB') if base is not None else rgb('Diffuse')
 al.thumbnail((n,n))
 cutoff=base.info.get('ashen_alpha') if base is not None else None
 if cutoff is not None:
  # Scaled apart from the colour, so hidden texels cannot darken the edges.
  mask=base.getchannel('A');mask.thumbnail((n,n));al.putalpha(mask)
 def finish(i):
  if cutoff is not None:f.j['materials'][i].update(alphaMode='MASK',alphaCutoff=cutoff)
  return i
 if exact and base is not None:
  # An original albedo keeps its own normal only; otherwise use tiny neutral
  # maps instead of an unrelated substrate's relief and ORM at full size.
  if normal is not None:
   nm=normal.convert('RGB');nm.thumbnail((n,n))
   r,g,bb=nm.split();nm=Image.merge('RGB',(r,ImageOps.invert(g),bb))
  else:nm=Image.new('RGB',(16,16),(128,128,255))
  low=re.sub('environments?','',name.lower())
  # Callers that name a substrate have already decided what the surface is.
  surface=base.info.get('ashen_surface') if substrate is None else None
  if surface:low=surface;metal=any(t in surface for t in ('metal','chain','iron','steel','grate'))
  else:metal=k=='rusty_metal_02' or any(t in low for t in ('metal','iron','chain','steel'))
  if metal:rough,metalness=150,200
  elif 'wood' in low or 'plank' in low:rough,metalness=215,0
  elif 'leather' in low:rough,metalness=205,0
  else:rough,metalness=225,0
  orm=Image.new('RGB',(16,16),(255,rough,metalness))
  return finish(f.material(name,enc(al),enc(nm),enc(orm),metal=1))
 nm=normal.convert('RGB') if normal is not None else rgb('nor_dx')
 nm.thumbnail((n,n))
 r,g,bb=nm.split();nm=Image.merge('RGB',(r,ImageOps.invert(g),bb))
 rough=rgb('Rough').getchannel(0)
 orm=Image.merge('RGB',(rgb('AO').getchannel(0),rough,Image.new('L',rough.size,175 if k=='rusty_metal_02' else 0)))
 return finish(f.material(name,enc(al),enc(nm),enc(orm),metal=1))
_readmatcache={}
_problems={}
def problem(name):
 """Why the last lookup of this material lost something, or None."""
 return _problems.get(name)
def readmat(name):
 if name in _readmatcache:return _readmatcache[name]
 pair=None
 p=root/'ashen_r2/materials/ashenr1'
 if (p/(name+'.vtf')).exists() and (p/(name+'_n.vtf')).exists():
  try:pair=[decode((p/(name+t+'.vtf')).read_bytes()) for t in ('','_n')]
  except Exception as e:_problems[name]='ashenr1: '+(str(e) or type(e).__name__)
 _readmatcache[name]=pair
 return pair
def _cleanpath(path):
 if not path:return None
 path=re.sub('/+','/',path.replace('\\','/')).strip().strip('/').lower()
 if path.startswith('materials/'):path=path[10:]
 if path.endswith(('.vtf','.vmt')):path=path[:-4]
 if not path or '..' in path.split('/'):return None
 return path
_pakcache=(None,{})
def _pak():
 """Files packed inside the current BSP (lump 40), by lower-case path."""
 global _pakcache
 if _pakcache[0] is b:return _pakcache[1]
 found={};raw=lump(40)
 if raw:
  try:
   z=zipfile.ZipFile(io.BytesIO(raw))
   found={i.filename.replace('\\','/').lower():(z,i) for i in z.infolist()}
  except zipfile.BadZipFile:_problems['BSP']='nieczytelny pakiet plików mapy (lump 40)'
 _pakcache=(b,found);return found
_loosefiles=None
def _loose():
 """Unpacked materials by lower-case path, in gameinfo.txt search order."""
 global _loosefiles
 if _loosefiles is not None:return _loosefiles
 folders=['ashen_r2'];info=root/'mm/gameinfo.txt'
 if info.exists():
  text=re.sub(r'//[^\n]*','',info.read_text('latin1'))
  paths=re.search(r'(?i)"?SearchPaths"?\s*\{([^{}]*)\}',text)
  if paths:folders+=[x.replace('\\','/').replace('|gameinfo_path|','mm/') for x in re.findall(r'(?im)^\s*"?Game"?[ \t]+"?([^"\s]+)',paths[1])]
 _loosefiles={}
 for folder in dict.fromkeys(folders):
  top=root/folder/'materials'
  for path in sorted(top.rglob('*')) if top.is_dir() else ():
   if path.suffix.lower() in ('.vmt','.vtf'):_loosefiles.setdefault(path.relative_to(top).as_posix().lower(),path)
 return _loosefiles
def _material_file(rel):
 """Bytes of materials/<rel>; the map package wins, as in Source."""
 packed=_pak().get('materials/'+rel)
 if packed:return packed[0].read(packed[1])
 p=_loose().get(rel)
 if p:return p.read_bytes()
 for prefix in ('mm/materials/','materials/'):
  if prefix+rel in files:return get(prefix+rel)
 return None
_vmttoken=re.compile(r'//[^\n]*|"([^"]*)"|([{}])|\[[^\]\n]*\]|([^\s{}"]+)')
def _parse_vmt(text):
 """(shader, parameters); nested blocks are dicts and the first key wins."""
 tokens=[]
 for m in _vmttoken.finditer(text):
  if m.group(1) is not None:tokens.append((0,m.group(1)))
  elif m.group(2):tokens.append((1,m.group(2)))
  elif m.group(3):tokens.append((0,m.group(3)))
 def block(i):
  out={}
  while i<len(tokens):
   brace,key=tokens[i];i+=1
   if brace:
    if key=='}':break
    continue
   if i>=len(tokens):break
   brace,value=tokens[i]
   if brace and value=='}':continue
   i+=1
   if brace:value,i=block(i)
   out.setdefault(key.lower(),value)
  return out,i
 top,_=block(0)
 for shader,params in top.items():
  if isinstance(params,dict):return shader,params
 return None,{}
def _vmt_params(name,depth=0):
 """Parameters of a VMT with its patch/include chain applied, or None."""
 raw=_material_file(name+'.vmt') if name and depth<8 else None
 if raw is None:return None
 shader,params=_parse_vmt(raw.decode('latin1'))
 if shader!='patch':return params
 include=params.get('include')
 parent=_vmt_params(_cleanpath(include) if isinstance(include,str) else None,depth+1)
 if parent is None:return None
 parent=dict(parent)
 for part in ('insert','replace'):
  if isinstance(params.get(part),dict):parent.update(params[part])
 return parent
# vbsp renames surfaces: maps/<map>/<material>_<x>_<y>_<z> for cubemaps and
# _wvt_patch for blends on plain brushes.
_mapvariant=re.compile(r'^maps/[^/]+/(.+?)(?:_wvt_patch)?(?:_-?\d+_-?\d+_-?\d+)?$')
def original_name(name):
 """Material path before vbsp made a per-map variant of it."""
 m=_mapvariant.match(name)
 return m.group(1) if m else name
def _switch(params,key):
 value=params.get(key)
 try:return isinstance(value,str) and float(value)!=0
 except ValueError:return False
def _uvscale(params):
 """Scale of $basetexturetransform; rotated ones are left alone."""
 text=params.get('$basetexturetransform')
 m=re.search(r'scale\s+(\S+)\s+(\S+)\s+rotate\s+(\S+)',text,re.I) if isinstance(text,str) else None
 try:x,y,turn=map(float,m.groups()) if m else (1.,1.,0.)
 except ValueError:return 1.,1.
 return (x,y) if x>0 and y>0 and turn==0 else (1.,1.)
_vmtcache={};_paircache={};_vtfcache={}
def _tex(path):
 """(image, None) or (None, reason) for a texture path."""
 path=_cleanpath(path if isinstance(path,str) else None)
 if not path:return None,'brak ścieżki tekstury'
 if path not in _vtfcache:
  try:
   raw=_material_file(path+'.vtf')
   _vtfcache[path]=(decode(raw),None) if raw is not None else (None,'brak pliku '+path+'.vtf')
  except Exception as e:_vtfcache[path]=(None,path+'.vtf: '+(str(e) or type(e).__name__))
 return _vtfcache[path]
def vmt_pair(name):
 """Exact Source material for a texture path, or None for a safe fallback.

 The base image carries what the two images cannot say in its info dict:
 ashen_alpha (glTF mask cutoff), ashen_surface, ashen_scale (UV scale) and
 ashen_blend (second terrain texture, its normal map and surface).
 """
 name=_cleanpath(name)
 if not name:return None
 if name in _vmtcache:return _vmtcache[name]
 pair=None
 try:
  params=None;source=name
  for source in dict.fromkeys((name,original_name(name))):
   params=_vmt_params(source)
   if params is not None:break
  found=params or {}
  reason=None if params is not None else 'brak pliku VMT'
  base=None
  for path in dict.fromkeys((found.get('$basetexture'),source,name)):
   if path is None:continue
   base,error=_tex(path)
   if base is not None:basepath=_cleanpath(path);break
   # The texture the VMT itself names is the useful one to report.
   if reason is None:reason=error
  if base is None:_problems[name]=reason or 'brak tekstury bazowej'
  else:
   normal=None;normalpath=None;lost=None
   if found.get('$bumpmap'):
    normalpath=found['$bumpmap'];normal,lost=_tex(normalpath)
   if normal is None:
    for path in (source+'_normal',source+'_n'):
     normal,_=_tex(path)
     if normal is not None:normalpath=path;break
   if normal is None and lost:_problems[name]='mapa normalnych: '+lost
   alpha=None
   if _switch(found,'$alphatest'):
    try:alpha=float(found.get('$alphatestreference') or .5)
    except (TypeError,ValueError):alpha=.5
    if not 0<alpha<1:alpha=.5
   # Nanite draws masked but not translucent surfaces, so use a soft mask.
   elif _switch(found,'$translucent'):alpha=.25
   surface=found.get('$surfaceprop');surface=surface.lower() if isinstance(surface,str) else None
   second=lambda k:found[k].lower() if isinstance(found.get(k),str) else None
   blend=(second('$basetexture2'),second('$bumpmap2'),second('$surfaceprop2')) if second('$basetexture2') else None
   scale=_uvscale(found)
   # Variants that differ only by their cubemap share one pair.
   key=(basepath,_cleanpath(normalpath) if normal is not None else None,alpha,surface,blend,scale)
   if key not in _paircache:
    base=base.copy();base.info.update(ashen_alpha=alpha,ashen_surface=surface,ashen_blend=blend,ashen_scale=scale)
    _paircache[key]=[base,normal]
   pair=_paircache[key]
 except Exception as e:
  pair=None;_problems[name]=str(e) or type(e).__name__
 _vmtcache[name]=pair
 return pair
def blend_pair(pair):
 """(second terrain material, None) or (None, reason) for a blend pair."""
 path,normalpath,surface=pair[0].info['ashen_blend']
 base,lost=_tex(path)
 if base is None:return None,lost
 normal,_=_tex(normalpath)
 base=base.copy();base.info['ashen_surface']=surface
 return [base,normal],None
def _brightpave_pair(name):
 """Material for the maps/l00 blend_l00_brightpavebones cubemap variants,
 with the matching real bright paving when no VMT resolves."""
 if not name.startswith('maps/l00/') or not Path(name).name.startswith('blend_l00_brightpavebones'):return None
 pair=vmt_pair(name)
 if pair is None:
  stem=Path(original_name(name)).name
  matches=[k for k in files if Path(k).name==stem+'.vmt']
  if len(matches)==1:
   key=matches[0]
   if key.startswith('mm/'):key=key[3:]
   pair=vmt_pair(key)
 if pair is None:pair=readmat('l08_pavestone_bright')
 return pair
_ASHENR1=('l00_stone_base','l00_plaster','l00_frieze_border','l00_wall_frieze_a','l00_wall_frieze_b','l00_stoneblocks','l00_stone_plaster2','l08_pavestone_bright','l12_pavestone')
# Confirmed in BSP (generic/l00/<key>): the VMT base/bump textures of these
# differ from ashenr1/<key>.vtf, so the VMT wins over readmat.
_VMTFIRST=('l00_stone_base','l00_plaster','l00_stoneblocks','l00_stone_plaster2')
MAX_EXACT=256
# Nanite accepts 64 materials per mesh; leave room for every substitute.
MAX_SECTOR=64-len(_SURFACES)
def _exact(name):
 """Real textures of a world surface, or None."""
 key=Path(original_name(name)).name
 if key in _VMTFIRST:return vmt_pair(name) or readmat(key)
 if key in _ASHENR1:return readmat(key) or vmt_pair(name)
 return _brightpave_pair(name) or readmat(key) or vmt_pair(name)
def _blend_file(blends,output):
 """Second terrain materials on small carrier quads, for the UE import."""
 names={k:k+'_B' for k,(pair,_) in blends.items() if pair}
 Path(output).unlink(missing_ok=True)
 if not names:return {}
 f=File();f.j.update(meshes=[],nodes=[]);f.j['scenes'][0]['nodes']=[]
 for i,(k,name) in enumerate(sorted(names.items())):
  f.j['meshes'].append(dict(name='Blend%03d'%i,primitives=[]));f.j['nodes'].append(dict(name='Blend%03d'%i,mesh=i));f.j['scenes'][0]['nodes'].append(i)
  f.part([[0,0,0],[1,0,0],[1,0,1],[0,0,1]],[[0,0],[1,0],[1,1],[0,1]],[[0,1,2],[0,2,3]],bake(f,name,*blends[k][0],n=2048,exact=True))
 f.save(output);return names
def world(output='assets/L00Stone.glb',prefix='',manifest='world.json',resolve_materials=False):
 s=lump(43)
 names=[s[i:].split(b'\0')[0].decode('latin1').lower() for i, in items(44,'i')]
 tex=[(names[i],w,h) for i,w,h in items(2,'12xiii8x')]
 infos=items(6,'8f56xii')
 vertices=np.frombuffer(lump(3),'<f4').reshape(-1,3)
 edges=np.frombuffer(lump(12),'<u2').reshape(-1,2)
 se=np.frombuffer(lump(13),'<i4')
 surf=vertices[edges[abs(se),(se<0).astype(int)]]
 planes=np.array(items(1,'4f4x'))[:,:3]
 disp=np.frombuffer(lump(33),'<f4').reshape(-1,5)
 count=items(14,'9f4i')[0][-1]
 faces=items(7,'HBxihhh2x4xif28x')
 groups={};uses=collections.Counter();stats=collections.Counter();resolved={};chosen={};shared={};substitutes={};notes={};blends={};paths={}
 library=None
 if resolve_materials and os.environ.get('RB_SHARED'):import shared_skip as library
 def note(table,name,**row):
  row=table.setdefault((name,row['reason']),dict(name=name,faces=0,area=0.,**row));row['faces']+=1;row['area']+=area
 def choose(name):
  """(material key, reason for a substitute or None) for a world surface."""
  pair=_exact(name)
  if pair is None:return matkey(original_name(name)),problem(name) or problem(Path(original_name(name)).name) or 'brak tekstury'
  same=(id(pair),matkey(original_name(name)))
  if same not in shared:
   if len(resolved)>=MAX_EXACT:return matkey(original_name(name)),'limit %d materiałów'%MAX_EXACT
   stem=label=original_name(name).replace('/','_');n=1
   while label in resolved or any(label==k for k,_ in _SURFACES):n+=1;label=stem+'_v%d'%n
   shared[same]=label;resolved[label]=pair
  return shared[same],None
 for i,(p,side,start,num,tid,di,off,area) in enumerate(faces[:count]):
  *uvs,flags,j=infos[tid];name,w,h=tex[j]
  if flags&(0x80|4|2) or name.startswith(('tools/','effects/','decals/','sprites/')) or num<3 or (entlump.ported_later() and 'dev/dev_windowportal' in name.lower()):stats['hidden']+=1;continue
  pts=surf[start:start+num].astype(float)
  # planenum already names the facing plane; dface.side must not flip it again.
  normal=planes[p]
  if di>=0 and num==4:
   x,y,z,at,_,power=struct.unpack_from('<3f3i',lump(26),di*176)
   pts=np.roll(pts,-np.argmin(np.linalg.norm(pts-[x,y,z],axis=1)),axis=0)
   size=2**power+1
   vx,vy=np.meshgrid(np.linspace(0,1,size),np.linspace(0,1,size))
   a=vx.ravel()[:,None];c=vy.ravel()[:,None]
   pts=(1-a)*((1-c)*pts[0]+c*pts[1])+a*((1-c)*pts[3]+c*pts[2])
   dv=disp[at:at+size*size];basepts=pts.copy()
   pts+=dv[:,:3]*dv[:,3:4]
   tri = disp_grid.triangles(size)
   stats['terrain']+=1
  else:
   basepts=pts
   tri=np.array([(0,k,k+1) for k in range(1,len(pts)-1)])
  cross=np.cross(basepts[tri[:,1]]-basepts[tri[:,0]],basepts[tri[:,2]]-basepts[tri[:,0]])
  keep=abs(cross@normal)>.001
  tri=tri[keep]
  if not len(tri):stats['zero']+=1;continue
  if (cross[keep][0]@normal)<0:tri=tri[:,[0,2,1]]
  if resolve_materials:
   name=_cleanpath(name) or name
   if name not in chosen:chosen[name]=choose(name)
   key,reason=chosen[name]
   if reason is None:paths.setdefault(key,name)
  else:
   key=Path(name).name
   if key not in _ASHENR1:key=_basekey(name)
  center=pts.mean(0)
  sector=tuple(np.floor(center/1300).astype(int))
  bucket=groups.setdefault(sector,{});rescale=1
  if resolve_materials:
   if reason is None and key not in bucket and sum(k in resolved for k in bucket)>=MAX_SECTOR:
    key,reason=matkey(original_name(name)),'limit %d materiałów w części świata'%MAX_SECTOR
   if reason:note(substitutes,name,reason=reason,substitute=key)
   else:
    if problem(name):note(notes,name,reason=problem(name))
    real=resolved[key][0]
    if real.info.get('ashen_blend'):
     if key not in blends:blends[key]=blend_pair(resolved[key])
     if blends[key][1]:note(notes,name,reason='druga tekstura terenu: '+blends[key][1])
    if 'ashen_scale' in real.info:
     # Source divides by the real texture size, not the one stored in the BSP.
     rescale=np.array(real.info['ashen_scale'])*[w,h]/real.size
  pos,uv,inds,weight=bucket.setdefault(key,([],[],[],[]))
  t=np.array(uvs).reshape(2,4)
  coords=(basepts@t[:,:3].T+t[:,3])/np.array([max(w,1),max(h,1)])*rescale
  weight.extend(np.clip(dv[:,4]/255,0,1) if di>=0 and num==4 else [0.]*len(pts))
  inds.extend((tri+len(pos)).tolist());pos.extend(gl(pts));uv.extend(coords.tolist())
  stats['faces']+=1;stats['tris']+=len(tri);uses[key]+=1
 print(stats,len(groups),uses,flush=True)
 f=File()
 if prefix:f.j['asset']['generator']='Reborn 0.3.0-beta.1 local '+prefix.rstrip('_')+' reader'
 mats={};stubbed=set()
 for k in uses:
  asset=library and library.material(paths.get(k))
  if asset:mats[k]=library.stub(f,asset);stubbed.add(k);continue
  pair=resolved.get(k) or (None if resolve_materials else readmat(k))
  if pair:mats[k]=bake(f,k,*pair,n=2048 if resolve_materials else 1024,exact=resolve_materials)
  else:mats[k]=bake(f,k,substrate=k if not k.startswith('l0') and not k.startswith('l1') else _basekey(k),n=2048 if resolve_materials else 1024,exact=resolve_materials)
 f.j['meshes']=[];f.j['nodes']=[];f.j['scenes'][0]['nodes']=[]
 for i,(sec,subset) in enumerate(sorted(groups.items())):
  key=prefix+'Sector%03d'%i
  f.j['meshes'].append(dict(name=key,primitives=[]));f.j['nodes'].append(dict(name=key,mesh=i));f.j['scenes'][0]['nodes'].append(i)
  # Vertex alpha is the share of the second terrain texture, as in Source.
  # UE stores vertex colours per mesh and paints the primitives without them
  # red, so one blend surface makes every other surface here carry white.
  mixed=any(blends.get(k,(None,))[0] for k in subset)
  for k,(p,u,ind,weight) in subset.items():
   color=None
   if mixed:color=np.column_stack([np.ones((len(weight),3)),weight if blends.get(k,(None,))[0] else np.ones(len(weight))])
   f.part(p,u,ind,mats[k],color)
 f.save(output)
 if manifest:Path(manifest).write_text(json.dumps(dict(stats=stats,materials=uses,groups=len(groups),resolved=len(resolved))))
 result=dict(stats=dict(stats),materials=dict(uses),groups=len(groups),resolved=len(resolved))
 if resolve_materials:
  result['blends']=_blend_file({k:v for k,v in blends.items() if k not in stubbed},Path(output).with_name('L00Blend.glb'))
  order=lambda table:sorted((dict(r,area=round(r['area'])) for r in table.values()),key=lambda r:(-r['area'],r['name'],r['reason']))
  result.update(substitutes=order(substitutes),notes=order(notes))
 return result
def light(output='lights.json'):
 ent=[dict(re.findall(r'"([^"]+)"\s*"([^"]*)"',x)) for x in re.findall(r'\{[^{}]*\}',lump(0).decode('latin1'))]
 l=[]
 for e in ent:
  if e.get('classname') not in ('light','light_spot'):continue
  try:p=list(map(float,e['origin'].split()));v=list(map(float,e.get('_light','255 175 90 200').split()))
  except:continue
  if len(v)==4 and v[-1]>0:l.append([p,v])
 Path(output).write_text(json.dumps(l));print('lights',len(l))
 return l
if __name__=='__main__':light();world()
