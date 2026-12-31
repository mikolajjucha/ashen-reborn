"""Drive the UE viewport in private Gamescope and verify the resulting RB01 samples."""
import ctypes as C
import json,math,os,subprocess,time
from pathlib import Path
import rb_wire
from arena_events import check_actions,check_guard,match_poses

run=os.environ['RB_PROBE_ID']
root=Path('Runs')/run
host=Path(os.environ['RB_HOST'])/'runs'/run
display=os.environ['DISPLAY']
if not display.startswith(':') or display.split('.')[0]==os.environ['RB_DESKTOP'].split('.')[0]:
 raise RuntimeError('Test requires a dedicated Gamescope display')
x=C.CDLL('libX11.so.6');xt=C.CDLL('libXtst.so.6')
x.XOpenDisplay.restype=C.c_void_p
d=C.c_void_p(x.XOpenDisplay(None))
if not d:raise RuntimeError('Missing test display')

def press(name,duration=.16):
 code=x.XKeysymToKeycode(d,x.XStringToKeysym(name.encode()))
 assert code
 xt.XTestFakeKeyEvent(d,code,1,0);x.XFlush(d)
 time.sleep(duration)
 xt.XTestFakeKeyEvent(d,code,0,0);x.XFlush(d)

def click(button,duration):
 xt.XTestFakeButtonEvent(d,button,1,0);x.XFlush(d)
 time.sleep(duration)
 xt.XTestFakeButtonEvent(d,button,0,0);x.XFlush(d)

def report():
 p=root/'report'
 return p.read_text() if p.exists() else ''

marks={}
def mark(label):
 t=time.monotonic_ns()
 marks[label]=t
 print('CHECK',label,t)
 return t

slot=os.environ.get('RB_SAVE','r96guards')
arena=slot=='r96guards'
game=subprocess.Popen(['bash','Bridge/play.sh',slot])
try:
 deadline=time.monotonic()+120
 while 'LIVE INPUT' not in report():
  if game.poll() is not None or time.monotonic()>deadline:raise RuntimeError('No live UE stream')
  time.sleep(.25)
 time.sleep(1.3)
 move=mark('checkpoint')
 if arena:
  mark('strike')
  click(1,.13);time.sleep(.95)
  mark('block')
  click(3,.45);time.sleep(.4)
  mark('interrupt')
  click(1,.13);time.sleep(.11)
  mark('cancel')
  click(3,.22)
  mark('release');time.sleep(.6)
  move=mark('walk')
  press('w',.8);time.sleep(.6)
 pause=mark('pause');press('p');time.sleep(1.3)
 assert (root/'source-state').read_text()=='paused','No pause confirmation'
 resume=mark('resume');press('p');time.sleep(1)
 assert (root/'source-state').read_text()=='playing','No resume confirmation'
 if arena:
  mark('kick');press('f');time.sleep(.95)
  prior=report()
 reload=mark('reload');press('F9')
 deadline=time.monotonic()+30
 while (host/'record.log').read_text().count('CAMERA READY')<2:
  if time.monotonic()>deadline or game.poll() is not None:raise RuntimeError('No camera after F9')
  time.sleep(.2)
 time.sleep(.8)
 finish=mark('exit')
finally:
 if game.poll() is None:
  press('F10')
  try:game.wait(20)
  except subprocess.TimeoutExpired:
   (root/'source-ended').touch()
   game.wait(25)
assert game.returncode==0 and (host/'exit').read_text().strip()=='0'
assert 'STATE loading' in (host/'record.log').read_text().split('CAMERA READY')[1]
for state in ('loading','playing','paused'):
 assert (root/(state+'.png')).stat().st_size>1000,state
samples=[(t,q,obj) for t,(q,_,obj) in rb_wire.replay(host/'frames.bin') if 0 in obj]
if arena:
 poses=json.loads(Path('Private/scene.json').read_text())['poses']
 events=match_poses(samples,(host/'sync.csv').read_text(),poses)
 check_actions(events,marks,json.loads(Path('Private/strikes.json').read_text()))
def stage(a,b):
 return [obj for t,_,obj in samples if a<=t<b]
before=stage(0,move);walk=stage(move,pause);paused=stage(pause+400_000_000,resume)
after=stage(resume,reload)
# F9 is asynchronous. The original player can still be active while a load
# is queued. A new Source entity serial identifies the restored player.
loaded=[o for o in stage(reload,finish) if o[1][0]!=before[-1][1][0]]
for label,rows in [('before',before),('walk',walk),('paused',paused),('resume',after),('reload',loaded)]:
 print('CHECK',label,len(rows),rows[-1][0][2] if rows else '-')
assert before and after and loaded
assert not paused and len(after)>10,'Pause or resume failed'
if not arena:
 origin=before[-1][1][2]
 assert math.dist(loaded[-1][1][2],origin)<4,(slot,origin,loaded[-1][1][2])
 assert (math.dist(loaded[-1][0][2],loaded[-1][1][2])>110)==(slot=='r96film')
 print('CHECK',slot,'F9',loaded[-1][1][2])
 print('CHECK OK')
 raise SystemExit
assert walk
check_guard(before[-1],loaded[-1],prior,report())
assert walk[-1][0][2][1]>before[-1][0][2][1]+50,'W did not move the camera'
assert all(math.dist(o[0][2],before[-1][0][2])<3 for o in loaded),'Stale camera after F9'
fittings=json.loads(Path('Private/moving.json').read_text())
types={'Scene000':'prop_dynamic','Scene001':'prop_dynamic','Scene002':'prop_physics','Scene003':'prop_trap'}
for obj in (before[-1],loaded[-1]):
 for i,model,origin,_ in fittings:
  assert i in obj and obj[i][1]==types[model],(i,model,'wrong entity')
  assert math.dist(origin,obj[i][2])<1,(i,model,'wrong position')
 assert any(o[1]=='npc_necro_guard' for o in obj.values())
assert min(obj[326][2][2] for obj in walk+after)<-400,'Gate did not close'
print('CHECK OK')
