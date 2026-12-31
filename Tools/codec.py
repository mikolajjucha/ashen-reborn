from assets import *
from PIL import Image
import io
def info(b):
 assert b[:4]==b'VTF\0'
 w,h=struct.unpack_from('<HH',b,16)
 fmt,n=struct.unpack_from('<IB',b,52)
 return w,h,fmt,n
class UnsupportedVTF(ValueError):pass
_BLOCK={13:(8,1),14:(16,2),15:(16,3),20:(8,1)}
# Uncompressed formats: bytes per pixel, Pillow mode, raw byte order.
_RAW={0:(4,'RGBA','RGBA'),1:(4,'RGBA','ABGR'),2:(3,'RGB','RGB'),3:(3,'RGB','BGR'),5:(1,'L','L'),6:(2,'LA','LA'),12:(4,'RGBA','BGRA'),16:(4,'RGB','BGRX')}
def _size(w,h,fmt):
 if fmt in _BLOCK:return ((w+3)//4)*((h+3)//4)*_BLOCK[fmt][0]
 return w*h*_RAW[fmt][0]
def decode(b,level=0):
 w,h,fmt,n=info(b)
 if fmt not in _BLOCK and fmt not in _RAW:raise UnsupportedVTF('nieobsługiwany format VTF %d'%fmt)
 if not w or not h or not 0<=level<n:raise UnsupportedVTF('nieprawidłowy rozmiar lub poziom VTF')
 minor,=struct.unpack_from('<I',b,8);flags,=struct.unpack_from('<I',b,20)
 frames=max(1,struct.unpack_from('<H',b,24)[0])
 if flags&0x4000:raise UnsupportedVTF('VTF jest mapą sześcienną')
 if minor>=2 and struct.unpack_from('<H',b,63)[0]>1:raise UnsupportedVTF('VTF jest teksturą 3D')
 # Mips are stored smallest first; every mip holds all animation frames.
 end=len(b)
 for i in range(level+1):
  size=_size(w,h,fmt);offset=end-size*frames
  if offset<64:raise UnsupportedVTF('ucięte dane VTF')
  if i==level:
   data=b[offset:offset+size]
   if fmt in _BLOCK:return Image.frombytes('RGBA',(w,h),data,'bcn',(_BLOCK[fmt][1],))
   _,mode,raw=_RAW[fmt]
   return Image.frombytes(mode,(w,h),data,'raw',raw).convert('RGBA')
  end=offset;w=max(1,w//2);h=max(1,h//2)
def compress(data,w,h,fmt):
 img=Image.frombytes('RGBA',(w,h),data)
 f=io.BytesIO()
 img.save(f,format='DDS',pixel_format='DXT1' if fmt==13 else 'DXT5')
 p=f.getvalue()[128:];assert len(p)==max(w,4)*max(h,4)*(1 if fmt==15 else .5)
 return p
if __name__=='__main__':
 for k in files:
  if k.endswith(('l00_stone_plaster.vtf','l00_stone_dark.vtf','l00_stone_base.vtf','l00_stoneblocks.vtf','l08_pavestone_bright.vtf','l00_wall_frieze_b.vtf','l00_plaster.vtf','l12_pavestone.vtf')):
   b=get(k);print(k,info(b));decode(b,2).save(k.split('/')[-1]+'.png')
 for w in (16,8,4,2,1): print(len(compress(bytes(w*w*4),w,w,13)))
