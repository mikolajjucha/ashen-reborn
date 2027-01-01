"""Forward game controls only to the private Xwayland display created by Gamescope."""
import ctypes as C
import os, socket, struct, subprocess, sys, time
from pathlib import Path
from use_assist import Assist, target as use_target
from ui_panel import PLACE, PLACE_AT

packet = struct.Struct('<4sIii')
buttons = ('w','a','s','d','space','Shift_L','Control_L','e','f',1,3,'p','F9','q','x','r','Up','Down','Left','Right',
           'Tab','1','2','3','4','5','6','7','8','9','F6')
# IN02 precedes IN01 in the same UE frame: taps, wheel ticks (up > 0), pointer in
# 1/65535 of the game picture, and whether a game panel (sheet, book) is open.
ui_packet = struct.Struct('<4sIIhHHH')
taps = ('bracketleft','bracketright','o','Escape','Tab')
if len(buttons) > 32:
 raise RuntimeError('IN01 state exceeds uint32 capacity')

def skill_at(x,y):
 """Whether a pixel of the 1280x720 sheet lies on the skill wheel (fields 60..90)."""
 return 824<=x<=1045 and 303<=y<=510

class Controls:
 def __init__(self):
  display=os.environ['DISPLAY']
  if not display.startswith(':') or display.split('.')[0]==os.environ['RB_DESKTOP'].split('.')[0]:
   raise RuntimeError('Expected an isolated Gamescope display')
  self.sock=socket.socket(socket.AF_INET,socket.SOCK_DGRAM)
  self.sock.bind(('127.0.0.1',28020));self.sock.setblocking(False)
  self.x=C.CDLL('libX11.so.6');self.xt=C.CDLL('libXtst.so.6')
  self.x.XOpenDisplay.restype=C.c_void_p
  self.d=C.c_void_p(self.x.XOpenDisplay(None))
  if not self.d:raise RuntimeError('Cannot open Gamescope display')
  self.keys={k:self.x.XKeysymToKeycode(self.d,self.x.XStringToKeysym(k.encode())) for k in (*buttons,*taps,'F8','F11') if isinstance(k,str)}
  if not all(self.keys.values()):raise RuntimeError('Missing game key')
  self.held=0;self.last=0;self.sent=0
  self.panel=False;self.tapped=0;self.point=None
  self.x.XDefaultScreen.argtypes=[C.c_void_p]
  screen=self.x.XDefaultScreen(self.d)
  self.x.XRootWindow.argtypes=[C.c_void_p,C.c_int];self.x.XRootWindow.restype=C.c_ulong
  self.root=self.x.XRootWindow(self.d,screen)
  self.x.XQueryPointer.argtypes=[C.c_void_p,C.c_ulong]+[C.c_void_p]*7
  self.size=(self.x.XDisplayWidth(self.d,screen),self.x.XDisplayHeight(self.d,screen))
  self.placed=0.;self.started=0.;self.starts=0
  self.double=os.environ.get('RB_UI_DOUBLE')!='0';self.first=(0.,0,None);self.bought=0.
  self.exact=os.environ.get('RB_UI_POINTER')!='0'
  self.picture=Path('/dev/shm')/('ashen-ui-'+Path(os.environ.get('RB_SESSION','none')).name)
  self.capture=None
  if os.environ.get('RB_UI')!='0':self.start_capture()
  self.verify=os.environ.get('RB_VERIFY')=='1'
  self.ui_log=os.environ.get('RB_UI_LOG')!='0';self.lines=0
  self.assist=Assist(self.note)
  print('CONTROLS',display,flush=True)
 def note(self,*words):
  # Short lasting trace of the inventory and spell keys, in record.log.
  if self.ui_log and self.lines<400:self.lines+=1;print('KEY',*words,time.strftime('%H:%M:%S'),flush=True)
 def start_capture(self):
  self.started=time.monotonic();self.starts+=1
  try:self.capture=subprocess.Popen([sys.executable,str(Path(__file__).with_name('ui_panel.py'))])
  except OSError as error:print('UI PANEL',error,flush=True)
 def watch_capture(self,now):
  # A lost X connection ends the helper from inside Xlib; the panel needs a new one.
  if self.capture and now-self.started>2 and self.starts<20 and self.capture.poll() is not None:
   print('UI PANEL helper ended',self.capture.returncode,'restart',self.starts,time.strftime('%H:%M:%S'),flush=True)
   self.start_capture()
 def area(self):
  """Where the picture shown in UE lies on the screen: x, y, width, height."""
  if self.exact:
   try:
    with self.picture.open('rb') as file:head=file.read(PLACE_AT+PLACE.size)
    magic,width,height=struct.unpack_from('<4sII',head);place,x,y=PLACE.unpack_from(head,PLACE_AT)
    if magic==b'UF01' and place==b'WN01' and width and height:return x,y,width,height
   except (OSError,struct.error):pass
  return 0,0,*self.size
 def place(self,now):
  # The pixel under the pointer in UE, not the nearest edge of the whole screen.
  px,py=self.pixel();self.placed=now
  self.move(px,py)
 def pixel(self):
  x,y,width,height=self.area()
  return x+min(self.point[0]*width//65535,width-1),y+min(self.point[1]*height//65535,height-1)
 def move(self,px,py):
  self.xt.XTestFakeMotionEvent(self.d,-1,max(0,min(px,self.size[0]-1)),max(0,min(py,self.size[1]-1)),0)
 def press(self,button,now):
  # The sheet buys a skill only on a double click, and Wine accepts one only
  # within 500 ms and one pixel; a hand drifts more than that.
  spot=self.pixel();at,last,where=self.first
  near=where and button==last and now-at<.5 and max(abs(spot[0]-where[0]),abs(spot[1]-where[1]))<=8
  if near and self.double:spot=where;self.move(*spot)
  self.first=(0.,0,None) if near else (now,button,spot)
  self.note('button',button,'double' if near else 'single','pixel',*spot,'ms',int(now*1000)%100000)
 def buy(self,now):
  # The game ignores a single click on a skill. One click of the player is
  # completed to the double click that buys; the second click of a hand that
  # double clicks anyway must not buy the next level.
  at,button,where=self.first;spot=self.pixel();_,_,width,height=self.area()
  if not (self.double and where and button==512 and now-at<.5 and now-self.bought>.7 and (width,height)==(1280,720)):return
  if max(abs(spot[0]-where[0]),abs(spot[1]-where[1]))>8 or not skill_at(*where):return
  self.bought=now;self.first=(0.,0,None);self.move(*where)
  self.key(1,True);self.key(1,False);self.x.XFlush(self.d)
  self.note('buy click completed',*where)
 def pointer(self):
  """Where the X server of the game really has the pointer, and over which window."""
  root,child=C.c_ulong(),C.c_ulong();at=[C.c_int() for _ in range(4)];mask=C.c_uint()
  if not self.x.XQueryPointer(self.d,self.root,C.byref(root),C.byref(child),*map(C.byref,at),C.byref(mask)):return ('?',)
  return at[0].value,at[1].value,'window',hex(child.value)
 def key(self,k,down):
  if isinstance(k,int):self.xt.XTestFakeButtonEvent(self.d,k,int(down),0)
  else:self.xt.XTestFakeKeyEvent(self.d,self.keys[k],int(down),0)
 def apply(self,bits,dx,dy):
  changed=bits^self.held
  if not (changed or dx or dy):return
  for i,key in enumerate(buttons):
   if changed&(1<<i) and (i!=30 or self.verify):
    self.key(key,bits&(1<<i)!=0)
    if 20<=i<=29 and bits&(1<<i):self.note(key,'sent to game','panel',int(self.panel))
  self.held=bits
  if dx or dy:self.xt.XTestFakeRelativeMotionEvent(self.d,dx,dy,0)
  self.x.XFlush(self.d)
 def interface(self,raw):
  sig,_,held,wheel,x,y,panel=ui_packet.unpack(raw)
  if sig!=b'IN02' or held>>len(taps) or abs(wheel)>16 or panel>1:return
  # A held Escape would repeat into the game menu once the book has closed.
  for i,key in enumerate(taps):
   if held&~self.tapped&(1<<i):
    self.key(key,True);self.key(key,False);self.note(key,'sent to game','panel',panel)
  self.tapped=held
  for _ in range(min(abs(wheel),8)):
   button=4 if wheel>0 else 5
   self.key(button,True);self.key(button,False)
  if panel!=self.panel:
   # A button pressed for one side must not act on the other.
   self.apply(0,0,0);self.panel=bool(panel);self.point=None
   self.note('panel','open' if panel else 'closed')
  if panel and (x,y)!=self.point:
   self.point=(x,y);self.place(time.monotonic())
  self.x.XFlush(self.d)
 def pump(self,stream):
  now=time.monotonic()
  for _ in range(64):
   try:raw,addr=self.sock.recvfrom(256)
   except BlockingIOError:break
   if len(raw)==use_target.size and addr[0]=='127.0.0.1':self.assist.receive(raw,now);continue
   if addr!=('127.0.0.1',28019):continue
   if len(raw)==ui_packet.size:self.interface(raw);continue
   if len(raw)!=packet.size:continue
   sig,bits,dx,dy=packet.unpack(raw)
   if sig!=b'IN01' or bits>>len(buttons) or max(abs(dx),abs(dy))>4096:continue
   if not self.verify:bits&=~(1<<30)
   self.last=now;self.sent+=1
   if self.sent==1:print('INPUT READY',flush=True)
   pressed=bits&~self.held
   event_time=time.monotonic_ns()
   if self.panel:pressed=0
   if bits&1024 and not self.panel and not stream.block:stream.action(b'EV_BLOCK',event_time)
   if (not bits&1024 or self.panel) and stream.block:stream.action(b'EV_FREE',event_time)
   if pressed&256:stream.action(b'EV_KICK',event_time)
   if pressed&512:stream.action(b'EV_ATTACK',event_time)
   if self.panel and self.point and self.exact:
    # The game centres its pointer when the mouse look ends; put it back before
    # a button goes down and while none is held, never during a drag.
    if bits&~self.held&1536 or (not self.held&1536 and now-self.placed>.1):self.place(now)
    if bits&~self.held&1536:self.press(bits&~self.held&1536,now)
    if self.held&~bits&1536:self.note('button',self.held&~bits&1536,'up','pointer',*self.pointer(),'ms',int(now*1000)%100000)
   bits,ax,ay=self.assist.step(bits,dx,dy,now,self.panel or bool(bits&(1<<11)))
   released=self.panel and self.held&~bits&512
   self.apply(bits,dx+ax,dy+ay)
   if released:self.buy(now)
  if now-self.last>.3:self.apply(0,0,0);self.panel=False;self.tapped=0
  self.watch_capture(now)
  stream.block=bool(self.held&1024) and not self.panel
 def sample(self):
  self.key("F8",True);self.key("F8",False);self.x.XFlush(self.d)
 def quit(self):
  self.apply(0,0,0)
  self.key('F11',True);self.key('F11',False);self.x.XFlush(self.d)
 def close(self):
  try:
   self.apply(0,0,0)
  finally:
   if self.capture:
    # Gamescope ends its children at once; let the helper remove its file.
    self.capture.terminate()
    try:self.capture.wait(2)
    except subprocess.TimeoutExpired:self.capture.kill()
   self.sock.close()
   self.x.XCloseDisplay(self.d)
