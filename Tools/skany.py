"""Generate replacement meshes from scans. Reads exported world GLBs and RB_HOST BSPs."""
import argparse
from collections import defaultdict
from functools import lru_cache
import hashlib
import json
import re
import struct
import time
from pathlib import Path
import numpy as np
from PIL import Image

from glb import File
from l00_bones import Glb, ORIGIN, metres, norm, source
from new_rocks import find_models, maps
from oryginal import dane_lib
from skany_lib import DATA, ROOT, unit
from skany_shale import flake, shell, join_surfaces

CFG = json.loads((ROOT/'Tools/skany.json').read_text())
BASE = ROOT/'Private'
LAYOUT = json.loads((ROOT/'Tools/skany_layout.json').read_text())


def inventory():
    models = find_models(CFG['models'])
    result = dict(models={k:r['count'] for k,r in models.items()}, maps={})
    for name,tag in maps():
        g = Glb(BASE/f'{tag}Materials/{tag}Stone.glb')
        used = defaultdict(float)
        for mesh in g.doc['meshes']:
            for prim in mesh['primitives']:
                slot = g.doc['materials'][prim['material']]['name']
                if not re.search(CFG['walls'],slot):
                    continue
                p = g.array(prim['attributes']['POSITION']).astype(float)
                a,b,c = p[g.array(prim['indices']).reshape(-1,3)].transpose(1,0,2)
                cross = np.cross(b-a,c-a)
                ar = norm(cross)*.5
                steep = abs(cross[:,1]) < np.sqrt(2)*ar
                if steep.any():
                    used[slot] += float(ar[steep].sum())
        result['maps'][name] = {k:round(v,2) for k,v in used.items()}
        print(name,round(sum(used.values()),1),flush=True)
        del g
    result.update(m2=round(sum(sum(v.values()) for v in result['maps'].values()),2),
                  families=len(models),instances=sum(result['models'].values()))
    (DATA/'inventory.json').write_text(json.dumps(result,indent=2)+'\n')
    print(result['m2'],result['families'],result['instances'])


# Grid reader based on the N2 prototype. Reconstruct the BSP's checkerboard,
# and require the current export to match those diagonals.
def terrain(bsp):
    """Same start corner, order and float32 offsets as mesh.world. No brush faces."""
    def lump(index):
        start, size = struct.unpack_from('<ii', bsp, 8 + index * 16)
        return memoryview(bsp)[start:start + size]

    xyz = np.frombuffer(lump(3), '<f4').reshape(-1, 3)
    edges = np.frombuffer(lump(12), '<u2').reshape(-1, 2)
    se = np.frombuffer(lump(13), '<i4')
    ring = xyz[edges[abs(se), (se < 0).astype(int)]]
    planes = np.frombuffer(lump(1), '<f4').reshape(-1, 5)[:, :3]
    disps = lump(26)
    offsets = np.frombuffer(lump(33), '<f4').reshape(-1, 5)
    tags = np.frombuffer(lump(48), '<u2')
    faces = lump(7)
    first, count = struct.unpack_from('<ii', lump(14), 44)
    for i in range(first, first + count):
        plane, _, at, corners, _, di = struct.unpack_from('<HBxihhh', faces, 56 * i)
        if di < 0 or corners != 4:
            continue
        x, y, z, v, t, power = struct.unpack_from('<3f3i', disps, 176 * di)
        p = ring[at:at+4].astype(float)
        p = np.roll(p, -norm(p - [x, y, z]).argmin(), axis=0)
        n = (1 << power) + 1
        a, c = np.indices((n, n)).reshape(2, -1, 1) / (n - 1)
        grid = (1-c) * ((1-a)*p[0] + a*p[1]) + c * ((1-a)*p[3] + a*p[2])
        dv = offsets[v:v+n*n]
        grid += dv[:, :3] * dv[:, 3:4]
        yield di, n, grid, planes[plane], tags[t:t+2*(n-1)**2]


def triangles(n, parity):
    i = np.arange(n*n).reshape(n,n)[:-1, :-1].ravel()
    diag = np.where((i[:, None] % 2 == parity), [0,1,n, 1,n+1,n], [0,1,n+1, 0,n+1,n])
    return (i[:,None] + diag).reshape(-1,3)


