"""Incremental reindexing of existing world and relief GLBs. No re-export of materials."""
from collections import Counter, defaultdict
from pathlib import Path
import argparse
import fcntl
import json
import os
import struct
import time

import numpy as np

from disp_grid import triangles
from l00_bones import Glb, ORIGIN, metres, norm, source, unit
from maps import LEVELS
from oryginal import dane_lib

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "Private"


def grids(bsp):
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
    strings = bytes(lump(43))
    names = [strings[i:].split(b'\0')[0].decode('latin1').lower() for i, in struct.iter_unpack('<i',lump(44))]
    tex = [names[i] for i, in struct.iter_unpack('<12xi16x',lump(2))]
    info = list(struct.iter_unpack('<88xii',lump(6)))
    first, count = struct.unpack_from('<ii', lump(14), 44)
    for i in range(first, first + count):
        plane, _, at, corners, tid, di = struct.unpack_from('<HBxihhh', faces, 56 * i)
        if di < 0 or corners != 4:
            continue
        x, y, z, v, t, power = struct.unpack_from('<3f3i', disps, 176 * di)
        p = ring[at:at+4].astype(float)
        rot = norm(p - [x, y, z]).argmin()
        p = np.roll(p, -rot, axis=0)
        n = (1 << power) + 1
        a, c = np.indices((n,n)).reshape(2,-1,1)/(n-1)
        grid = (1-c) * ((1-a)*p[0] + a*p[1]) + c * ((1-a)*p[3] + a*p[2])
        dv = offsets[v:v+n*n]
        grid += dv[:, :3] * dv[:, 3:4]
        flags, mat = info[tid]
        name = tex[mat]
        visible = not (flags & 0x86 or name.startswith(('tools/','effects/','decals/','sprites/')))
        yield di, n, grid, planes[plane], tags[t:t+2*(n-1)**2], name, visible, int(rot)


def cells(n):
    i = np.arange(n*n).reshape(n,n)[:-1,:-1].ravel()
    return i[:,None] + [0,1,n,n+1]


def verify(level, data, actual=None):
    # Compare flag 2 (walkable) against the order of the raw ddisptri_t.
    # Measure vertical gap at the common XY of the two diagonals, not a 3D
    # distance between unrelated midpoints of a horizontally skewed cell.
    bad = [0,0,0]
    count = 0
    before, after = [], []
    largest = []
    rotations = Counter()
    for di,n,p,normal,tags,name,visible,rot in data:
        rotations[rot] += 1
        ids = cells(n)
        odd = ids[:,0]%2==1
        fixed = ids[:,[0,3,2,0,1,3]].reshape(-1,3)
        f = triangles(n)
        inverse = np.where(odd.repeat(2)[:,None],fixed,ids[:,[0,1,2,1,3,2]].reshape(-1,3))
        for k,face in enumerate((fixed,inverse,f)):
            a,b,c = p[face].transpose(1,0,2)
            v = np.cross(b-a,c-a)
            z = unit(v)[:,2] * np.sign(v.sum(0) @ normal)
            bad[k] += int(np.count_nonzero((z>.7) != (tags & 2 != 0)))
        count += len(f)
        if not visible or 'nocoll' in name:
            continue
        use = odd & (tags.reshape(-1,2)&2!=0).all(1)
        if not use.any():
            continue
        q = ids[use]
        a,b,c,d = p[q].transpose(1,0,2)
        def cross(x,y):
            return x[:,0]*y[:,1]-x[:,1]*y[:,0]
        with np.errstate(divide='ignore',invalid='ignore'):
            u = cross(b-a,c-b)/cross(d-a,c-b)
            v = cross(b-a,d-a)/cross(d-a,c-b)
        good = (u>0)&(u<1)&(v>0)&(v<1)
        if not good.any():
            continue
        point = b[good]+v[good,None]*(c-b)[good]
        old = a[good]+u[good,None]*(d-a)[good]
        gl = source(metres(p-ORIGIN).astype('f')) + ORIGIN
        _,bb,cc,_ = gl[q[good]].transpose(1,0,2)
        new = bb+v[good,None]*(cc-bb)
        err = abs(old[:,2]-point[:,2])*2.54
        if actual is not None:
            xyz = metres(p-ORIGIN).astype('f')[q[good]][:,:,[0,2,1]]*100
            try:
                ue = np.stack([actual[k.tobytes()] for k in xyz])
            except KeyError:
                raise ValueError(f'{level.name} {di} no LOD0 sample') from None
            err,gap = z_error(ue,point)
            if not np.isfinite(gap).all() or not np.isfinite(err).all():
                raise ValueError(f'{level.name} {di} collapsed XY')
            after.extend(gap)
        else:
            after.extend(norm(new-point)*2.54)
        before.extend(err)
        i = err.argmax()
        largest.append((float(err[i]),di,name,point[i].tolist(),q[good][i].tolist(),float(old[i,2])))
    def stats(x):
        return np.percentile(x,[50,95,100]).tolist() if len(x) else [0]*3
    return dict(name=level.name,grids=len(data),turns=dict(rotations),faces=count,mismatch=bad,
                samples=len(before),before=stats(before),after=stats(after),worst=max(largest,default=None))


