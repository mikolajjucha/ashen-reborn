from pathlib import Path
import numpy as np,json,struct
class File:
 def __init__(self):
  self.j=dict(asset=dict(version='2.0',generator='Reborn 0.3.0-beta.1 local L00 reader'),scene=0,scenes=[{'nodes':[0]}],nodes=[{'mesh':0}],meshes=[{'primitives':[]}],accessors=[],bufferViews=[],materials=[],textures=[],images=[])
  self.bin=bytearray();self.tex={}
 def blob(self,data):
  self.bin.extend(b'\0'*(-len(self.bin)%4))
  idx=len(self.j['bufferViews']);self.j['bufferViews'].append(dict(buffer=0,byteOffset=len(self.bin),byteLength=len(data)));self.bin.extend(data);return idx
 def array(self,v,idx=False):
  v=np.ascontiguousarray(v,dtype='<u4' if idx else '<f4')
  assert np.isfinite(v).all()
  a=dict(bufferView=self.blob(v.tobytes()),componentType=5125 if idx else 5126,count=len(v),type='SCALAR' if idx else 'VEC'+str(v.shape[1]))
  if not idx:a.update(min=v.min(0).tolist(),max=v.max(0).tolist())
  i=len(self.j['accessors']);self.j['accessors'].append(a);return i
 def texture(self,n,bytes):
  if n in self.tex:return self.tex[n]
  x=len(self.j['images']);self.j['images'].append(dict(name=n,bufferView=self.blob(bytes),mimeType='image/png'));self.j['textures'].append(dict(source=x,name=n));self.tex[n]=x;return x
 def material(self,name,albedo,normal=None,orm=None,color=(1,1,1,1),metal=0):
  p=dict(baseColorFactor=color,metallicFactor=metal,roughnessFactor=1 if orm else .77)
  if albedo:p['baseColorTexture']=dict(index=self.texture(name+'_D',albedo))
  j={'name':'M_'+name,'pbrMetallicRoughness':p,'doubleSided':True}
  if normal:j['normalTexture']=dict(index=self.texture(name+'_N',normal))
  if orm:
   t=self.texture(name+'_ORM',orm);p['metallicRoughnessTexture']=dict(index=t);j['occlusionTexture']=dict(index=t)
  self.j['materials'].append(j);return len(self.j['materials'])-1
 def part(self,pos,uv,inds,mat,color=None):
  pos=np.asarray(pos,dtype='f');uv=np.asarray(uv,dtype='f')
  faces=np.asarray(inds,dtype='i').reshape(-1,3)
  a,b,c=pos[faces].transpose(1,0,2);norm=np.cross(b-a,c-a)
  keep=np.linalg.norm(norm,axis=1)>1e-8;faces=faces[keep];norm=norm[keep]
  if not len(faces):return
  normals=np.zeros_like(pos)
  for corner in range(3):np.add.at(normals,faces[:,corner],norm)
  normals/=np.maximum(1e-12,np.linalg.norm(normals,axis=1,keepdims=True))
  good,inv=np.unique(faces.ravel(),return_inverse=True)
  attributes=dict(POSITION=self.array(pos[good]),NORMAL=self.array(normals[good]),TEXCOORD_0=self.array(uv[good]))
  if color is not None:attributes['COLOR_0']=self.array(np.asarray(color,dtype='f')[good])
  self.j['meshes'][-1]['primitives'].append(dict(attributes=attributes,indices=self.array(inv,True),material=mat))
 def save(self,path):
  self.bin.extend(b'\0'*(-len(self.bin)%4));self.j['buffers']=[dict(byteLength=len(self.bin))]
  name=Path(path).stem if len(self.j['meshes'])==1 and not getattr(self,'keep_names',False) else self.j['meshes'][0]['name'];self.j['meshes'][0]['name']=name;self.j['nodes'][0]['name']=name
  for k in ['textures','images']:
   if not self.j[k]:del self.j[k]
  j=json.dumps(self.j,separators=(',',':')).encode();j+=b' '*(-len(j)%4)
  with Path(path).open('wb') as stream:
   stream.write(struct.pack('<4sIII4s',b'glTF',2,28+len(j)+len(self.bin),len(j),b'JSON'))
   stream.write(j)
   stream.write(struct.pack('<I4s',len(self.bin),b'BIN\0'))
   stream.write(self.bin)