def patches(world,bsp,selected,brushes=()):
    lookup = defaultdict(list)
    for di,n,grid,plane,tags in terrain(bsp):
        if di in selected:
            coords = metres(grid-ORIGIN).astype('f')
            lookup[tuple(coords[0])].append((di,n,coords,tags))
    for mesh in world.doc['meshes']:
        for part in mesh['primitives']:
            slot = world.doc['materials'][part['material']]['name']
            if not re.search(CFG['walls'],slot):
                continue
            pts = world.array(part['attributes']['POSITION'])
            uv = world.array(part['attributes']['TEXCOORD_0'])
            idx = world.array(part['indices']).reshape(-1,3).astype(int)
            for start,point in enumerate(pts):
                for di,n,coords,tags in lookup.get(tuple(point),()):
                    span = slice(start,start+n*n)
                    if not np.array_equal(pts[span],coords):
                        continue
                    mask = ((idx>=start)&(idx<span.stop)).all(1)
                    old = idx[mask]-start
                    if not np.array_equal(np.sort(old,1),np.sort(triangles(n,1),1)):
                        raise ValueError(f'Incomplete displacement {di}')
                    f = triangles(n,1).reshape(-1,2,3)
                    even = np.arange(n*n).reshape(n,n)[:-1,:-1].ravel()%2==0
                    f[even] = f[even,::-1]
                    f = f.reshape(-1,3)
                    if old[0,1]!=1:
                        f = f[:,[0,2,1]]
                    yield dict(key=di,sector=mesh['name'],slot=slot,part=part,mask=mask,
                               p=coords.astype(float)*100,start=start,uv=uv[span],f=f,walk=(tags&2)!=0,n=n)
            # Optional planar quadrilateral brush selections use the same clipping
            # path, respecting each face's original two triangles and winding.
            for brush in brushes:
                if (brush['sector'],brush['slot'])!=(mesh['name'],slot):
                    continue
                ix = np.array(brush['corners'])
                mask = np.isin(idx,ix).all(1)
                if len(np.unique(ix))!=4 or mask.sum()!=2:
                    raise ValueError('Incomplete brush face')
                f = (idx[mask,:,None]==ix).argmax(2)
                yield dict(key=brush['id'],sector=mesh['name'],slot=slot,part=part,mask=mask,
                           p=pts[ix].astype(float)*100,uv=uv[ix],f=f,walk=np.zeros(2,bool),n=2)


def rotation(pitch,yaw,roll):
    # UE FRotator expressed as column vectors. The importer maps (x,y,z)
    # glTF to (x,z,y) UE, the reverse of Tools/mesh.py's world conversion.
    sp,sy,sr = np.sin(np.radians([pitch,yaw,roll]))
    cp,cy,cr = np.cos(np.radians([pitch,yaw,roll]))
    return np.array([[cp*cy,cp*sy,sp],[sr*sp*cy-cr*sy,sr*sp*sy+cr*cy,-sr*cp],
                     [-(cr*sp*cy+sr*sy),cy*sr-cr*sp*sy,cr*cp]])


@lru_cache(None)
def vertices(key):
    g = Glb(DATA/('SC_'+key+'.glb'))
    part = g.doc['meshes'][0]['primitives'][0]
    return g.array(part['attributes']['POSITION']).astype(float)[:,[0,2,1]]*100


def layout(sector):
    items = defaultdict(list)
    for name,x,y,bottom,pitch,yaw,roll,width in LAYOUT[sector]:
        p = vertices(name)
        scale = width*100/np.ptp(p,axis=0).max()
        origin = (np.array([x,y,bottom])-ORIGIN)*[2.54,-2.54,2.54]
        origin[2] -= (p@rotation(pitch,yaw,roll))[:,2].min()*scale
        items['SC_'+name].append([*origin.tolist(),pitch,yaw,roll,float(scale)])
    return items


def backing(row):
    # Retain only the watertight inner boundary. Close each end exactly
    # at the old perimeter, and never extrude a walking surface.
    p = row['p'].copy()
    f = row['f']
    a,b,c = p[f].transpose(1,0,2)
    cross = np.cross(b-a,c-a)
    row['area'] = float(norm(cross).sum()/20000)
    normal = np.zeros_like(p)
    for i in range(3):
        np.add.at(normal,f[:,i],cross)
    n = row['n']
    inset = np.zeros(len(p))
    inset.reshape(n,n)[1:-1,1:-1] = 34.
    if 'weight' in row:
        # Paired edges move together. Keeping each tile outline pinned would
        # draw a raised grid through the middle of otherwise continuous beds.
        inset = row['weight'][:,0]*29.
    inset[f[row['walk']|(unit(cross)[:,1]>.69)].ravel()] = 0.
    p -= row.get('directions',unit(normal))*inset[:,None]
    row['backing'] = p


