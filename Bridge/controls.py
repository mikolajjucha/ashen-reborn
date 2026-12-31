"""Forward game controls only to the private Xwayland display created by Gamescope."""
import ctypes as C
import os, socket, struct, time

packet = struct.Struct('<4sIii')
buttons = ('w','a','s','d','space','Shift_L','Control_L','e','f',1,3,'p','F9','q','x','r','Up','Down','Left','Right',
           'Tab','1','2','3','4','5','6','7','8','9','F6')
if len(buttons) > 32:
 raise RuntimeError('IN01 state exceeds uint32 capacity')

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
  self.keys={k:self.x.XKeysymToKeycode(self.d,self.x.XStringToKeysym(k.encode())) for k in (*buttons,'F8','F11') if isinstance(k,str)}
  if not all(self.keys.values()):raise RuntimeError('Missing game key')
  self.held=0;self.last=0;self.sent=0
  self.verify=os.environ.get('RB_VERIFY')=='1'
  print('CONTROLS',display,flush=True)
 def key(self,k,down):
  if isinstance(k,int):self.xt.XTestFakeButtonEvent(self.d,k,int(down),0)
  else:self.xt.XTestFakeKeyEvent(self.d,self.keys[k],int(down),0)
 def apply(self,bits,dx,dy):
  changed=bits^self.held
  if not (changed or dx or dy):return
  for i,key in enumerate(buttons):
   if changed&(1<<i) and (i!=30 or self.verify):self.key(key,bits&(1<<i)!=0)
  self.held=bits
  if dx or dy:self.xt.XTestFakeRelativeMotionEvent(self.d,dx,dy,0)
  self.x.XFlush(self.d)
 def pump(self,stream):
  now=time.monotonic()
  for _ in range(64):
   try:raw,addr=self.sock.recvfrom(64)
   except BlockingIOError:break
   if addr!=('127.0.0.1',28019) or len(raw)!=packet.size:continue
   sig,bits,dx,dy=packet.unpack(raw)
   if sig!=b'IN01' or bits>>len(buttons) or max(abs(dx),abs(dy))>4096:continue
   if not self.verify:bits&=~(1<<30)
   self.last=now;self.sent+=1
   if self.sent==1:print('INPUT READY',flush=True)
   pressed=bits&~self.held
   event_time=time.monotonic_ns()
   if bits&1024 and not stream.block:stream.action(b'EV_BLOCK',event_time)
   if not bits&1024 and stream.block:stream.action(b'EV_FREE',event_time)
   if pressed&256:stream.action(b'EV_KICK',event_time)
   if pressed&512:stream.action(b'EV_ATTACK',event_time)
   self.apply(bits,dx,dy)
  if now-self.last>.3:self.apply(0,0,0)
  stream.block=bool(self.held&1024)
 def sample(self):
  self.key("F8",True);self.key("F8",False);self.x.XFlush(self.d)
 def quit(self):
  self.apply(0,0,0)
  self.key('F11',True);self.key('F11',False);self.x.XFlush(self.d)
 def close(self):
  try:
   self.apply(0,0,0)
  finally:
   self.sock.close()
   self.x.XCloseDisplay(self.d)
