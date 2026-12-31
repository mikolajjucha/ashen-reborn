import json,time,traceback,rb_wire as rb
E=u.get_editor_subsystem(u.EditorActorSubsystem)
L=u.get_editor_subsystem(u.LevelEditorSubsystem)
W=u.get_editor_subsystem(u.UnrealEditorSubsystem).get_editor_world()
V=u.Vector;R=u.Rotator;S=u.SystemLibrary
def cmd(s):S.execute_console_command(W,s)
def pos(p):return V(*rb.position(p))
def rot(v):
 r,p,y=rb.angles(v);return R(roll=r,pitch=p,yaw=y)
def move(a,p,r):a.set_actor_location_and_rotation(p,r,False,True)
def make(cls,loc,ang=None):
 a=E.spawn_actor_from_class(cls,loc,ang or R(),True)
 if not a:raise RuntimeError('spawn '+str(cls))
 return a
def model(path):
 a=E.spawn_actor_from_object(u.load_asset(path),V(),R(),True)
 a.set_actor_enable_collision(False)
 return a
def light(p,c,power,radius,shadow=False):
 a=make(u.PointLight,pos(p))
 l=a.light_component;l.set_mobility(u.ComponentMobility.MOVABLE)
 l.set_intensity(power)
 l.set_light_color(u.LinearColor(*c,1.))
 l.set_editor_property('attenuation_radius',radius)
 l.set_editor_property('source_radius',32.)
 l.set_cast_shadows(shadow)
 return a
meshes=json.loads((base/'index.json').read_text())
see=[]
for row in meshes['L00Stone']:
 a=model(row[0]);see.append(a)
 if len(see)==1:say('actor',a.get_actor_location(),a.get_actor_scale3d())
say('Loaded',len(see))
lights=[]
for p,v in json.loads((base/'lights.json').read_text()):
 c=[max(.05,min(1,x/255)) for x in v[:3]]
 power=min(130,max(12,v[3]*.135))
 if v[0]>v[2]*1.3:c=[1.,.46,.17]
 else:c=[.49,.67,.95]
 lights.append(light(p,c,power,810,v[3]>80))
say('Lights',len(lights))
cam=make(u.CameraActor,V())
cam.camera_component.set_field_of_view(92.)
cmd('r.DynamicGlobalIlluminationMethod');cmd('r.ReflectionMethod');cmd('r.Lumen.DiffuseIndirect.Allow');cmd('r.Lumen.Reflections.Allow');cmd('r.GenerateMeshDistanceFields')
cmd('r.EyeAdaptationQuality 0')
cmd('r.Tonemapper.Sharpen 0.6')
cmd('r.ScreenPercentage 100')
cmd('viewmode lit')
E.select_nothing()
def camera(p,r):
 move(cam,pos(p),rot(r))
 L.set_level_viewport_camera_info(pos(p),rot(r),L.get_active_viewport_config_key())
def key(row):return row[0].rsplit('.',1)[1]
library={key(row):u.load_asset(row[0]) for group in ('Actors','Details') for row in meshes[group]}
props=json.loads((base/'props.json').read_text())
for name,p,r in props['inst']:
 a=E.spawn_actor_from_object(library[name],pos(p),rot(r),True)
 a.set_actor_enable_collision(False)
 see.append(a)
say('Static props',len(props['inst']))
for v in [(-1770,-4570,304),(-1130,-4540,308),(-708,-4320,310),(1410,140,-310),(1460,412,-302),(1420,690,-383),(1720,590,-331),(1360,1000,-365)]:
 light(v,(.99,.53,.24) if v[1] in (-4570,-4320,140,690,590) else (.38,.6,1.),34 if v[1]<0 else 88,820,False)
