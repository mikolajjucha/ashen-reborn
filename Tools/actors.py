import os
from rig import *
from firstperson import camera_space
def init():
 f=File();f.j['meshes']=[];f.j['nodes']=[];f.j['scenes'][0]['nodes']=[];return f
def new(f,key):
 i=len(f.j['meshes']);f.j['meshes'].append(dict(name=key,primitives=[]));f.j['nodes'].append(dict(name=key,mesh=i));f.j['scenes'][0]['nodes'].append(i)
def original(key,dirs):
 key=key.lower()
 if key=='player_gloves_1_left':key='player_gloves_1'
 pair=readmat(key)
 if pair:return pair
 for d in dirs:
  folder=d.lower().replace('\\','/').strip('/')
  pair=vmt_pair(folder+'/'+key)
  if pair:return pair
 for d in dirs:
  base='mm/materials/'+d.lower().replace('\\','/').strip('/')+'/'+key
  if base+'.vtf' in files:
   try:
    return [decode(get(base+'.vtf')),decode(get(base+'_normal.vtf')) if base+'_normal.vtf' in files else None]
   except:pass
def dress(f,label,dirs,nm,cache,prefix):
 """(material, reason for a substitute or None) for one model part."""
 if os.environ.get('RB_SHARED'):
  import shared_skip
  for d in dirs:
   asset=shared_skip.material(d.replace('\\','/').strip('/')+'/'+label)
   if asset:return shared_skip.stub(f,asset),None
 pair=original(label,dirs);k=matkey(label+' '+nm);key=(label,tuple(dirs)) if pair else k
 if key not in cache:
  name=prefix+re.sub('[^A-Za-z0-9]+','_',label if pair else k)+'_%d'%len(cache)
  if pair:cache[key]=bake(f,name,*pair,n=2048,exact=True,substrate=None if pair[0].info.get('ashen_surface') else k)
  else:cache[key]=bake(f,name,n=512,substrate=k)
 if pair:return cache[key],None
 reasons=(problem(d.lower().replace('\\','/').strip('/')+'/'+label) for d in dirs)
 return cache[key],next(filter(None,reasons),None) or 'brak tekstury'
def extras(output='assets/Details.glb',manifest='props.json',resolve_materials=False,existing_props=None):
 f=init();paths={};mat={};texmat={};errors=[];inst=[];substitutes=[]
 preferred={}
 if existing_props and Path(existing_props).exists():
  try:preferred=json.loads(Path(existing_props).read_text()).get('paths',{})
  except Exception:preferred={}
 used=set(preferred.values())
 for nm,p,r in props():
  if 'models/fx/' in nm:continue
  if nm not in paths:
   try:
    m,bones,a,parts,dirs=data(nm)
    assert parts and all(len(faces)>0 for _,faces in parts)
   except Exception as e:errors.append([nm,str(e)]);continue
   if nm in preferred:key=preferred[nm]
   else:
    idx=0
    while 'Detail%03d'%idx in used:idx+=1
    key='Detail%03d'%idx;used.add(key)
   paths[nm]=key;new(f,key)
   for label,faces in parts:
    done=False
    if resolve_materials:
     pair=original(label,dirs)
     if pair:
      mk=(label,tuple(dirs))
      if mk not in texmat:texmat[mk]=bake(f,'LocalTex'+str(len(texmat)),*pair,n=2048,exact=True)
      f.part(gl(a[:,4:7],[0,0,0]),a[:,10:12],faces,texmat[mk]);done=True
    if done:continue
    k=matkey(label+' '+nm)
    if 'skull' in nm or 'bones' in nm:k='old_sandstone_02'
    if 'light' in nm or 'ring' in nm:k='rusty_metal_02'
    if resolve_materials:substitutes.append(dict(name=label,model=nm,substitute=k,triangles=len(faces),reason=next(filter(None,(problem(d.lower().replace('\\','/').strip('/')+'/'+label) for d in dirs)),None) or 'brak tekstury'))
    if k not in mat:mat[k]=bake(f,'Prop'+str(len(mat)),n=512,substrate=k)
    f.part(gl(a[:,4:7],[0,0,0]),a[:,10:12],faces,mat[k])
  inst.append([paths[nm],p,r])
 f.save(output);Path(manifest).write_text(json.dumps(dict(inst=inst,paths=paths,errors=errors)))
 print('props',len(paths),len(inst),errors[:2],flush=True)
 return dict(paths=len(paths),inst=len(inst),errors=errors,resolved=len(texmat),substitutes=substitutes)
def actorpack():
 f=init()
 arms=data('models/npc/player/first_basic.mdl');guard=data('models/npc/necroguard/npc_necroguard.mdl');sword=data('models/items/weapons/sword_short/sword_short.mdl')
 anim=get('mm/models/npc/player/first_animations_basic.mdl');npc=get('mm/models/npc/guard/npc_guard_combat_animations.mdl');parry=get('mm/models/npc/player/first_animations_sword.mdl')
 mats={}
 def part(obj,vs):
  for key,tri in obj[3]:
   if key not in mats:
    pair=original(key,obj[4])
    if not pair:pair=readmat('player_leather_2')
    mats[key]=bake(f,'Local_'+key,*pair,n=1024,substrate='brown_leather' if 'player' in key else 'rusty_metal_02')
   f.part(gl(vs,[0,0,0]),obj[2][:,10:12],tri,mats[key])
 m=arms[0];x=I(m,244)+3*92
 assert st(m,x+I(m,x))=='RightHand'
 attach=np.eye(4);attach[:3]=np.array(struct.unpack_from('<12f',m,x+12)).reshape(3,4)
 frames={}
 for tag,md,idx,step in [('Idle',anim,18,8),('Kick',anim,80,1),('Block',parry,57,1),('Step',anim,3,3)]:
  h=I(md,184)+100*idx;length=I(md,h+16)
  frames[tag]=[]
  for n in range(0,length,step):
   q=pose(md,idx,n);pts=skin(arms,q)
   hand=q[9]@attach
   sw=sword[2][:,4:7].copy()
   sw=np.column_stack([-sw[:,1],sw[:,0],sw[:,2]])@hand[:3,:3].T+hand[:3,3]
   key='Arms'+tag+('%03d'%n);new(f,key)
   part(arms,camera_space(q,pts));part(sword,camera_space(q,sw))
   frames[tag].append([key,n,camera_space(q,hand[:3,3][None,:])[0].tolist()])
  print(tag,len(frames[tag]),frames[tag][0][2],flush=True)
 for tag,idx,step in [('Guard',1,10),('Hit',95,2),('Fall',77,2),('Ground',125,10)]:
  h=I(npc,184)+100*idx;length=I(npc,h+16);frames[tag]=[]
  for n in range(0,length,step):
   q=pose(npc,idx,n);pts=skin(guard,q)
   key='Body'+tag+('%03d'%n);new(f,key);part(guard,pts)
   frames[tag].append([key,n])
  print(tag,len(frames[tag]),flush=True)
 f.save('assets/Actors.glb')
 Path('poses.json').write_text(json.dumps(frames))
if __name__=='__main__':actorpack();extras()
