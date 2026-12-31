from channel import Stream,rb
from campaign import Campaign,spawn_level
from saves import arch_probe_enabled,undead_probe_enabled
from contextlib import closing, nullcontext
stream=Stream()
import collections,socket,time,struct,sys,pathlib,re,math,os,select
d=pathlib.Path(sys.argv[1])
s=socket.socket(socket.AF_INET,socket.SOCK_DGRAM)
s.bind(('127.0.0.1',28017));s.settimeout(.2)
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
timing_marks=set()
def log_stage(stage,detail=''):
 if not controls or os.getenv('RB_SOURCE_TIMING')=='0' or stage in timing_marks:return
 timing_marks.add(stage)
 try:
  now_utc=time.strftime('%Y-%m-%dT%H:%M:%S',time.gmtime())
  frac=int((time.time()%1.0)*1000)
  mono_ms=time.monotonic_ns()//1_000_000
  line=f'{now_utc}.{frac:03d}Z mono_ms={mono_ms} stage={stage}'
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
change_status('loading')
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
 return foot>8 and os.getenv('RB_L01_VIEW')!='0'
pat=re.compile(rb'^setpos ([-.0-9 ]+);setang ([-.0-9 ]+)')
with closing(controls) if controls else nullcontext(), (d/'frames.bin').open('wb') as f, (d/'sync.csv').open('w') as stamps, (d/'map.csv').open('w') as maps:
 print('READY',flush=True)
 start=time.monotonic();last_scan=0;q=0
 while (controls or time.monotonic()-start<145) and not (d/'stop').exists():
  if controls:
   if stop_input.exists():
    controls.quit();break
   scan_dt=.02 if (awaiting_view or status=='loading') and os.getenv('RB_SOURCE_FAST')!='0' else .1
   ready,_,_=select.select([s,controls.sock],[],[],min(.05,scan_dt))
   controls.pump(stream)
   if s not in ready and time.monotonic()-last_scan<scan_dt:continue
  b=None
  if not controls or s in ready:
   try:b,_=s.recvfrom(65536)
   except TimeoutError:continue
   if len(b)<32 or len(b)!=32+struct.unpack_from('<I',b,12)[0]*80:continue
   raw_magic=b[:4]
   wire_map={b'RB01':'L00',b'RB1A':'L01_A'}.get(raw_magic)
   if wire_map is None:continue
   if film_on:
    # Samples flowing again mean the movie is over; revert at once.
    film_on=False
    persist_state()
   if raw_magic==b'RB1A':
    b=bytearray(b);b[:4]=b'RB01';b=bytes(b)
   try:q,ms,objects=rb.decode(b)
   except ValueError:continue
   if 0 in objects:continue  # Only the local log supplies the camera.
   log_stage('first_rb01',f'q={q} ms={ms}')
   if controls:controls.sample()
  t=time.monotonic_ns()
  last_scan=time.monotonic()
  if log.exists():
   log_stage('console_log_open')
   if manual:campaign.log_live=manual_live
   with log.open('rb') as g:
    g.seek(pos)
    while line:=g.readline():
     if not line.endswith(b'\n'):break
     pos=g.tell()
     if controls and line.startswith(b'Loading game from SAVE'):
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
      log_stage('spawn_server',line.strip().decode('ascii','replace'))
      if campaign_mode:
       campaign.event(line,t);stream=campaign.stream
       change_status('loading' if campaign.ready else 'unsupported')
      else:
       level=spawn_level(line)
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
     if status=='unsupported' and not campaign_mode:continue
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
  if status=='unsupported' and not campaign_mode:continue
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
     log_stage('camera_ready',f'q={q}')
     print('CAMERA READY',flush=True)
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
    if direct:view,view_ns,command=list(state.camera),t,state.command
    view_count[direct]+=1
    if state:health=state.hp_suffix()
    if sum(view_count)%2000==0:print(f'VIEW direct={view_count[1]} getpos={view_count[0]}',flush=True)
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
    if controls and manual:packet+=health+struct.pack('<4sQI',b'LK01',view_ns,command)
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