def load(level):
    return list(grids((dane_lib.GAME / level.bsp).read_bytes()))


def key_xyz(p):
    # Same float32 positions across GLB variants, including duplicated wedges.
    return np.ascontiguousarray(p + np.float32(0), dtype='f').view('V12').reshape(p.shape[:-1])


class World:
    """Identify quads by the three corners of BOTH original triangles. This
    remains valid when facades split the vertex table along material seams."""
    def __init__(self, data):
        self.lookup = {}
        self.owner = []
        self.xyz, self.normal = [], []
        for di,n,p,normal,tags,name,visible,rot in data:
            if not visible:
                continue
            q = cells(n)
            q = q[q[:,0] % 2 == 1]
            pos = metres(p-ORIGIN).astype('f')
            f = triangles(n)
            a,b,c = pos[f].transpose(1,0,2)
            v = np.cross(b-a,c-a)
            vs = np.zeros_like(pos)
            for k in f.T:
                np.add.at(vs,k,v)
            vs = unit(vs)
            # Collinear corners can make one of the exported triangles absent.
            self.xyz.append(pos[q])
            self.normal.append(vs[q])
            self.owner.extend([di]*len(q))
        self.xyz = np.concatenate(self.xyz) if self.xyz else np.empty((0,4,3),'f')
        self.normal = np.concatenate(self.normal) if self.normal else self.xyz.copy()
        self.keys,ids = np.unique(key_xyz(self.xyz),return_inverse=True)
        for i,(a,b,c,d) in enumerate(ids.reshape(-1,4).tolist()):
            for k,face in enumerate(((a,b,d),(a,d,c),(a,b,c),(b,d,c))):
                self.lookup.setdefault(tuple(sorted(face)),[]).append((i,k))
        self.sectors = defaultdict(set)
        self.names = defaultdict(set)
        self.by_material = defaultdict(set)
        self.seen = set()
        self.claimed = set()
        self.changed = Counter()
        self.done = Counter()
        self.skipped = []
        self.jobs = []

    def match(self, g, part, sector, kind):
        attrs = part['attributes']
        p = g.array(attrs['POSITION'])
        if not len(self.keys):
            return []
        idx = g.array(part['indices']).reshape(-1,3)
        keys = key_xyz(p)
        ids = np.minimum(np.searchsorted(self.keys,keys),len(self.keys)-1)
        have = self.keys[ids]==keys
        rows = np.flatnonzero(have[idx].all(1))
        found = defaultdict(lambda: defaultdict(list))
        for row, face in zip(rows, np.sort(ids[idx[rows]],1).tolist()):
            for which,k in self.lookup.get(tuple(face),()):
                if kind!='Materials' and which not in self.sectors[sector]:
                    continue
                found[which][k].append(row)
        changed = []
        used = set()
        normals = g.array(attrs['NORMAL'])
        for which,pair in found.items():
            if kind=='Materials' and which in self.claimed:
                continue
            # Some maps contain coincident copies of the same patch. Pair
            # each copy exactly once, in the order of its primitive indices.
            for offset in (0, 2):
                rows = [next((r for r in pair[k] if r not in used), None)
                        for k in (offset, offset + 1)]
                if None not in rows:
                    break
            else:
                continue
            complete = offset == 0
            used.update(rows)
            xyz = self.xyz[which]
            if len(np.unique(key_xyz(xyz)))!=4:
                self.skipped.append((sector,which,'degenerate'))
                continue
            self.seen.add(which)
            if kind=='Materials':
                self.claimed.add(which)
                self.by_material[sector,g.doc['materials'][part['material']]['name']].add(which)
                self.sectors[sector].add(which)
                self.names[sector].add(g.doc['materials'][part['material']]['name'])
            if not complete:
                self.done[kind] += 1
                continue
            old = idx[rows].copy()
            verts = {k.tobytes():int(i) for k,i in zip(keys[old].ravel(),old.ravel())}
            a,b,c,d = [verts[k.tobytes()] for k in key_xyz(xyz)]
            new = old.copy()
            new[0,old[0]==d] = c
            new[1,old[1]==a] = b
            a1,b1,c1 = p[new].transpose(1,0,2)
            if (norm(np.cross(b1-a1,c1-a1))<1.e-8).any():
                self.skipped.append((sector,which,'collapsed in Source'))
                continue
            idx[rows] = new
            nn = self.normal[which]
            if np.sum(normals[[a,b,c,d]]*nn)<0:
                nn = -nn
            for k in np.unique(old):
                normals[k] = nn[np.argmax((xyz==p[k]).all(1))]
            changed.append(np.concatenate([xyz[:,[0,2,1]]*100, nn[:,[0,2,1]]]))
        return changed

    def patch(self,path,kind,out):
        if path.parent.is_symlink() or path.is_symlink():
            raise ValueError(f'Not a private copy: {path}')
        g = Glb(path)
        g.bin = bytearray(g.bin)
        dirty = False
        for mesh in g.doc['meshes']:
            sector = 'L00Stone' if mesh['name']=='Sector000' else mesh['name']
            batch, sculpted = [], []
            for part in mesh['primitives']:
                if kind!='Materials' and g.doc['materials'][part['material']]['name'] not in self.names[sector]:
                    continue
                self.seen.clear()
                batch.extend(self.match(g,part,sector,kind))
                if kind!='Materials':
                    material = g.doc['materials'][part['material']]['name']
                    residual = self.by_material[sector,material]-self.seen
                    if residual:
                        sculpted.extend(retarget(g,part,self.xyz[sorted(residual)],6.))
            if sculpted:
                package = path.parent.name
                if not (ROOT/'Unreal/Content'/package/(sector+'.uasset')).exists():
                    raise ValueError(f'No relief {package}/{sector}')
                data = np.concatenate(sculpted)
                self.jobs.append(job(out,package,sector,3,data))
                self.changed[kind+'Vertices'] += len(data)
                dirty = True
            if batch:
                package = path.parent.name
                if kind=='Materials':
                    package += f'/{path.stem}/{path.stem}/StaticMeshes'
                if not (ROOT/'Unreal/Content'/package/(sector+'.uasset')).exists():
                    raise ValueError(f'No UE asset for {package}/{sector}')
                self.jobs.append(job(out,package,sector,1,np.asarray(batch)))
                self.changed[kind] += len(batch)
                dirty = True
        if dirty:
            # Preserve offsets, UVs, colors and the embedded texture bytes.
            with path.open('r+b') as f:
                f.seek(-len(g.bin),2)
                f.write(g.bin)


