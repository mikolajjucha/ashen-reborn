from channel import Stream,rb
from campaign import Campaign,spawn_level
from levels import LEVELS
from saves import arch_probe_enabled,undead_probe_enabled
from contextlib import closing, nullcontext
from bisect import bisect_right
WIRE={level.mark:level.name for level in LEVELS}
stream=Stream()
import collections,socket,time,struct,sys,pathlib,re,math,os,select

class LiveDecoder:
 """Reuse only byte-identical RB records from the previous valid sample.

 The recorder treats entity vectors as read-only. Adding the camera to the
 fresh objects dictionary never changes a cached record.
 """
 def __init__(self):
  self.reset()
 def reset(self):
  self.previous={}
  self.mark=None
 def decode(self,b,mark):
  # record.py normalizes the map mark to RB01. Keep rb_wire's checks for
  # non-live packets, including any packet with an embedded camera.
  if len(b)<rb.HEAD.size:return rb.decode(b)
  sig,q,ms,n,*_,has=rb.HEAD.unpack_from(b)
  if sig!=b'RB01' or has or not 1<=n<=481 or len(b)!=rb.HEAD.size+n*rb.ITEM.size:
   return rb.decode(b)
  previous=self.previous if self.mark==mark else {}
  current={};objects={}
  for offset in range(rb.HEAD.size,len(b),rb.ITEM.size):
   block=b[offset:offset+rb.ITEM.size]
   pair=previous.get(block)
   if pair is None:
    key,serial,name,*v=rb.ITEM.unpack(block)
    if not 0<=key<4096 or not all(math.isfinite(x) and abs(x)<1e6 for x in v):
     raise ValueError('invalid entity')
    pair=key,(serial,name.partition(b'\0')[0].decode('ascii'),v[:3],v[3:6],v[6:9],v[9:12])
   key,entity=pair
   if key in objects:raise ValueError('invalid entity')
   objects[key]=entity
   current[block]=pair
  if 0 in objects or 1 not in objects or objects[1][1]!='player':
   raise ValueError('missing player or bad camera')
  self.previous=current
  self.mark=mark
  return q,ms,objects

d=pathlib.Path(sys.argv[1])
s=socket.socket(socket.AF_INET,socket.SOCK_DGRAM)
s.bind(('127.0.0.1',28017));s.settimeout(.2)
from move_record import start as start_move
start_move(d/'move.bin')  # RB_MOVE_LOG=0: off
controls=None
verify=os.getenv('RB_VERIFY')=='1'
chapter_probe=os.getenv('RB_CHAPTER_PROBE')=='1'
campaign_mode=os.getenv('RB_CAMPAIGN')=='1'
campaign=None
if campaign_mode:
 save_name=os.getenv('RB_SAVE')
 shelf_start=((verify and os.getenv('RB_TEST_FROM_SHELF')=='1' and save_name=='ashen_shelf')
              or (arch_probe_enabled() and save_name=='autosave'))
 undead_start=undead_probe_enabled() and save_name=='autosave'
 campaign=Campaign(new_save=save_name=='new',shelf_start=shelf_start,undead_start=undead_start)
if os.getenv('RB_PLAY')=='1':
 from controls import Controls
 from film import FilmProbe
 controls=Controls()
 session=pathlib.Path(os.environ['RB_SESSION'])
 stop_input=session/'stop-input'
 from stall import start as start_stall
 start_stall(session/f'stall-{d.name}.csv')  # RB_STALL=0: off
 film=None
 launch_pid=os.getenv('RB_LAUNCH_PID');film_host=os.getenv('RB_HOST')
 if launch_pid and film_host:
  # host.sh exports its own pid; the probe scans only that launch tree.
  film=FilmProbe(launch_pid,film_host)
  if film.reason:
   print('FILM unavailable:',film.reason,flush=True)
   film=None
 else:
  print('FILM unavailable: RB_LAUNCH_PID or RB_HOST not set',flush=True)
manual=None;manual_live=False
def manual_call(fn,*a):
 global manual
 if manual is None:return
 try:fn(*a)
 except Exception as e:
  print('MANUAL_L00 disabled:',type(e).__name__,flush=True);manual=None
if os.getenv('RB_MANUAL_L00')=='1' and controls and campaign_mode and not verify:
 try:
  from manual_l00 import ManualL00
  from controls import buttons as control_buttons
  manual=ManualL00(session)
 except Exception as e:
  print('MANUAL_L00 unavailable:',type(e).__name__,flush=True)