for v in [(1345,204,-215),(1474,522,-202),(1353,857,-252),(-1500,-4550,344),(-850,-4550,362)]:light(v,(.44,.63,1.),535,1660,False)
fog=make(u.ExponentialHeightFog,V(0,0,-300))
fc=fog.get_component_by_class(u.ExponentialHeightFogComponent)
fc.set_editor_property('fog_density',.15)
fc.set_editor_property('fog_height_falloff',.045)
fc.set_editor_property('fog_inscattering_luminance',u.LinearColor(.23,.36,.52,1.))
poses=json.loads((base/'poses.json').read_text())
def body(name):
 a=E.spawn_actor_from_object(library[name],V(),R(),True)
 a.static_mesh_component.set_mobility(u.ComponentMobility.MOVABLE)
 a.set_actor_enable_collision(False)
 return a
hands=body('ArmsIdle000');enemy=body('BodyGuard000')
hands.static_mesh_component.set_cast_shadow(False)
def apply_pose(actor,kind,i):
 key=poses[kind][min(len(poses[kind])-1,max(int(i),0))][0]
 if actor.static_mesh_component.static_mesh!=library[key]:actor.static_mesh_component.set_static_mesh(library[key])
 return key
def frame(state,tag=''):
 q,stamp,actors=state
 if 0 not in actors:return
 p,r=actors[0][2:4];camera(p,r)
 a=rot(r);move(hands,pos(p)-u.MathLibrary.get_forward_vector(a)*22.-u.MathLibrary.get_up_vector(a)*4.,a)
 arms='Idle';idx=(stamp//325)%13
 if 245<=q<277:arms='Kick';idx=(q-245)*.64
 if 293<=q<345:arms='Block';idx=0
 if 431<=q<480:arms='Kick';idx=(q-431)*.46
 if tag=='kick':arms='Kick';idx=8
 handkey=apply_pose(hands,arms,idx)
 g=actors.get(1066)
 if g:
  point=g[2];kind='Guard';i=(stamp//400)%29
  if point[2]<-502:kind='Ground';i=0
  elif point[1]>429:kind='Fall';i=(point[1]-429)/25
  elif point[1]<404:kind='Hit';i=(404-point[1])/3
  guardkey=apply_pose(enemy,kind,i)
  move(enemy,pos(point),R(yaw=-90,pitch=0,roll=0))
  return handkey,guardkey
 return handkey,'-'
records=list(rb.replay(base/'frames.bin'))
keys={'start':208,'arena':294,'close':388,'kick':451,'drop':489,'edge':530,'left':562,'right':604,'down':630}
extra={'hall':([-1873.986,-4584.58,262.02],[0,0,0]),'crypt':([-1233.116,-4583.54,269.55],[0,0,0]),'turn':([-706.398,-4582.94,264.10],[.007,29.91,0]),'orb':([-707.92,-4581.89,264.104],[0,81.21,0])}
def show(key):
 if key in extra:
  hands.set_is_temporarily_hidden_in_editor(True)
  enemy.set_is_temporarily_hidden_in_editor(True)
  camera(*extra[key]);return
 hands.set_is_temporarily_hidden_in_editor(False)
 enemy.set_is_temporarily_hidden_in_editor(False)
 say('pose',key,frame(records[keys[key]-1][1],key))
E.select_nothing()
def stop():
 u.unregister_slate_post_tick_callback(handle)
 u.EditorPythonScripting.set_keep_python_script_alive(False)
def cb(dt):
 global until,task,capturing
 try:
  if time.monotonic()<until or task and not task.is_task_done():return
  if not shots:say('FINISH');stop();return
  key=shots[0]
  if not capturing:
   show(key);capturing=True;until=time.monotonic()+1.3;return
  shots.pop(0);capturing=False
  task=u.AutomationLibrary.take_high_res_screenshot(1920,1080,str(out/(key+'.png')),camera=cam,delay=.4)
  say('Shot',key);until=time.monotonic()+1
 except Exception:say(traceback.format_exc());stop()
shots=['crypt','start','close','kick','drop','edge'] if mode=='view' else list(extra)+list(keys)
task=None;until=time.monotonic()+3;capturing=False
show(shots[0])
u.EditorPythonScripting.set_keep_python_script_alive(True)
handle=u.register_slate_post_tick_callback(cb)