def job(out,package,name,mode,data):
    name_in = package.split('/')[0]+'_'+name+('_relief' if mode==3 else '')+'.bin'
    (out/name_in).write_bytes(struct.pack('<ii',mode,len(data))+np.asarray(data,'<f4').tobytes())
    return dict(asset='/Game/'+package+'/'+name,mode=mode,count=len(data),file=name_in)


def world(level, data, out):
    tag = level.tag
    w = World(data)
    w.patch(BASE/f'{tag}Materials/{tag}Stone.glb','Materials',out)
    for sector in w.sectors:
        for kind in ('Walls','Facades','Refine'):
            path = BASE/f'{tag}{kind}/{sector}.glb'
            if path.exists():
                w.patch(path,kind,out)
    if tag=='L00':
        bone_floors(w,out)
    matched = set().union(*w.sectors.values())
    missing = Counter(w.owner[i] for i in set(range(len(w.xyz)))-matched)
    report = dict(quads=len(w.xyz),covered=len(matched),missing=missing,skipped=w.skipped,
                  changed=w.changed,current=w.done,assets=len(w.jobs))
    (out/'world.json').write_text(json.dumps(report,indent=1))
    print(level.name, 'world', str(report)[:420], flush=True)
    return w.jobs



def follow(points, quads, tolerance):
    """Transfer local relief along the dominant axis of each coarse quad.
    Keep the signed distance to the old face. The correction goes to zero
    at the boundary, including every existing shared corner."""
    done = np.full(len(points),tolerance)
    delta = np.zeros_like(points)
    order = points[:,0].argsort()
    x = points[order,0]
    for q in quads:
        d = np.cross(q[3]-q[0],q[2]-q[1])
        axis = int(np.argmax(abs(d)))
        if abs(d[axis])<1.e-6:
            continue
        uvz = [(axis+1)%3,(axis+2)%3,axis]
        lo,hi = q.min(0),q.max(0)
        lo[axis] -= tolerance
        hi[axis] += tolerance
        a,b = np.searchsorted(x,[lo[0]-1.e-5,hi[0]+1.e-5])
        ids = order[a:b]
        mask = (points[ids,1]>=lo[1]) & (points[ids,1]<=hi[1]) & (points[ids,2]>=lo[2]) & (points[ids,2]<=hi[2])
        ids = ids[mask]
        if not len(ids):
            continue
        p = points[ids][:,uvz]
        r = q[:,uvz]
        z1 = height(p,r[[0,1,3]])[0]
        z2 = height(p,r[[0,3,2]])[0]
        z3 = height(p,r[[0,1,2]])[0]
        z4 = height(p,r[[1,3,2]])[0]
        old = np.where(np.isfinite(z1),z1,z2)
        new = np.where(np.isfinite(z3),z3,z4)
        dist = abs(old-p[:,2])
        use = (dist<done[ids]) & np.isfinite(new)
        sel = ids[use]
        done[sel] = dist[use]
        delta[sel] = 0
        delta[sel,axis] = (new-old)[use]
    return delta


