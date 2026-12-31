from model import *
def quat(q):
 x,y,z,w=q
 return np.array([[1-2*(y*y+z*z),2*(x*y-z*w),2*(x*z+y*w)],[2*(x*y+z*w),1-2*(x*x+z*z),2*(y*z-x*w)],[2*(x*z-y*w),2*(y*z+x*w),1-2*(x*x+y*y)]])
def euler(r):
 x,y,z=r
 a,b,c=np.cos(r);d,e,f=np.sin(r)
 return np.array([[c*b,c*e*d-f*a,c*e*a+f*d],[f*b,f*e*d+c*a,f*e*a-c*d],[-e,b*d,b*a]])
def channel(m,h,frame):
 off=struct.unpack_from('<H',m,h)[0]
 if not off:return 0
 return off
def sample(m,p,n):
 while True:
  valid,total=struct.unpack_from('<BB',m,p);assert total and valid
  if n<total:return struct.unpack_from('<h',m,p+2+2*min(n,valid-1))[0]
  p+=2+valid*2;n-=total
def vector(m,p,n):
 return np.array([sample(m,p+i,n) if i else 0 for i in struct.unpack_from('<3H',m,p)])
def pose(m,seq,n):
 h=I(m,184)+100*seq;assert 0<=n<I(m,h+16) and not I(m,h+52)
 p=h+I(m,h+56)
 keys={}
 while True:
  idx,flags,off=struct.unpack_from('<BBH',m,p)
  if idx==255:break
  keys[idx]=(p+4,flags)
  if off<=0:break
  p+=off
 mats=[]
 for i in range(I(m,156)):
  k=I(m,160)+216*i;parent=I(m,k+4)
  def xyz(off):return np.array(struct.unpack_from('<3f',m,k+off))
  pos=xyz(32);q=quat(struct.unpack_from('<4f',m,k+44))
  if i in keys:
   u0,fl=keys[i]
   if fl&2:
    x,y,z=struct.unpack_from('<3H',m,u0);a=(x-32768)/32768;b0=(y-32768)/32768;c=((z&32767)-16384)/16384
    d=math.sqrt(max(0,1-a*a-b0*b0-c*c))*(-1 if z&32768 else 1);q=quat([a,b0,c,d]);u0+=6
   if fl&8:q=euler(xyz(60)+vector(m,u0,n)*xyz(84));u0+=6
   if fl&1:pos=np.array(struct.unpack_from('<3e',m,u0))
   if fl&4:pos=pos+vector(m,u0,n)*xyz(72)
  t=np.eye(4);t[:3,:3]=q;t[:3,3]=pos
  mats.append(mats[parent]@t if parent>=0 else t)
 return np.asarray(mats)
def skin(obj,mat):
 m,bones,a,parts,dirs=obj
 transforms=[]
 for i,(name,parent) in enumerate(bones):
  tw=np.eye(4);tw[:3]=np.array(struct.unpack_from('<12f',m,I(m,160)+216*i+96)).reshape(3,4)
  transforms.append(mat[i]@tw)
 v=np.column_stack([a[:,4:7],np.ones(len(a))]);tt=np.array(transforms)
 ids=a.copy().view('uint8').reshape(-1,48)[:,12:16]
 assert max(ids[:,3])<=3
 res=np.zeros((len(a),3))
 for j in range(3):
  valid=ids[:,3]>j
  res[valid]+=a[valid,j,None]*np.einsum('ijk,ik->ij',tt[ids[valid,j],:3,:],v[valid])
 return res
import math
if __name__=='__main__':
 obj=data('models/npc/player/first_basic.mdl');m=get('mm/models/npc/player/first_animations_sword.mdl')
 for seq,n in [(0,0),(1,25),(2,5),(10,0),(57,0),(59,0)]:
  q=pose(m,seq,n);p=skin(obj,q)
  print(seq,'eye',q[3,:3,3].round(1),'hand',q[9,:3,3].round(1),'L',q[35,:3,3].round(1),'bounds',p.min(0).round(1),p.max(0).round(1))
 cnt=collections.Counter()
 for name in set(p[0] for p in props()):
  try:o=data(name);cnt['ok']+=1
  except Exception as e:cnt[type(e).__name__]+=1
 print(cnt)
