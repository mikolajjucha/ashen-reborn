import json,struct,sys,math
from pathlib import Path
root=Path(__file__).resolve().parents[1]
private=root/'Private'
if not (private/'scene.json').exists():sys.exit('Brak lokalnych zasobów. Patrz README.md.')
sys.path.insert(0,str(root/'Unreal/Content/Python'))
import rb_wire
def load(name):return json.loads((private/(name+'.json')).read_text())
scene=load('scene')
strike=load('strikes')
pose_count=98+len(strike['frames'])
assert 0<strike['duration_ms']<3000 and 1<len(strike['frames'])<=48
assert [path.split('.')[-1] for path in scene['poses'][98:]]==strike['frames']
assert [len(scene[k]) for k in ['rows','lights','poses','moving']]==[534,129,pose_count,3]
new_lights=[[*rb_wire.position(p),.53,.68,.88,intensity,radius,0] for p,intensity,radius in [((691,-2410,308),15,430),((452,-2400,105),16,600),((1475,-1150,85),18,520)]]
assert all(sum(all(abs(actual-expected)<=.01 for actual,expected in zip(light,expected_light)) for light in scene['lights'])==1 for expected_light in new_lights)
meshes={m[0] for group in load('index').values() for m in group}
assert len(meshes)==150+pose_count and set(scene['poses'])|{r[0] for r in scene['rows']}|{r[1] for r in scene['moving']}==meshes
assert {m[0].rsplit('.',1)[-1] for m in load('index')['Fittings']}=={'Scene000','Scene001','Scene002','Scene003'}
assert all(len(r)==7 and all(math.isfinite(v) for v in r[1:]) for r in scene['rows'])
assert {m[0] for m in scene['moving']}=={98,99,326}
assert all(len(m)==8 and m[1] in meshes and all(math.isfinite(v) for v in m[2:]) for m in scene['moving'])
for item in meshes:
 p=root/'Unreal/Content'/item.split('.')[0].removeprefix('/Game/')
 assert p.with_suffix('.uasset').is_file(),p
for name,count in [('loop',601),('shots',12)]:
 data=(private/(name+'.bin')).read_bytes()
 assert len(data)==64*count
 prev=0
 for sig,t,q,*a in struct.iter_unpack('<4sQI9f3i',data):
  assert sig==b'AR02' and all(map(math.isfinite,a)) and 0<=a[-3]<pose_count and 0<=a[-2]<98 and 0<=a[-1]<(1<<16)
  if name=='shots' and q<=3:assert a[-1]==2
  if name=='loop':assert t>prev
  prev=t
frames={state[0]:state for _,state in rb_wire.replay(private/'frames.bin')}
loop=(private/'loop.bin').read_bytes()
seen_heights=set();gone={98:None,99:None}
for sig,t,q,*a in struct.iter_unpack('<4sQI9f3i',loop):
 state=frames[q];objects=state[2]
 expected=1 if any(entity[1]=='npc_necro_guard' for entity in objects.values()) else 0
 for entity_id,bit in ((98,4),(99,8),(326,16)):
  ent=objects.get(entity_id)
  visible=bool(ent and ent[1]=='prop_dynamic')
  if visible:expected|=bit
  if entity_id in gone and not visible and gone[entity_id] is None:gone[entity_id]=q
  if entity_id==326 and visible:
   height=round(ent[2][2]+414)
   assert 0<=height<=184
   expected|=height<<8;seen_heights.add(height)
 assert a[-1]==expected,(q,a[-1],expected)
assert len(seen_heights)==22 and {0,184}<=seen_heights
assert gone[98] is not None and gone[99] is not None and gone[98]<gone[99]
print(f'OK • {len(meshes)} modeli UE5 • 534 stałe i 3 sterowane instancje • {pose_count} póz • 601 próbek • 12 ujęć')