def retarget(g,part,quads,tolerance):
    if not len(quads):
        return []
    p = g.array(part['attributes']['POSITION'])
    normal = g.array(part['attributes']['NORMAL'])
    faces = g.array(part['indices']).reshape(-1,3)
    change = follow(source(p),source(quads),tolerance)
    move = norm(change)>.003
    if not move.any():
        return []
    old = p[move].copy()
    p[move] += metres(change[move])
    # Recompute the area-weighted normals only on adjusted relief samples.
    nearby = faces[move[faces].any(1)]
    a,b,c = p[nearby].transpose(1,0,2)
    cross = np.cross(b-a,c-a)
    nn = np.zeros_like(normal)
    for k in nearby.T:
        np.add.at(nn,k,cross)
    good = move & (norm(nn)>1.e-12)
    n = unit(nn[good])
    n[(normal[good]*n).sum(1)<0] *= -1
    normal[good] = n
    return [np.c_[old[:,[0,2,1]]*100,p[move][:,[0,2,1]]*100,normal[move][:,[0,2,1]]]]


def bone_floors(w,out):
    import l00_bones
    materials = {'M_'+name for name in l00_bones.TERRAIN}|{l00_bones.PILE}
    ids = set().union(*(v for (sector,material),v in w.by_material.items() if material in materials))
    if not ids:
        return
    q = w.xyz[sorted(ids)]
    for tag in ('L00Bones','L00Bones2'):
        folder = BASE/tag
        if not (folder/'Meshes.glb').exists():
            continue
        if folder.is_symlink():
            raise ValueError(folder)
        w.patch(folder/'Meshes.glb',tag,out)
        loose = folder/'loose.json'
        doc = json.loads(loose.read_text())
        rows = [r for group in doc.values() for r in group]
        cm = np.array([2.54,-2.54,2.54])
        points = np.array([r[:3] for r in rows])/cm
        change = follow(points,source(q),6.)
        moved = np.flatnonzero(norm(change)>.003)
        for i in moved:
            rows[i][:3] = ((points[i]+change[i])*cm).round(3).tolist()
        if len(moved):
            loose.write_text(json.dumps(doc))
        print(tag,'loose',len(moved),'of',len(points),flush=True)


def height(pos, face):
    a,b,c = face
    e, f = b-a, c-a
    n = np.cross(e, f)
    if abs(n[2]) < 1e-8:
        return np.full(len(pos), np.nan), np.zeros(3)
    v = pos - a
    x = (v[:,0]*f[1]-v[:,1]*f[0])/n[2]
    y = (v[:,1]*e[0]-v[:,0]*e[1])/n[2]
    valid = (x>=-1.e-6)&(y>=-1.e-6)&(x+y<=1.000001)
    return np.where(valid,a[2]+x*e[2]+y*f[2],np.nan),unit(n)*np.sign(n[2])



