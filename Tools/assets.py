from pathlib import Path
import os
import struct,collections
root=Path(os.environ["RB_HOST"])/"game/vpks"
files={}
for f in root.glob('*dir.vpk'):
 b=f.read_bytes(); i=28
 def read():
  global i
  j=b.index(0,i); s=b[i:j].decode('latin1');i=j+1;return s
 while ext:=read():
  while folder:=read():
   while name:=read():
    crc,n,a,o,l,t=struct.unpack_from('<IHHIIH',b,i);i+=18
    files[(folder+'/'+name+'.'+ext).lower()]=(f.with_name(f.name.replace('dir',f'{a:03}')),o,l,b[i:i+n]);i+=n
def get(k):
 p,o,l,b=files[k]
 with p.open('rb') as h:
  h.seek(o);return b+h.read(l)
