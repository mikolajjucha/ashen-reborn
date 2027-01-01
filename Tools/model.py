from mesh import *
I=lambda b,p:struct.unpack_from('<i',b,p)[0]
def st(b,p):return b[p:b.index(b'\0',p)].decode('latin1')
def props():
 g=lump(35);p,n=struct.unpack_from('<ii',g,16);q=p
 names=[st(b,p+4+128*i).lower().replace('\\','/') for i in range(I(b,p))]
 p+=4+128*len(names);p+=4+2*I(b,p);n=I(b,p)
 for i in range(n):
  off=p+4+i*136
  x,y,z,pitch,yaw,roll,k=struct.unpack_from('<6fH',b,off)
  yield names[k],(x,y,z),(pitch,yaw,roll)
def _file(key):
 """From the VPK; a model missing there may lie unpacked in a mod folder."""
 try:return get(key)
 except KeyError:
  info=(root/'mm/gameinfo.txt').read_text('latin1')
  info=re.sub(r'//[^\n]*','',info)
  found=re.search(r'(?i)"?SearchPaths"?\s*\{([^{}]*)\}',info)
  for folder in re.findall(r'(?im)^\s*"?Game"?[ \t]+"?([^"\s]+)',found[1] if found else ''):
   p=root/folder.replace('\\','/').replace('|gameinfo_path|','mm/')/key[3:]
   if p.is_file():return p.read_bytes()
  raise
def data(nm,verbose=0):
 path='mm/'+re.sub(r'^(\./|/)+','',re.sub('/+','/',nm[:-4]))  # ./models/..., house//x.mdl
 m,v,t=[_file(path+ext) for ext in ('.mdl','.vvd','.dx90.vtx')]
 assert m[:4]==b'IDST' and I(m,4)==44 and I(m,8)==I(v,8)==I(t,16)
 parts=[];num=I(v,16);a=np.frombuffer(v,'<f4',count=num*12,offset=I(v,56)).reshape(-1,12)
 if I(v,48):
  indices=[]
  for j in range(I(v,48)):
   level,s0,count=struct.unpack_from('<3i',v,I(v,52)+j*12)
   indices.extend(range(s0,s0+count))
  assert len(indices)==num
  a=a[indices]
 names=[st(m,k+I(m,k)) for k in range(I(m,208),I(m,208)+I(m,204)*64,64)]
 dirs=[st(m,I(m,I(m,216)+i*4)) for i in range(I(m,212))]
 if verbose:print('tex',names[:5],dirs[:3],num,a[:,4:7].min(0),a[:,4:7].max(0))
 bones=[]
 for x in range(I(m,160),I(m,160)+I(m,156)*216,216):
  bones.append((st(m,x+I(m,x)),I(m,x+4)))
 if verbose:print('bones',bones[:4])
 body=I(m,236);model=body+I(m,body+12);vbody=I(t,32);vmodel=vbody+I(t,vbody+4);lod=vmodel+I(t,vmodel+4)
 if verbose:print('body',struct.unpack_from('<4i',m,body), 'mdl',struct.unpack_from('<6i',m,model+72),'lod',struct.unpack_from('<iif',t,lod))
 for ix in range(I(t,lod)):
  mesh=model+I(m,model+76)+ix*116
  h=lod+I(t,lod+4)+ix*9
  if verbose:print('mesh',struct.unpack_from('<5i',m,mesh),struct.unpack_from('<iiB',t,h))
  for j in range(I(t,h)):
   group=h+I(t,h+4)+j*25
   nv,vo,ni,io,ns,so,flags=struct.unpack_from('<6iB',t,group)
   if verbose:print(nv,vo,ni,io,ns,so,flags,'strip',struct.unpack_from('<4ihBii',t,group+so))
   inds=np.frombuffer(t,'<u2',ni,group+io)
   lut=np.ndarray((nv,),dtype='<u2',buffer=t,offset=group+vo+4,strides=(9,))
   ids=lut[inds].astype(int)+I(m,mesh+12)
   if verbose:print('ids',ids.min(),ids.max())
   faces=[]
   for jj in range(ns):
    count,offset,_,_,_,fl=struct.unpack_from('<4ihB',t,group+so+27*jj)
    ii=ids[offset:offset+count]
    if fl&1:faces.extend(ii.reshape(-1,3))
    else:faces.extend([[ii[z+(z%2)],ii[z+1-(z%2)],ii[z+2]] for z in range(len(ii)-2)])
   faces=np.array(faces)
   if not len(faces):continue
   v0,v1,v2=a[faces,4:7].transpose(1,0,2)
   neg=(np.cross(v1-v0,v2-v0)*a[faces[:,0],7:10]).sum(1)<0
   faces[neg]=faces[neg][:,[0,2,1]]
   parts.append((names[I(m,mesh)].lower(),faces))
 return m,bones,a,parts,dirs