def keep_roots(level,path,buf,old_z):
    """Apply the same per-layer slope limit as veg.run only to moved roots."""
    import veg
    table = path.parent/'meta.json'
    stats = path.parent/'report.json'
    if table.is_symlink() or stats.is_symlink():
        raise ValueError(path)
    meta = json.loads(table.read_text())
    layers = veg.merge(veg.CONFIG,veg.CONFIG['maps'].get(level.name,{}))['layers']
    magic,n,count = struct.unpack_from('<4sII',buf)
    data = np.frombuffer(buf,'<f4',offset=12+8*n).reshape(count,12)
    if n!=len(meta['kinds']) or len(old_z)!=count:
        raise ValueError(path)
    moved = data[:,2]!=old_z
    keep = np.ones(count,bool)
    counts, totals, removed = {},Counter(),Counter()
    header = bytearray()
    at = 0
    for i,kind in enumerate(meta['kinds']):
        layer = kind.split('_')[0]
        if layer in ('green','dry'):
            layer = 'tuft'
        start,size = struct.unpack_from('<II',buf,12+8*i)
        select = slice(start,start+size)
        too_steep = norm(data[select,5:7])**2 > 1-layers[layer]['slope']**2
        keep[select] = ~(moved[select]&too_steep)
        k = int(keep[select].sum())
        counts[kind] = k
        totals[layer] += k
        removed[layer] += size-k
        header.extend(struct.pack('<II',at,k))
        at += k
    if at!=count:
        meta['count'] = at
        table.write_text(json.dumps(meta,indent=1)+'\n')
        rows = data[keep]
        report = json.loads(stats.read_text())
        for layer in report.get('layers',{}):
            report['layers'][layer] = totals[layer]
            if removed[layer]:
                why = report['why'][layer]
                why['stromo'] = why.get('stromo',0)+removed[layer]
        cell = np.floor((rows[:,:2]*[1,-1]+ORIGIN[:2]*2.54)/100)
        _,nums = np.unique(cell,axis=0,return_counts=True)
        p10,p50,p90 = np.percentile(nums,[10,50,90]) if len(nums) else (0,0,0)
        report.update(count=at,kinds=counts,per_m2=dict(cells=len(nums),median=p50,p10=p10,p90=p90))
        stats.write_text(json.dumps(report,indent=1,ensure_ascii=False)+'\n')
        buf = struct.pack('<4sII',magic,n,at)+header+rows.tobytes()
    if moved.any():
        path.write_bytes(buf)
    gap = abs(data[keep,2]-old_z[keep])
    return dict(moved=int((gap>0).sum()),removed=count-at,max_cm=float(gap.max(initial=0.)))


def vegetation(level,data):
    # Re-seat existing roots. Keep XY, rank, random seed, lighting and kinds.
    path = BASE/(level.tag+'Veg')/'veg.bin'
    if not path.exists():
        return {}
    if path.parent.is_symlink() or path.is_symlink():
        raise ValueError(path)
    buf = bytearray(path.read_bytes())
    magic, kinds, count = struct.unpack_from('<4sII',buf)
    if magic!=b'VG01':
        raise ValueError(path)
    records = np.frombuffer(buf,'<f4',offset=12+8*kinds).reshape(count,12)
    if count==0:
        return dict(total=0, contacts=0, moved=0, max_cm=0.)
    pos = records[:,:3]/np.array([2.54,-2.54,2.54])+ORIGIN
    order = np.argsort(pos[:,0])
    x = pos[order,0]
    done = np.zeros(count,bool)
    old_z = records[:,2].copy()
    for di,n,p,normal,tags,name,visible,rot in data:
        if not visible:
            continue
        quads = cells(n)
        faces = triangles(n).reshape(-1,2,3)
        for k in np.flatnonzero(quads[:,0]%2):
            q = p[quads[k]]
            lo,hi = q.min(0)-.002,q.max(0)+.002
            start,end = np.searchsorted(x,[lo[0],hi[0]])
            ids = order[start:end]
            ids = ids[(~done[ids]) & (pos[ids,1]>=lo[1]) & (pos[ids,1]<=hi[1])
                      & (pos[ids,2]>=lo[2]) & (pos[ids,2]<=hi[2])]
            if not len(ids):
                continue
            on = np.zeros(len(ids),bool)
            for tri in (q[[0,1,3]],q[[0,3,2]]):
                z, _ = height(pos[ids],tri)
                on |= abs(z-pos[ids,2])<.003
            ids = ids[on]
            if not len(ids):
                continue
            for tri in p[faces[k]]:
                z, normal_new = height(pos[ids],tri)
                valid = (~done[ids]) & np.isfinite(z)
                select = ids[valid]
                if not len(select):
                    continue
                done[select] = True
                delta = (z[valid]-pos[select,2])*2.54
                select = select[abs(delta)>.001]
                if not len(select):
                    continue
                records[select,2] = (z[valid][abs(delta)>.001]-ORIGIN[2])*2.54
                records[select,5:7] = normal_new[:2]*[1,-1]
    return dict(total=count,contacts=int(done.sum()),**keep_roots(level,path,buf,old_z))