@lru_cache(None)
def mean_scan(name):
    path = DATA/name/'textures'/(name+'_diff_4k.jpg')
    with Image.open(path) as im:
        im.draft('RGB',(512,512))
        rgb = np.asarray(im.convert('RGB').resize((256,256))).astype(float)
    return rgb[rgb.sum(2)>30].mean(0)


def material(name,tint):
    # Apply only a low-frequency grade. Preserve photogrammetric detail.
    ratio = (tint/mean_scan(name))**2.05
    return dict(scan=name,gain=ratio.tolist(),target=tint.tolist())


@lru_cache(None)
def facets(name):
    g = Glb(DATA/('SC_'+name+'.glb'))
    return g.array(g.doc['meshes'][0]['primitives'][0]['indices']).reshape(-1,3)


@lru_cache(None)
def size(name):
    return np.ptp(vertices(name),axis=0)


def edge_key(a,b):
    return tuple(sorted([tuple(a.round(1)),tuple(b.round(1))]))


def floor_edges(bsp,rows):
    """Match the wall's bottom edge to actual walkable terrain triangles."""
    edges = {}
    for row in rows:
        row['foot'] = []
        p = row['p'][:,[0,2,1]]
        for a,b,c in p[row['f']]:
            for u,v in ((a,b),(b,c),(c,a)):
                edges[edge_key(u,v)] = row
    if not edges:
        return
    points = np.concatenate([r['p'][:,[0,2,1]] for r in rows])
    lo,hi = points.min(0)-.5,points.max(0)+.5
    for di,n,grid,plane,tags in terrain(bsp):
        if not (tags&2).any():
            continue
        p = metres(grid-ORIGIN).astype('f').astype(float)[:,[0,2,1]]*100
        if (p.min(0)>hi).any() or (p.max(0)<lo).any():
            continue
        for a,b,c in p[triangles(n,1)]:
            axis = unit(np.cross(b-a,c-a))
            if abs(axis[2])<.75:
                continue
            axis *= np.sign(axis[2])
            for u,v,tip in ((a,b,c),(b,c,a),(c,a,b)):
                row = edges.get(edge_key(u,v))
                if row is not None and di!=row['key']:
                    row['foot'].append((u,v,tip,axis))