# Direct camera from the plugin (PS01); RB_PS01=0 returns to getpos only.
player_feed=None;view_count=[0,0]
# The server angles in PS01 change every 33 ms, those in getpos with every game
# frame. RB_CAMERA_SMOOTH=0 (also read by UE) keeps the angles of PS01.
client_angles=os.getenv('RB_CAMERA_SMOOTH')!='0';sample_at=0;angle_count=0
decoder=LiveDecoder() if controls and not verify and os.getenv('RB_RECORD_REUSE')!='0' else None
ANGLE_AGE_NS=(1,5_000_000,10_000_000,20_000_000)
angle_age=[0]*(len(ANGLE_AGE_NS)+1) if os.getenv('RB_ANGLE_AGE')!='0' else None
def report_angle_age():
 if angle_age is not None and angle_count:
  print('ANGLE_AGE getpos_read_ms 0 (0,5) [5,10) [10,20) [20,30):',*angle_age,flush=True)
if manual and os.getenv('RB_PS01')!='0':
 try:
  from player_state import PlayerFeed
  player_feed=PlayerFeed()
 except Exception as e:
  print('PS01 unavailable:',type(e).__name__,flush=True)
# Cutscenes (SC01): fades, captions, field of view. RB_SCENES=0 switches them off.
scenes=None
if manual and os.getenv('RB_SCENES')!='0':
 try:
  from scenes import Scenes,UE_ADDRESS as SCENE_UE
  scenes=Scenes()
 except Exception as e:
  print('SCENES unavailable:',type(e).__name__,flush=True)
def scene_call(fn,*a):
 global scenes
 try:return fn(*a)
 except Exception as e:
  print('SCENES disabled:',type(e).__name__,e,flush=True);scenes=None
  campaign.scene_view=campaign.scene_start=False
standing=os.getenv('RB_SAVE','r96guards')!='r96film'
source_timing=os.getenv('RB_SOURCE_TIMING')!='0'
load_stages=os.getenv('RB_LOAD_STAGES')!='0'
chapter_view=os.getenv('RB_L01_VIEW')!='0'
source_fast=os.getenv('RB_SOURCE_FAST')!='0'
status=None
film_on=False
film_reported=None
unarmed_reported=False
written=None
probe_since=None
last_probe_key=0
probe_q=0
def file_state():
 return 'film' if film_on else status
def persist_state():
 global written
 value=file_state()
 if not controls or value is None or value==written:return
 tmp=session/'source-state.tmp'
 tmp.write_text(value)
 tmp.replace(session/'source-state')
 written=value
 print('STATE',value,flush=True)
timing_marks={}
spawn_generation=campaign.generation if campaign else 0
timing_generation=spawn_generation+1
waiting_spawn=False
map_name=''
def publish_map(name):
 # UE can observe the file between the console event and the first RB.
 try:
  tmp=session/'source-map.tmp'
  tmp.write_text(name,encoding='ascii',errors='replace')
  tmp.replace(session/'source-map')
 except OSError as e:
  print('SOURCE MAP unavailable:',e,flush=True)
