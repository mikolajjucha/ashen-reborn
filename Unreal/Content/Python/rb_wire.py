"""RB01, little endian. UE frame: +X forward, +Y right, +Z up, centimetres."""
import math, struct
from pathlib import Path
HEAD=struct.Struct("<4sIII3fI")
ITEM=struct.Struct("<ii24s12f")
ANCHOR=(1408.,320.,-416.)
def position(v):
    x,y,z=v
    return (x-1408)*2.54, (320-y)*2.54, (z+416)*2.54
def angles(v):
    pitch,yaw,roll=v
    return (roll,-pitch,-yaw)
def decode(b):
    if len(b)<32:
        raise ValueError("short header")
    sig,q,ms,n,*rot,has=HEAD.unpack_from(b)
    if sig!=b'RB01' or not 1<=n<=481 or len(b)!=32+n*80 or has not in (0,1):
        raise ValueError("RB01 length or signature")
    objs={}
    for i in range(n):
        k,serial,name,*v=ITEM.unpack_from(b,32+80*i)
        if not 0<=k<4096 or k in objs or not all(math.isfinite(x) and abs(x)<1e6 for x in v):
            raise ValueError("invalid entity")
        kind=name.partition(b'\0')[0].decode('ascii')
        objs[k]=(serial,kind,v[:3],v[3:6],v[6:9],v[9:12])
    if 1 not in objs or objs[1][1]!='player' or bool(has)!=(0 in objs):
        raise ValueError("missing player or bad camera")
    return q,ms,objs
def replay(path):
    with Path(path).open('rb') as f:
        while head:=f.read(12):
            if len(head)!=12: raise ValueError("truncated capture")
            t,n=struct.unpack('<QI',head)
            if n>38512 or n<32:raise ValueError("oversize packet")
            raw=f.read(n)
            if len(raw)!=n: raise ValueError("short packet")
            yield t,decode(raw)