def project_groups(level):
    import mesh
    import l00_extras as x
    import l01_decals as dec
    import entlump
    os.environ["RB_MAP"] = level.name.lower()
    entlump.override.cache_clear()
    mesh.b = (dane_lib.GAME/level.bsp).read_bytes()
    mesh._pakcache,mesh._loosefiles = (None,{}),None
    mesh._readmatcache,mesh._problems = {},{}
    mesh._vmtcache,mesh._paircache,mesh._vtfcache = {},{},{}
    bsp = x.Bsp()
    groups, rows = {}, []
    if level.tag=='L00':
        x.overlays(bsp,groups,rows)
        x.decals(bsp,groups,rows)
        return groups,rows
    entities = x.entities()
    faces,owner = dec.brush_owners(bsp,entities)
    dec.overlays(x,bsp,groups,rows,faces,owner)
    times = dec.outputs()
    # Broad phase only. Keep the original iteration order, per-face clip,
    # nearest plane, visibility at Activate and placement on moving brushes.
    ids = np.array([f for f in faces if dec.drawable(bsp,f)],int)
    lo,hi = [],[]
    for f in ids:
        start,num = bsp.faces[f][2:4]
        p = bsp.surf[start:start+num]+faces[f][1]
        lo.append(p.min(0))
        hi.append(p.max(0))
    lo,hi = np.array(lo),np.array(hi)
    for i,e in enumerate(entities):
        if e.get('classname')!='infodecal':
            continue
        name = e.get('texture','').replace('\\','/').lower()
        origin = np.array([float(v) for v in e['origin'].split()])
        group = e.get('targetname','')
        gone = {m for m,v in owner.items() if not dec.standing(v,group,times)} if group else set()
        distance = np.maximum(lo-origin,origin-hi).max(1)
        nearby = {f:faces[f] for f in ids[distance<=32.] if faces[f][0] not in gone}
        best = dec.nearest(bsp,nearby,origin)
        if not best or best[0]>2*dec.NEAR:
            continue
        row = dict(kind='decal', id=i, triangles=0)
        rows.append(row)
        params = mesh._vmt_params(name) or {}
        image,_ = mesh._tex(params.get('$basetexture') or name)
        if not image:
            continue
        reach = norm(np.array(image.size)*float(params.get('$decalscale') or 1)/2)+81.
        world = [f for f in ids[distance<=reach] if faces[f][0]==0]
        dec.decal_on(x,bsp,entities,groups,row,faces,owner,world,name,origin,group,best)
    return groups,rows


def changed_decal(old,new):
    # Reject mere triangle reordering (lump 48 vs the old exporter).
    def canonical(g):
        p = g.array(0)
        uv = g.array(2)
        faces = g.array(3).reshape(-1,3)
        v = np.c_[p,uv][faces]
        return np.sort(np.ascontiguousarray(v+np.float32(0)).reshape(-1,15).view('V60').ravel())
    return not np.array_equal(canonical(old),canonical(new))


class Part:
    def __init__(self,g,item):
        self.g = g
        self.ids = [item['attributes'][key] for key in ('POSITION','NORMAL','TEXCOORD_0')]+[item['indices']]

    def array(self,k):
        return self.g.array(self.ids[k])