def log_stage(stage,detail=''):
 if not controls or not source_timing:return
 # Keep just the last generation for each stage, even in a long session.
 generation=timing_generation if load_stages and stage!='console_log_open' else 0
 if timing_marks.get(stage)==generation:return
 timing_marks[stage]=generation
 try:
  now=time.time_ns()
  now_utc=time.strftime('%Y-%m-%dT%H:%M:%S',time.gmtime(now//1_000_000_000))
  frac=now//1_000_000%1000
  mono_ms=time.monotonic_ns()//1_000_000
  line=f'{now_utc}.{frac:03d}Z mono_ms={mono_ms} stage={stage}'
  if generation:line+=f' generation={generation}'
  if detail:line+=' '+detail
  with (session/'source-timing.log').open('a',encoding='utf-8') as tf:
   tf.write(line+'\n')
 except OSError:
  pass
def change_status(value):
 global status,film_on
 # Any explicit source event also ends the film state without delay.
 if not controls or (value==status and not film_on):return
 status=value
 film_on=False
 persist_state()
if controls and load_stages:publish_map('')
change_status('loading')
if controls and os.getenv('RB_LOAD_PERF')=='1':
 from stall import start_perf
 start_perf(session,d.name,file_state)
log=pathlib.Path('ashen_r2/console.log')
pos=0
last=None
awaiting_view=bool(controls)
eyes=collections.deque(maxlen=13)
foot=0
def on_foot(state,view):
 # L01_A starts on horseback, where the plugin eye is 31-47 units off the real
 # view and drops out at times. On foot it is 9 off, once the getpos lag of up
 # to 12 samples is allowed for. RB_L01_VIEW=0: always getpos there.
 global foot
 if state and state.camera:eyes.append(state.camera[:3])
 near=bool(state and state.camera) and min(math.dist(eye,view[:3]) for eye in eyes)<20
 foot=foot+1 if near else 0
 return foot>8 and chapter_view
# Defeat: a dead player, or a map that ends the game with the player alive
# (falls, lost allies). The screen waits for the fall or the fade to end.
over_at=None
reload_input=re.compile(rb'^input\b[^:]*:\s+player_loadsaved[^ ]*\.Reload\(\)')
show_over=os.getenv('RB_GAMEOVER')!='0'
pat=re.compile(rb'^setpos ([-.0-9 ]+);setang ([-.0-9 ]+)')
with closing(controls) if controls else nullcontext(), (d/'frames.bin').open('wb') as f, (d/'sync.csv').open('w') as stamps, (d/'map.csv').open('w') as maps:
 print('READY',flush=True)
 start=time.monotonic();last_scan=0;q=0
 while (controls or time.monotonic()-start<145) and not (d/'stop').exists():
  if controls:
   if stop_input.exists():
    controls.quit();break
   scan_dt=.02 if (awaiting_view or status=='loading') and source_fast else .1
   ready,_,_=select.select([s,controls.sock],[],[],min(.05,scan_dt))
   controls.pump(stream)
   if s not in ready and time.monotonic()-last_scan<scan_dt:continue
  b=None
  if not controls or s in ready:
   try:b,_=s.recvfrom(65536)
   except TimeoutError:continue
   if b[:4]==b'FG01':  # fog of the sample that follows (RB_FOG_STATE=0: none)
    if campaign:campaign.fog_sample(b)
    continue
   if len(b)<32 or len(b)!=32+struct.unpack_from('<I',b,12)[0]*80:continue
   raw_magic=b[:4]
   wire_map=WIRE.get(raw_magic)
   if wire_map is None:continue
   if film_on:
    # Samples flowing again mean the movie is over; revert at once.
    film_on=False
    persist_state()
   if raw_magic!=b'RB01':
    b=bytearray(b);b[:4]=b'RB01';b=bytes(b)
   try:q,ms,objects=decoder.decode(b,raw_magic) if decoder else rb.decode(b)
   except ValueError:continue
   if 0 in objects:continue  # Only the local log supplies the camera.
   # The launcher checks the very first frame before adopting a warm game.
   if controls and source_timing and 'first_rb01' not in timing_marks:
    log_stage('first_rb01',f'q={q} ms={ms}')
   if controls:controls.sample()
  t=time.monotonic_ns()
  last_scan=time.monotonic()
  if over_at and last_scan>=over_at:
   over_at=None
   if status in ('playing','paused'):change_status('gameover')
  if log.exists():
   log_stage('console_log_open')
   if manual:campaign.log_live=manual_live
   with log.open('rb') as g:
    g.seek(pos)
    while line:=g.readline():
     if not line.endswith(b'\n'):break
     pos=g.tell()
     if controls and line.startswith((b'Loading game from SAVE',b'Spawn Server ')):
      if decoder:decoder.reset()
      over_at=None
      (session/'source-load').touch()  # the launcher waits for this answer
     if controls and show_over and status in ('playing','paused'):
      if line.startswith(b'RB_GAMEOVER'):over_at=None;change_status('gameover')
      elif over_at is None and reload_input.match(line):over_at=time.monotonic()+1.6
     if controls and line.startswith(b'Loading game from SAVE'):
      if load_stages:
       if not waiting_spawn:publish_map('')
       timing_generation=spawn_generation+1
       waiting_spawn=True
      log_stage('loading_save')
      last=None;awaiting_view=True
      stream=Stream()
      change_status('loading')
     if campaign_mode and line.startswith(b'Loading game from SAVE'):
      campaign.event(line,t);last=None;awaiting_view=True;stream=campaign.stream
     if controls and line.startswith(b"Can't load 'quick'"):
      # Launcher answers F9 with the newest save; Source alone would do nothing.
      (session/'quick-missing').touch()
     if controls and line.startswith(b'Spawn Server '):
      level=spawn_level(line)
      map_name=(level or b'').decode('ascii','replace').upper()
      if campaign_mode:
       campaign.event(line,t);stream=campaign.stream
       spawn_generation=campaign.generation
      else:spawn_generation+=1
      timing_generation=spawn_generation
      waiting_spawn=False
      if load_stages:publish_map(map_name)
      log_stage('spawn_server',f'map={map_name}' if load_stages else line.strip().decode('ascii','replace'))
      if campaign_mode:
       if not load_stages and not campaign.ready:publish_map(map_name)
       change_status('loading' if campaign.ready else 'unsupported')
      else:
       change_status('loading' if level==b'l00' else ('chapter-probe' if chapter_probe and level==b'l01_a' else 'unsupported'))
       if chapter_probe and level==b'l01_a':probe_since=time.monotonic()
      last=None;awaiting_view=True
     elif campaign_mode and line.startswith(b'Spawn Server '):
      campaign.event(line,t);stream=campaign.stream;last=None;awaiting_view=True
     if campaign_mode and campaign.unarmed_start and not unarmed_reported:
      print('CAMPAIGN brak potwierdzenia broni; ręce ukryte',flush=True)
      unarmed_reported=True
     if campaign_mode:
      campaign_change=campaign.console_input(line)
      if campaign_change:
       print('CAMPAIGN',campaign_change,flush=True)
      if manual:manual_call(manual.console,line,campaign_change,campaign,manual_live)
     if scenes:scene_call(scenes.console,line)
     if status=='unsupported':continue
     if b' paused the game' in line:change_status('paused')
     if b' unpaused the game' in line and not (campaign_mode and campaign.manual_hold_active()):change_status('playing')
     if line.startswith(b"EV_"):
      event=line.split()[0]
      if campaign_mode:campaign.action(event,t)
      else:stream.action(event,t)
      print(q,event.decode(),file=stamps)
     if line.startswith(b'RB_'):print(q,line.split()[0].decode(),file=stamps)
     m=pat.match(line)
     if not m:continue
     try:v=list(map(float,m[1].split()+m[2].split()))
     except ValueError:continue
     if len(v)==6 and all(map(math.isfinite,v)) and any(v[:3]):
      last=(t,v)
      if not controls or q%30==0:print(q,','.join(map(str,v)),file=stamps)
   if manual:manual_live=True
  if b is None:
   if controls and film is not None:
    # Rare /proc check (max 1 Hz) only while samples are absent.
    on=film.sample(time.monotonic())
    if on!=film_on:
     film_on=on
     # UE shows its copy of the picture; the name must be there first.
     name=getattr(film,'name',None)
     if on and name:(session/'film').write_text(name)
     persist_state()
    if not on:
     note=film.reason or (f'/proc fd denied for {film.denied} entries' if film.denied else None)
     if note and note!=film_reported:
      film_reported=note
      print('FILM',note,flush=True)
   if chapter_probe and status=='chapter-probe' and probe_since and time.monotonic()-probe_since>1.5:
    change_status('playing')
    print('MAP READY; CAMERA PENDING',flush=True)
   if chapter_probe and controls and time.monotonic()-last_probe_key>.45:
    controls.sample();last_probe_key=time.monotonic()
   camera_ready=last and t-last[0]<450_000_000
   if chapter_probe and camera_ready:
    probe_q+=1
    v=last[1]
    payload=struct.pack('<4sI9fI',b'CP01',probe_q,*v[:3],*v,int(True))
    s.sendto(payload,('127.0.0.1',28021))
    print(f"{probe_q},L01_A,{','.join(map(str,v))}",file=stamps)
    stamps.flush()
   continue
  if status=='unsupported':continue
  # A spawn can share this scan with the first new sample or a late old view.
  time_sample=controls and source_timing and (not load_stages or
              (not waiting_spawn and (not map_name or wire_map==map_name)))
  if time_sample and load_stages and timing_marks.get('first_rb01')!=timing_generation:
   log_stage('first_rb01',f'q={q} ms={ms}')
  camera_ready=last and t-last[0]<180_000_000
  if camera_ready:
   v=last[1]
   if awaiting_view:
    # Source briefly repeats the previous getpos (then a loading view) on F9.
    # In the playable checkpoints the player stands upright. Wait for the head of the hull.
    if 1 not in objects:continue
    _,_,origin,_,lo,hi=objects[1]
    if not chapter_probe and not campaign_mode and standing and not all(lo[i]<=v[i]-origin[i]<=hi[i] for i in range(3)):continue
    if not chapter_probe and not campaign_mode and standing and v[2]-origin[2]<hi[2]-.1*(hi[2]-lo[2]):continue
    if not (campaign_mode and campaign.manual_hold_active()):
     awaiting_view=False
     change_status('playing')
     print('CAMERA READY',flush=True)
   if time_sample and not awaiting_view and timing_marks.get('camera_ready')!=(timing_generation if load_stages else 0):
    log_stage('camera_ready',f'q={q}')
   if chapter_probe:
    print(f"{q},L01_A,{','.join(map(str,v))}",file=stamps)
    stamps.flush()
   objects[0]=(1,'camera',v[:3],v[3:],[0.]*3,[0.]*3)
   a=bytearray(b)
   struct.pack_into('<I3fI',a,12,(len(b)-32)//80+1,*v[3:],1)
   b=a+struct.pack('<ii24s12f',0,1,b'camera',*v,*([0.]*6))
  elif chapter_probe and status=='chapter-probe':
   change_status('playing')
   print('MAP READY; CAMERA PENDING',flush=True)
  if q%12==0:f.flush();stamps.flush()
  if not controls or verify:
   if not f.tell():print(struct.unpack_from('<4sIII3fI',b),b[32:64],flush=True)
   f.write(struct.pack('<QI',t,len(b))+b)
   print(f'{q},{wire_map}',file=maps)
   if verify and campaign_mode:
    f.flush();maps.flush()
  if chapter_probe:
   maps.flush()
   player=objects.get(1)
   if player:
    camera=(last[1] if camera_ready else [0.]*6)
    payload=struct.pack('<4sI9fI',b'CP01',q,*player[2],*camera,int(bool(camera_ready)))
    s.sendto(payload,('127.0.0.1',28021))
   continue
  if campaign_mode:
   if last is None:continue
   view,view_ns,command,health=last[1],last[0],0,b''
   state=None
   if player_feed and 1 in objects:
    # Same sample straight from the plugin, without the console log. It must sit
    # near the getpos eye, so cutscene and detached cameras keep the old path.
    state=player_feed.take(q,ms,objects[1][0])
    direct=bool(state and state.camera and camera_ready and not awaiting_view
                and math.dist(state.camera[:3],last[1][:3])<96)
    if raw_magic!=b'RB01':direct=on_foot(state,last[1]) and direct
    if direct:
     view,view_ns,command=list(state.camera),t,state.command
     # F8 of the last sample printed this line, so it is as old as that sample:
     # not in slow motion, where samples are 150 ms apart.
     if client_angles and t-last[0]<30_000_000 and t-sample_at<40_000_000:
      view[3:]=last[1][3:];angle_count+=1
      # Age since this process read getpos, not the age of the Source frame.
      # LK01 must keep the original timestamp for camera smoothing in UE.
      if angle_age is not None:
       angle_age[bisect_right(ANGLE_AGE_NS,t-last[0])]+=1
    sample_at=t
    view_count[direct]+=1
    if state:
     health=state.hp_suffix()
     if show_over and over_at is None and state.hp_flags&8 and status=='playing':over_at=time.monotonic()+2.5
    if sum(view_count)%2000==0:
     print(f'VIEW direct={view_count[1]} getpos={view_count[0]} client_angles={angle_count}',flush=True)
     report_angle_age()
   if scenes:
    scene_call(scenes.sample,q,ms,state and state.flags&2,status=='paused')
    if scenes:campaign.scene_view=scenes.detached;campaign.scene_start=scenes.at_camera(view)
   packet=campaign.encode_live(t,q,ms,objects,raw_magic,view,view_ns,now_ns=t)
   if packet:
    if scenes:
     scene=scene_call(scenes.packet,campaign.map_id,campaign.generation)
     if scene:s.sendto(scene,SCENE_UE)
    if verify:print('POSE',q,struct.unpack_from('<i',packet,12+52)[0],file=stamps)
    # Time of the sample behind this camera; UE measures mouse latency with it.
    if controls and manual:packet+=health+campaign.fog_suffix(q)+struct.pack('<4sQI',b'LK01',view_ns,command)
    s.sendto(packet,('127.0.0.1',28019))
    log_stage('first_ar04',f'q={q} ms={ms}')
   if manual:manual_call(manual.sample,t,q,ms,objects,raw_magic,last,campaign,controls.held,control_buttons)
   continue
  if wire_map!='L00':
   if controls:change_status('unsupported')
   continue
  payload=stream.encode_live(t,(q,ms,objects)) if controls else stream.encode(t,(q,ms,objects))
  if payload:
   if verify:print('POSE',q,struct.unpack_from('<i',payload,52)[0],file=stamps)
   s.sendto(payload,('127.0.0.1',28019))
if sum(view_count)%2000:report_angle_age()
