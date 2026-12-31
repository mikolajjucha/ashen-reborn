from pathlib import Path
import struct,sys,json,math
project=Path(__file__).resolve().parents[1]
base=project/'Private'
sys.path.insert(0,str(project/'Unreal/Content/Python'))
sys.path.insert(0,str(Path(__file__).resolve().parent))
import rb_wire as rb
from guard_motion import GuardMotionTracker,in_fall_region
poses=json.loads((base/'poses.json').read_text())
names=[p[0] for group in poses.values() for p in group]
strike=json.loads((base/'strikes.json').read_text())
strike_start=len(names)
strike_ns=strike['duration_ms']*1_000_000
names.extend(strike['frames'])
def select(k,i):return names.index(poses[k][min(len(poses[k])-1,max(int(i),0))][0])
fmt=struct.Struct('<4sQI9f3i')
# Bow guards use the existing placeholder guard poses until a bow mesh and
# bow-specific animation data are available; neither is currently imported.
GUARD_CLASSNAMES={'npc_necro_guard','npc_necro_guard_bow'}
def guard_pose(pt,ms):
  # Only this part of L00 was calibrated against the kick into the pit.
  x,y,z=pt
  if in_fall_region(pt):
   if z<-502:return select('Ground',ms//150%9)
   if y>429:return select('Fall',(y-429)/25)
   if y<404:return select('Hit',(404-y)/3)
  return select('Guard',ms//400%29)
def motion_pose(motion,ms):
  # Same calibrated pose groups, driven by the measured ragdoll body.
  if motion.kind=='ground':return select('Ground',ms//150%9)
  if motion.kind=='hit':return select('Hit',(404-motion.center_y)/3)
  if motion.center_y>429:return select('Fall',(motion.center_y-429)/25)
  return select('Fall',0)
class Stream:
 def __init__(self):
  self.block=False;self.kick=-10**10;self.prev=None;self.walk=0
  self.attack=None
  self.motion_tracker=GuardMotionTracker();self._motion_stamp=None;self._motions={}
 def guard_motions(self,obj,stamp):
  # Resolved once per (t,q) sample: the stamp check is O(1), so encode()
  # inside encode_live() and the AR03 records share one tracker update
  # and cannot advance or diverge from each other (AR04 wraps AR03).
  if stamp==self._motion_stamp:return self._motions
  self._motion_stamp=stamp
  # Only the ordinary guard can be bound; the bow guard stays a placeholder.
  guards={k:v for k,v in obj.items() if v[1]=='npc_necro_guard'}
  ragdolls={k:v for k,v in obj.items() if v[1]=='prop_ragdoll'}
  self._motions=self.motion_tracker.update(guards,ragdolls)
  return self._motions
 def action(self,b,t):
  if b==b'EV_ATTACK' and not self.block and t-self.kick>=875000000:
   if self.attack is None or t-self.attack>=strike_ns:self.attack=t
  if b==b'EV_KICK':self.kick=t;self.attack=None
  if b==b'EV_BLOCK':self.block=True;self.attack=None
  if b==b'EV_FREE':self.block=False
 def encode(self,t,state,replay=False):
  q,ms,obj=state
  # Update the tracker even when no guard (or no camera) is in this
  # sample, so missing entities expire their AR02 associations.
  motions=self.guard_motions(obj,(t,q))
  if 0 not in obj:return
  p,r=obj[0][2:4];arm=select('Idle',ms//325%13)
  if self.prev and math.dist(self.prev[:2],p[:2])>.25:self.walk=t+90000000
  self.prev=p
  if t<self.walk:arm=select('Step',ms//110%9)
  if self.attack is not None and 0<=t-self.attack<strike_ns:
   arm=strike_start+(t-self.attack)*len(strike['frames'])//strike_ns
  if self.block:arm=select('Block',0)
  if 0<=t-self.kick<875000000:arm=select('Kick',(t-self.kick)*24e-9)
  if replay:
   if 245<=q<277:arm=select('Kick',(q-245)*.64)
   if 293<=q<345:arm=select('Block',0)
   if 431<=q<480:arm=select('Kick',(q-431)*.46)
  nearest=min(((k,v) for k,v in obj.items() if v[1] in GUARD_CLASSNAMES),key=lambda kv:math.dist(kv[1][2],p),default=None)
  guard_id,g=(nearest if nearest is not None else (None,None))
  motion=motions.get(guard_id) if g else None
  if motion is not None:
   pt=list(motion.position);guard=motion_pose(motion,ms)
  else:
   pt=g[2] if g else [0]*3;guard=guard_pose(pt,ms)
  flags=1 if g else 0
  # A detached cinematic camera should not carry the first-person mesh.
  if 1 in obj and math.dist(obj[1][2],p)>110:flags|=2
  for entity_id,bit in ((98,4),(99,8),(326,16)):
   entity=obj.get(entity_id)
   if not entity or entity[1]!='prop_dynamic':continue
   if entity_id==326:
    height=round(entity[2][2]+414)
    if not 0<=height<=184:continue
    flags|=height<<8
   flags|=bit
  return fmt.pack(b'AR02',t,q,*p,*r,*pt,arm,guard,flags)
 def encode_live(self,t,state):
  q,ms,obj=state
  if 0 not in obj:return None
  header=self.encode(t,state)
  if header is None:return None
  p=obj[0][2]
  guards=sorted(((math.dist(v[2],p),k,v) for k,v in obj.items() if v[1] in GUARD_CLASSNAMES),key=lambda x:(x[0],x[1]))[:8]
  out=bytearray(header[:4]);out[0:4]=b'AR03';out+=header[4:]
  out+=struct.pack('<I',len(guards))
  motions=self.guard_motions(obj,(t,q))
  for _,k,v in guards:
   motion=motions.get(k)
   if motion is not None:
    out+=struct.pack('<ii3fi',k,v[0],*motion.position,motion_pose(motion,ms))
   else:
    out+=struct.pack('<ii3fi',k,v[0],*v[2],guard_pose(v[2],ms))
  return bytes(out)
if __name__=='__main__':
 index=json.loads((base/'index.json').read_text());paths={r[0].split('.')[-1]:r[0] for group in index.values() for r in group}
 rows=[]
 for path,*_ in index['L00Stone']:rows.append([path,0,0,0,0,0,0])
 for name,p,r in json.loads((base/'props.json').read_text())['inst']:rows.append([paths[name],*rb.position(p),*rb.angles(r)])
 moving_rows=[]
 for entity_id,name,p,r in json.loads((base/'moving.json').read_text()):
  row=[paths[name],*rb.position(p),*rb.angles(r)]
  if entity_id in (98,99,326):moving_rows.append([entity_id,*row])
  else:rows.append(row)
 lights=[]
 for p,v in json.loads((base/'lights.json').read_text()):
  lights.append([*rb.position(p),*([1.,.43,.14] if v[0]>v[2]*1.3 else [.49,.67,.95]),min(108,max(12,v[3]*.12)),810,int(v[3]>80)])
 for p in [(-1770,-4570,304),(-1130,-4540,308),(-708,-4320,310),(1410,140,-310),(1460,412,-302),(1420,690,-383),(1720,590,-331),(1360,1000,-365),(1240,335,-368),(1576,335,-368),(1420,913,-332)]:
  warm=p[1] not in (412,1000,-4540)
  lights.append([*rb.position(p),*([1,.38,.09] if warm else [.38,.6,1.]),26 if p[1]<150 else 130,800,0])
 for p in [(1345,204,-215),(1474,522,-202),(1353,857,-252),(-1500,-4550,344),(-850,-4550,362)]:lights.append([*rb.position(p),.44,.63,1.,380,1660,0])
 # The last passage is outside the falloff of the BSP lights at the stairwell.
 for p in [(1750,2776,155),(2130,2776,155)]:
  lights.append([*rb.position(p),.52,.68,1.,38,900,0])
 # Subtle cool bounce fills for the dark L00 planks, approach view and undead ledge.
 for p,intensity,radius in [((691,-2410,308),15,430),((452,-2400,105),16,600),((1475,-1150,85),18,520)]:
  lights.append([*rb.position(p),.53,.68,.88,intensity,radius,0])
 (base/'scene.json').write_text(json.dumps(dict(rows=rows,lights=lights,poses=[paths[n] for n in names],moving=moving_rows)))
 stream=Stream();data={}
 for t,state in rb.replay(base/'frames.bin'):
  b=stream.encode(t,state,True)
  if b:data[state[0]]=b
 (base/'loop.bin').write_bytes(b''.join(data.values()))
 extra=[([-1233.116,-4583.54,269.55],[0,0,0]),([-706.398,-4582.94,264.10],[.007,29.91,0]),([-707.92,-4581.89,264.104],[0,81.21,0])]
 (base/'shots.bin').write_bytes(b''.join(fmt.pack(b'AR02',0,i+1,*p,*r,0,0,0,0,0,2) for i,(p,r) in enumerate(extra))+b''.join(data[i] for i in [208,294,388,451,489,530,562,604,630]))
 print(len(rows),len(lights),len(names),len(data),fmt.size)