def decals(level,out):
    from glb import File
    import mesh
    is_l00 = level.tag=='L00'
    stem = 'Extras' if is_l00 else 'Decals'
    folder = BASE/(level.tag+stem)
    path = folder/(stem+'.glb')
    meta = folder/(stem.lower()+'.json')
    if not path.exists():
        return []
    if folder.is_symlink() or path.is_symlink() or meta.is_symlink():
        raise ValueError(path)
    groups,rows = project_groups(level)
    doc = json.loads(meta.read_text())
    g = Glb(path)
    old_parts = {m['name']:Part(g,m['primitives'][0]) for m in g.doc['meshes'] if m['name'].startswith('Decal_')}
    changed, jobs = {},[]
    slot = {s['mesh']:s.get('on') for s in doc.get('slots',[])}
    for part in doc['parts']:
        name = part['mesh']
        if not name.startswith('Decal_'):
            continue
        key = part['source'] if is_l00 else (part['source'],part['order'],part.get('late',''),slot.get(name))
        surface = groups.get(key)
        if not surface or not surface.tri:
            print(level.name, 'unmatched decal',key,flush=True)
            continue
        f = File()
        f.part(mesh.gl(np.array(surface.pos)),surface.uv,surface.tri,0)
        layer = Glb.__new__(Glb)
        layer.doc,layer.bin = f.j,f.bin
        new = Part(layer,f.j['meshes'][0]['primitives'][0])
        old = old_parts[name]
        if not changed_decal(old,new):
            continue
        for a,b in zip(old.ids,new.ids):
            view = g.doc['accessors'][a]['bufferView']
            changed[view] = layer.array(b).tobytes()
            g.doc['accessors'][a] = dict(f.j['accessors'][b],bufferView=view)
        if 'triangles' in part:
            part['triangles'] = len(surface.tri)
        vertices = np.c_[new.array(0)[:,[0,2,1]]*100,new.array(1)[:,[0,2,1]],new.array(2)]
        data = vertices[new.array(3).ravel()]
        package = folder.name+'/'+stem+'/StaticMeshes'
        if not (ROOT/'Unreal/Content'/package/(name+'.uasset')).exists():
            raise ValueError(f'No UE decal {package}/{name}')
        jobs.append(job(out,package,name,2,data))
    if is_l00 and jobs:
        # The L00 wall pass clips a subset of Extras onto its own sculpted
        # stones. Keep that tessellation and reseat only displaced samples.
        wall = BASE/'L00Walls'/'Decals.glb'
        if wall.exists():
            jobs.extend(wall_decals(level,wall,out,{j['asset'].split('/')[-1] for j in jobs}))
    if changed:
        dst = File()
        dst.keep_names = True
        dst.j.update(g.doc)
        dst.j['bufferViews'] = []
        for i,v in enumerate(g.doc['bufferViews']):
            start = v.get('byteOffset',0)
            dst.blob(changed.get(i,g.bin[start:start+v['byteLength']]))
        dst.save(path)
        counts = {(r['kind'],r['id']):r['triangles'] for r in rows}
        for r in doc['rows']:
            if 'id' in r and (r['kind'],r['id']) in counts:
                r['triangles'] = counts[r['kind'],r['id']]
        if doc!=json.loads(meta.read_text()):
            meta.write_text(json.dumps(doc,ensure_ascii=False,indent=1))
    print(level.name,'decals',len(jobs),'of',len(old_parts),flush=True)
    return jobs


def wall_decals(level,path,out,selected):
    if path.parent.is_symlink() or path.is_symlink():
        raise ValueError(path)
    g = Glb(path)
    g.bin = bytearray(g.bin)
    w = World(load(level))
    lo,hi = w.xyz.min(1),w.xyz.max(1)
    jobs = []
    for m in g.doc['meshes']:
        if m['name'] not in selected:
            continue
        moved = []
        for part in m['primitives']:
            p = g.array(part['attributes']['POSITION'])
            inside = ((lo<p.max(0)+.16)&(hi>p.min(0)-.16)).all(1)
            moved.extend(retarget(g,part,w.xyz[inside],6.))
        if moved:
            jobs.append(job(out,path.parent.name,m['name'],3,np.concatenate(moved)))
    if jobs:
        with path.open('r+b') as f:
            f.seek(-len(g.bin),2)
            f.write(g.bin)
    return jobs


def ue_vertices(out,raw_grids):
    """Match the actual, editor-verified LOD0 positions to the source quads."""
    lookup = {}
    copies = Counter()
    for j in json.loads((out/'world-jobs.json').read_text()):
        if 'Materials/' not in j['asset']:
            continue
        data = np.fromfile(out/j['file'],'<f4',offset=8).reshape(-1,8,3)[:,:4]
        ue = np.fromfile(out/(j['file']+'.ue'),'<f4').reshape(-1,4,3)
        if len(ue)!=len(data) or np.max(abs(ue-data))>.0151:
            raise ValueError(j['asset'])
        for q,p in zip(data,ue):
            lookup[q.tobytes()] = p/[2.54,-2.54,2.54]+ORIGIN
            copies[q.tobytes()] += 1
    # Compare multiplicities as well. A duplicated grid may live in two
    # different primitives with exactly the same four positions.
    expected = Counter()
    for di,n,p,normal,tags,name,visible,rot in raw_grids:
        if visible:
            q = cells(n)
            xyz = metres(p-ORIGIN).astype('f')[q[q[:,0]%2==1]][:,:,[0,2,1]]*100
            expected.update(k.tobytes() for k in xyz)
    if expected!=copies:
        raise ValueError(f'{out.name} LOD0 count missing={sum((expected-copies).values())} extra={sum((copies-expected).values())}')
    return lookup