def detail(tag,sector,rows,items):
    """Anchor a few clusters in the local stone and turf, never on a vertical face."""
    cfg = CFG['deposits'].get(sector)
    if not cfg:
        return
    rng = np.random.default_rng(cfg['seed'])
    big = [(key[3:],t) for key,group in items.items() for t in group]
    used = []
    def chip(point,axis,width,limit):
        if any(norm(point-p)<.41*(width+w) for p,w in used):
            return False
        name = rng.choice(['spall_a','spall_b','spall_c'])
        yaw = rng.uniform(-180,180)
        c,s = np.cos(np.radians(yaw)),np.sin(np.radians(yaw))
        # Resolve the resting slope in the flake's own frame, then twist it
        # around that normal. The origin remains slightly inside its support.
        pitch = np.degrees(np.arctan2(-axis@[c,s,0],axis[2]))+rng.uniform(-5,5)
        roll = np.degrees(np.arcsin(np.clip(axis@[-s,c,0],-1,1)))+rng.uniform(-6,6)
        scale = width/size(name).max()
        support = (vertices(name)@rotation(pitch,yaw,roll)@axis).max()*scale
        depth = max(.13*support,support-limit)
        origin = point-axis*depth
        items['SC_'+name].append([*(round(float(x),3) for x in origin),
                                  round(pitch,2),round(yaw,2),round(roll,2),round(scale,6)])
        used.append((point,width))
        return True

    # Find upper surfaces on the actual broken lips and on the parent scans.
    # A lip and the wall behind it may both approach one anchor. Prefer the
    # outermost patch and keep a cluster on that same patch.
    patches = []
    axis = np.array(cfg['towards'])
    for key,(x,y,z,pitch,yaw,roll,scale) in big:
        p = vertices(key)@rotation(pitch,yaw,roll)*scale+[x,y,z]
        a,b,c = p[facets(key)].transpose(1,0,2)
        n = unit(np.cross(c-a,b-a))
        centre = (a+b+c)/3
        ok = n[:,2]>.77
        if ok.any():
            patches.append((centre[ok],n[ok]))
        # Chips collect on the freshly broken outward lips of the upper beds.
        # Keep the broad central strata clear and leave gaps between deposits.
        if not key.startswith('lip_') or not ok.any():
            continue
        altitude = z/2.54+ORIGIN[2]
        if altitude<cfg['crest_min'] or (altitude>cfg['cap_min'] and rng.random()>.73):
            continue
        exposed = centre[ok]
        up = n[ok]
        direction = rotation(pitch,yaw,roll)[1]
        ahead = exposed@direction
        edge = np.flatnonzero(ahead>np.quantile(ahead,.80))
        origin = exposed[rng.choice(edge)]
        dist = norm(exposed-origin)
        loose = rng.random()<.30
        left = 2 if loose else int(rng.integers(5,13))
        for j in np.argsort(dist*rng.uniform(.36,1.35,len(dist)))[:100]:
            if dist[j]>44:
                continue
            width = (2.+23*rng.random()**1.9) if left<6 else rng.uniform(13.,25.)
            if chip(exposed[j],up[j],width,4. if altitude>cfg['cap_min'] else 7.):
                left -= 1
            if left==0:
                break
    for anchor in cfg['beds']:
        ref = (np.array(anchor[:3])-ORIGIN)*[2.54,-2.54,2.54]
        best = None
        for centres,normals in patches:
            ix = np.flatnonzero(norm(centres-ref)<anchor[3])
            if len(ix)<3:
                continue
            offset = centres[ix]-ref
            score = offset@axis-.35*norm(offset)
            rank = score.max()
            if best is None or rank>best[0]:
                best = (rank,centres[ix],normals[ix],centres[ix[score.argmax()]])
        if best is None:
            continue
        _,points,normals,first = best
        order = np.argsort(norm(points-first)*rng.uniform(.5,1.8,len(points)))
        left = anchor[4]
        for j in order[:600]:
            width = rng.uniform(14,25) if left==anchor[4] else 2.+21.*rng.random()**1.8
            if chip(points[j],normals[j],width,6.):
                left -= 1
            if left==0:
                break
    # The walkable terrain includes both the foot and the turf at the crest.
    # Pin every flake to a point inside its actual support triangle.
    for row in rows:
        for a,b,c,axis in row.get('foot',[]):
            for anchor in cfg['foot']:
                ref = (np.array(anchor[:3])-ORIGIN)*[2.54,-2.54,2.54]
                t = np.clip((ref-a)@(b-a)/max(1.,(b-a)@(b-a)),0.,1.)
                if norm(a+t*(b-a)-ref)>anchor[3]:
                    continue
                left = anchor[4]
                for _ in range(left*6):
                    edge = a+np.clip(t+rng.normal(0,.15),.03,.97)*(b-a)
                    high = edge[2]/2.54+ORIGIN[2]>cfg['cap_min']
                    if high:
                        d = rng.choice([rng.uniform(.5,8),rng.uniform(15,57),rng.uniform(67,135)],p=[.48,.29,.23])
                    else:
                        d = rng.uniform(3,43)
                    pos = edge+unit(c-edge)*min(.61*norm(c-edge),d)
                    width = rng.uniform(16,25) if left==anchor[4] or rng.random()<.18 else 2.+23.*rng.random()**1.8
                    if chip(pos,axis,width,4.):
                        left -= 1
                    if not left:
                        break


