"""Write a separate, opt-in AWC1 world for F10. Never overwrite Private/Collision."""
import json
import struct
import numpy as np

from skany import BASE, CFG, DATA, ORIGIN, Glb, backing, join_surfaces, dane_lib, maps, patches, rotation, source


def loads(raw):
    if raw[:8]!=struct.pack('<4sI',b'AWC1',1):
        raise ValueError('Expected Tools/world_collision.py AWC1 version 1')
    pos = 8
    def read(layout):
        nonlocal pos
        value = struct.unpack_from('<'+layout,raw,pos)
        pos += struct.calcsize('<'+layout)
        return value
    def advance(n):
        nonlocal pos
        pos += n
    for _ in range(read('H')[0]):
        advance(read('H')[0])
    for _ in range(2):
        for _ in range(read('I')[0]):
            advance(12*read('BIH')[2])
            for _ in range(read('H')[0]):
                advance(2*read('4fHB')[-1])
    prefix = raw[:pos]
    meshes = []
    for _ in range(read('I')[0]):
        material,n = read('HI')
        p = np.frombuffer(raw,'<f4',3*n,pos).reshape(-1,3)
        advance(12*n)
        nt, = read('I')
        f = np.frombuffer(raw,'<u2',3*nt,pos).reshape(-1,3)
        advance(6*nt)
        meshes.append((material,p,f))
    return prefix,meshes,raw[pos:]


def record(m,p,f):
    if len(p)>65536 or len(f)>262144 or f.max()>=len(p):
        raise ValueError('F10 limits')
    return (struct.pack('<HI',m,len(p))+np.asarray(p,'<f4').tobytes()+
            struct.pack('<I',len(f))+np.asarray(f,'<u2').tobytes())


def export(name):
    prefix,meshes,suffix = loads((BASE/'Collision'/(name+'.bin')).read_bytes())
    spec = json.loads((DATA/'spec.json').read_text())
    tag = dict(maps())[name]
    world = Glb(BASE/f'{tag}Materials/{tag}Stone.glb')
    bsp,_ = dane_lib.map_bytes(name.lower(),False)
    surfaces = {}
    seen = 0
    walls = list(patches(world,bsp,CFG['pilot_walls'][name]))
    join_surfaces(walls)
    for row in walls:
        backing(row)
        before = source(row['p']/100)+ORIGIN
        after = source(row['backing']/100)+ORIGIN
        hits = [i for i,(_,p,f) in enumerate(meshes)
                if len(p)==len(before) and abs(p-before).max()<.01]
        if len(hits)!=1:
            raise ValueError(f"{name} displacement {row['key']} AWC1 match {hits}")
        i, = hits
        mat,_,f = meshes[i]
        meshes[i] = mat,after,f
        surfaces[row['sector']] = mat
        seen += 1
    added = triangles = 0
    for sector,mat in surfaces.items():
        for key,rows in spec['sectors']['SC_'+sector]['instances'].items():
            if key.startswith(('SM_','SC_spall_')):
                continue
            with np.load(DATA/(key+'.npz')) as file:
                full = file['positions'][:,[0,2,1]],file['faces']
                small = (file['chip_positions'][:,[0,2,1]],file['chip_faces']) if 'chip_faces' in file else full
                width = np.ptp(full[0],axis=0).max()
            for x,y,z,pitch,yaw,roll,scale in rows:
                p,f = small if width*scale<105 else full
                loc = p@rotation(pitch,yaw,roll)*scale+[x,y,z]
                converted = loc/[2.54,-2.54,2.54]+ORIGIN
                meshes.append((mat,converted,f))
                added += 1
                triangles += len(f)
    if seen!=len(CFG['pilot_walls'][name]):
        raise ValueError('Missing displacement')
    out = DATA/'Collision'
    out.mkdir(exist_ok=True)
    file = out/(name+'.bin')
    file.write_bytes(prefix+struct.pack('<I',len(meshes))+b''.join(record(*m) for m in meshes)+suffix)
    print(name,'backings',seen,'added',added,'triangles',triangles,'bytes',file.stat().st_size)


if __name__=='__main__':
    for name in CFG['active']:
        export(name)