def z_error(q,pos):
    # Vertical comparison at the same XY. Choose the containing triangle
    # after float32 rounding moved the diagonal by a fraction of a millimetre.
    def side(index):
        a,b,c = q[:,index].transpose(1,0,2)
        n = np.cross(b-a,c-a)
        n /= np.where(abs(n[:,2:3])>1.e-12,n[:,2:3],np.nan)
        return abs(((pos-a)*n).sum(1))*2.54
    def select(i,j,k):
        line = q[:,j,:2]-q[:,i,:2]
        def orient(v):
            d = v[:,:2]-q[:,i,:2]
            return d[:,0]*line[:,1]-d[:,1]*line[:,0]
        return orient(pos)*orient(q[:,k])>=0
    return (np.where(select(0,3,1),side((0,1,3)),side((0,3,2))),
            np.where(select(1,2,0),side((0,1,2)),side((1,3,2))))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('work',type=Path)
    parser.add_argument('maps',nargs='+')
    parser.add_argument('--step',choices=['mesh','world','depend','stats','audit'],default='mesh')
    args = parser.parse_args()
    levels = {x.name:x for x in LEVELS}
    names = list(levels) if args.maps==['all'] else [s.upper() for s in args.maps]
    if not (dane_lib.HOST/'.ashen-l00-sandbox').is_file():
        raise ValueError('RB_HOST must be an existing marked sandbox')
    for name in names:
        start = time.monotonic()
        level = levels[name]
        out = args.work/name
        out.mkdir(parents=True,exist_ok=True)
        data = load(level)
        if args.step in ('stats','audit'):
            result = verify(level,data,ue_vertices(out,data) if args.step=='audit' else None)
            (out/(args.step+'.json')).write_text(json.dumps(result,indent=1))
            print(name,result['samples'],result['before'],result['after'],flush=True)
            continue
        manifest = out/'world-jobs.json'
        if not manifest.exists() and args.step!='depend':
            jobs = world(level,data,out)
            manifest.write_text(json.dumps(jobs,indent=1))
        jobs = json.loads(manifest.read_text())
        if args.step in ('mesh','depend'):
            v = out/'veg.json'
            if not v.exists():
                result = vegetation(level,data)
                v.write_text(json.dumps(result,indent=1))
                print(name,'veg',result,flush=True)
            t = out/'trees.done'
            if not t.exists() and (BASE/'Trees'/(level.tag+'.bin')).exists():
                if (BASE/'Trees').is_symlink():
                    raise ValueError('Need a private Trees directory')
                import trees
                # trees.maps merges one shared feet.json from both CPU queues.
                with (args.work/'trees.lock').open('a') as lock:
                    fcntl.flock(lock,fcntl.LOCK_EX)
                    trees.maps([name])
                t.touch()
            beam_path = BASE/(level.tag+'Beams')/'beams.json'
            if beam_path.exists() and not (out/'beams.json').exists():
                import beams
                report = beams.build(name.lower(),out,json.loads(beams.CONFIG.read_text()),
                                     json.loads(beams.PATTERNS.read_text()))
                computed = (out/beam_path.parent.name/beam_path.name).read_bytes()
                if json.loads(computed)!=json.loads(beam_path.read_bytes()):
                    if beam_path.parent.is_symlink() or beam_path.is_symlink():
                        raise ValueError(beam_path)
                    beam_path.write_bytes(computed)
                (out/'beams.json').write_text(json.dumps(report,indent=1))
            dep = out/'decal-jobs.json'
            if not dep.exists():
                dep.write_text(json.dumps(decals(level,out),indent=1))
            jobs.extend(json.loads(dep.read_text()))
        (out/'jobs.json').write_text(json.dumps(jobs,indent=1))
        print(name,len(jobs),'jobs',round(time.monotonic()-start,1),'s',flush=True)


if __name__=='__main__':
    main()