def sector(world,tag,sector,rows,table):
    out = File()
    package = 'SC_'+sector
    materials = table['materials']
    shale = CFG.get('shale',{}).get(tag,{})
    shapes = shale.get('shapes',{})
    slots = sorted({row['slot'] for row in rows})
    instances = layout(sector)
    for row in rows:
        backing(row)
    tint = np.array(CFG['palettes'][tag])
    grade = [*((tint/CFG['stone'])**2.05).tolist(),CFG['moss'][tag]]
    detail(tag,sector,rows,instances)

    for key in instances:
        name = key[3:]
        if key.startswith('SM_'):
            continue
        model = DATA/(key+'.glb')
        materials['M_'+key] = material('rock_face_01' if name in shapes else CFG['custom'].get(name,name),np.array(CFG['stone']))
        table['library'][key] = dict(triangles=lib[name]['triangles'],sha256=hashlib.sha256(model.read_bytes()).hexdigest())
    # Keep the original material, normals, texture coordinates and vertex
    # paint behind the stones. Only move interior, non-walkable vertices.
    mesh = next(m for m in world.doc['meshes'] if m['name']==sector)
    for part in mesh['primitives']:
        slot = world.doc['materials'][part['material']]['name']
        if slot not in slots:
            continue
        idx = world.array(part['indices']).reshape(-1,3)
        arrays = {k:world.array(v).copy() for k,v in part['attributes'].items()}
        occupied = np.zeros(len(idx),bool)
        chunks = [arrays]
        faces = []
        offset = len(arrays['POSITION'])
        for row in rows:
            if row['part'] is not part:
                continue
            start = row['start']
            region = slice(start,start+len(row['p']))
            if not shale:
                arrays['POSITION'][region] = row['backing']/100.
                continue
            occupied |= row['mask']
            chunk,triangles = shell(row,{k:v[region] for k,v in arrays.items()},shale['steps'])
            chunks.append(chunk)
            faces.append(triangles+offset)
            offset += len(chunk['POSITION'])
        arrays = {k:np.concatenate([chunk[k] for chunk in chunks]) for k in arrays}
        # The approved vertices and triangles remain identical. Only split
        # material ownership so unrelated faces keep the map's own shader.
        attrs = {k:out.array(v) for k,v in arrays.items()}
        if 'COLOR_0' not in attrs:
            attrs['COLOR_0'] = out.array(np.ones((len(arrays['POSITION']),4)))
        groups = [(slot,idx[~occupied])]
        if faces:
            groups.append(('M_SC_bed_'+slot.removeprefix('M_'),np.vstack(faces)))
        for material_name,group in groups:
            if not len(group):
                continue
            old = len(out.j['materials'])
            out.j['materials'].append(dict(name=material_name,doubleSided=True))
            out.j['meshes'][0]['primitives'].append(dict(attributes=attrs,indices=out.array(group.ravel(),True),material=old))
    path = DATA/(package+'.glb')
    out.save(path)
    count = sum(out.j['accessors'][prim['indices']]['count']//3 for prim in out.j['meshes'][0]['primitives'])
    print(package,count,'triangles',flush=True)
    table['sectors'][package] = dict(tag=tag,name=sector,slots=slots,grade=grade,instances=instances,triangles=count,
        area=sum(r['area'] for r in rows),sha256=hashlib.sha256(path.read_bytes()).hexdigest())


def generate():
    spec = dict(materials={},library={},sectors={})
    for name,chosen in CFG['pilot_walls'].items():
        if name not in CFG['active']:
            continue
        t = time.monotonic()
        tag = dict(maps())[name]
        for shape,seed in CFG.get('shale',{}).get(tag,{}).get('shapes',{}).items():
            lib[shape] = flake(shape,seed)
        world = Glb(BASE/f'{tag}Materials/{tag}Stone.glb')
        bsp,_ = dane_lib.map_bytes(name.lower(),False)
        bysector = defaultdict(list)
        brushes = CFG.get('brushes',{}).get(name,[])
        for row in patches(world,bsp,chosen,brushes):
            bysector[row['sector']].append(row)
        if sorted(r['key'] for group in bysector.values() for r in group)!=sorted(chosen+[b['id'] for b in brushes]):
            raise ValueError(f'Could not identify all surfaces in {name}')
        selected = [r for rows in bysector.values() for r in rows]
        floor_edges(bsp,selected)
        join_surfaces(selected)
        for key,rows in bysector.items():
            sector(world,tag,key,rows,spec)
        print(name,'seconds',round(time.monotonic()-t,2),flush=True)
    (DATA/'spec.json').write_text(json.dumps(spec,indent=2)+'\n')
    return spec


def placements(old,spec):
    # Editing transforms alone never requires a UE re-import. Keep verified
    # material slot names from UE and refuse a changed backing or library.
    path = DATA/'table.json'
    table = json.loads(path.read_text())
    for k in ('materials','library'):
        if old[k]!=spec[k]:
            raise ValueError(f'Changed {k}, import required')
    if {'SC_'+key.split('/')[-1] for key in table}!=set(spec['sectors']):
        raise ValueError('Different sector set, import required')
    for key,entry in table.items():
        name = 'SC_'+key.split('/')[-1]
        row = spec['sectors'][name]
        for k in ('sha256','slots'):
            if old['sectors'][name][k]!=row[k]:
                raise ValueError('Changed backing, import required')
        entry.update(instances=row['instances'],grade=row['grade'])
    path.with_suffix('.next').write_text(json.dumps(table,separators=(',',':'))+'\n')
    path.with_suffix('.next').replace(path)


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--inventory',action='store_true')
    parser.add_argument('--placements',action='store_true')
    args = parser.parse_args()
    if args.inventory:
        inventory()
    else:
        lib = json.loads((DATA/'library.json').read_text())
        previous = json.loads((DATA/'installed.json').read_text()) if args.placements else None
        new = generate()
        if args.placements:
            placements(previous,new)
