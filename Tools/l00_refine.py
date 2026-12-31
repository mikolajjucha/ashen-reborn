"""Refine independent L00 BSP sectors from the local exact-material GLB."""
import argparse
import os
import struct
from functools import lru_cache
import io
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

from glb import File

BASE = Path(__file__).resolve().parents[1] / 'Private'
OUT = BASE / 'L00Refine'
UNIT = .0254


def length(v):
    return np.linalg.norm(v, axis=-1)


def unit(v):
    return v / np.maximum(length(v)[..., None], 1e-12)


def cross(p, faces):
    a, b, c = p[faces].transpose(1, 0, 2)
    return np.cross(b-a, c-a)


class World:
    def __init__(self, path=BASE / 'L00Materials/L00Stone.glb'):
        with path.open('rb') as f:
            size = int.from_bytes(f.read(20)[12:16], 'little')
            self.doc = json.loads(f.read(size))
            f.read(8)
            self.bin = f.read()

    def view(self, i):
        v = self.doc['bufferViews'][i]
        start = v['byteOffset']
        return memoryview(self.bin)[start:start+v['byteLength']]

    def array(self, i):
        a = self.doc['accessors'][i]
        dtype = {5126: '<f4', 5125: '<u4'}[a['componentType']]
        return np.frombuffer(self.view(a['bufferView']), dtype).reshape(a['count'], -1)

    def image(self, texture):
        i = self.doc['textures'][texture['index']]['source']
        return Image.open(io.BytesIO(self.view(self.doc['images'][i]['bufferView'])))

    @lru_cache(maxsize=6)
    def height(self, index):
        mat = self.doc['materials'][index]
        image = self.image(mat['pbrMetallicRoughness']['baseColorTexture']).convert('L')
        image.thumbnail((1024, 1024))
        light = np.asarray(image, float) - np.asarray(image.filter(ImageFilter.GaussianBlur(12)), float)
        h = .32 * np.tanh(light / 24)
        if 'normalTexture' in mat:
            normal = self.image(mat['normalTexture']).convert('RGB')
            if max(normal.size) > 16:
                n = np.asarray(normal.resize(image.size), float) / 127.5 - 1
                # glTF +Y points up, image rows down. Periodic screened Poisson
                # integration suppresses drift from baked lighting and UV tiling.
                gradient = (-n[..., 0] + 1j*n[..., 1]) / np.maximum(n[..., 2], .35)
                x = 2*np.pi*np.fft.rfftfreq(image.width)[None, :]
                y = 2*np.pi*np.fft.fftfreq(image.height)[:, None]
                div = x*np.fft.rfft2(gradient.real) + y*np.fft.rfft2(gradient.imag)
                z = np.fft.irfft2(-1j*div / (x*x+y*y+.035**2), s=h.shape)
                h += .68*np.tanh(z / max(.55, 1.6*z.std()))
        return h.astype('f')

    def relief(self, index, uv):
        h = self.height(index)
        u, v = (uv * h.shape[::-1] - .5).T
        x, y = np.floor(u).astype(int), np.floor(v).astype(int)
        a, b = u-x, v-y
        def at(i, j):
            return h[(y+j) % len(h), (x+i) % h.shape[1]]
        return (1-b)*((1-a)*at(0,0)+a*at(1,0)) + b*((1-a)*at(0,1)+a*at(1,1))


def edge_distance(points, corners):
    """Point to segment distances, using a sorted x range for broad phase."""
    order = np.argsort(points[:,0])
    x = points[order,0]
    dist = np.full(len(points), 32.)
    for lo,hi,*_ in corners:
        start,end = np.searchsorted(x,[lo[0]-16,hi[0]+16])
        idx = order[start:end]
        idx = idx[((points[idx]>=np.minimum(lo,hi)-16)&
                   (points[idx]<=np.maximum(lo,hi)+16)).all(1)]
        line = hi-lo
        offset = points[idx]-lo
        t = np.clip(offset@line/(line@line),0,1)
        dist[idx] = np.minimum(dist[idx],length(offset-t[:,None]*line))
    return dist


def subdivide(vertices, faces, spacing, corridor, corners):
    """Split by edge length only. Both sides of a UV seam make the same choice."""
    n = len(vertices)
    distance = edge_distance(vertices[:,:3],corners)
    while True:
        edges = np.stack((faces, faces[:, [1,2,0]]), axis=2)
        p, q = vertices[edges, :3].transpose(2, 0, 1, 3)
        limit = spacing
        if corridor:
            # Distances in GLB axes, local Source units. Preserve close relief
            # while keeping remote rooms in these same two sectors lightweight.
            center = np.array([-1500-1408, 270+416, 4550+320])
            r = np.abs((p+q)*.5-center)
            r[...,2] = np.maximum(0, r[...,2]-160)
            r[...,1] = np.maximum(0, r[...,1]-90)
            limit = spacing * np.clip(length(r)/190, .44, 4)
        elif corners:
            # The closest edge endpoint decides on both sides of a UV seam.
            near = distance[edges].min(2)
            limit = np.minimum(spacing, 2.45 + .85*near)
        mask = length(q-p) > limit
        if not mask.any():
            return vertices, faces
        e = np.sort(edges[mask], axis=1).astype(np.int64)
        ids, inv = np.unique(e[:, 0]*n + e[:, 1], return_inverse=True)
        mid = np.zeros_like(faces)
        mid[mask] = n + inv
        left,right = vertices[ids//n],vertices[ids%n]
        midpoints = (left+right)*.5
        # Interpolate the tangent planes of adjacent shallow facets. Keep
        # their offsets separate until all duplicate UV corners are welded.
        na,nb = left[:,-6:-3],right[:,-6:-3]
        normal = unit(na+nb)
        valid = ((na*nb).sum(1)>.75)&(length(na)>.99)&(length(nb)>.99)
        bow = ((right[:,:3]-left[:,:3])*(nb-na)).sum(1)*.125
        midpoints[:,-6:-3] = normal
        midpoints[:,-3:] += normal*np.where(valid,np.clip(bow,-.8,.8),0)[:,None]
        distance = np.r_[distance,edge_distance(midpoints[:,:3],corners)]
        vertices = np.vstack((vertices,midpoints))
        n = len(vertices)
        # Rotate partial patterns to AB or AB+BC. The shorter diagonal
        # of the remaining quad avoids long slivers on BSP fan triangles.
        count = mask.sum(1)
        parts = [faces[count == 0]]
        for k in (1, 2, 3):
            idx = np.flatnonzero(count == k)
            if not len(idx):
                continue
            start = (mask[idx].argmax(1) if k == 1 else (mask[idx].argmin(1)+1)%3)
            rot = (start[:,None]+np.arange(3))%3
            a,b,c = faces[idx[:,None],rot].T
            d,e,f = mid[idx[:,None],rot].T
            if k == 1:
                rows = [(a,d,c),(d,b,c)]
            elif k == 2:
                p = vertices[:, :3]
                use = length(p[a]-p[e]) < length(p[d]-p[c])
                rows = [(d,b,e),(a,d,np.where(use,e,c)),(np.where(use,a,d),e,c)]
            else:
                rows = [(a,d,f),(d,b,e),(f,e,c),(d,e,f)]
            parts.extend(np.column_stack(row) for row in rows)
        faces = np.vstack(parts)


def bsp_normals():
    """Recover true plane orientation. L00 stores signed normals already.
    The original two-sided GLB also applied dface.side to those normals.
    """
    data = (Path(os.environ['RB_HOST'])/'game/ashen_r2/maps/l00.bsp').read_bytes()

    def lump(index):
        start,size = struct.unpack_from('<ii',data,8+index*16)
        return memoryview(data)[start:start+size]

    points = np.frombuffer(lump(3),'<f4').reshape(-1,3)
    edges = np.frombuffer(lump(12),'<u2').reshape(-1,2)
    se = np.frombuffer(lump(13),'<i4')
    surf = points[edges[abs(se),(se<0).astype(int)]]
    planes = np.array(list(struct.iter_unpack('<4f4x',lump(1))))[:,:3]
    count = struct.unpack_from('<9f4i',lump(14))[-1]
    result = {}
    for plane,_,start,num,_,disp in list(struct.iter_unpack('<HBxihhh42x',lump(7)))[:count]:
        if disp>=0 or num<3:
            continue
        v = (surf[start:start+num].astype(float)-[1408,320,-416])[:,[0,2,1]]*[1,1,-1]
        keys = [tuple(row) for row in np.rint(v*1024).astype(int)]
        for k in range(1,num-1):
            result[tuple(sorted((keys[0],keys[k],keys[k+1])))] = planes[plane,[0,2,1]]*[1,1,-1]
    return result


def overlay_bounds():
    # L00Extras writes its decal meshes in the same GLB coordinates, lifted
    # 0.25 Source units. Protect the entire support triangle plus one ring.
    path = BASE/'L00Extras/Extras.glb'
    if not path.exists():
        return []
    extras = World(path)
    bounds = []
    for mesh in extras.doc['meshes']:
        if not mesh.get('name','').startswith('Decal_'):
            continue
        for part in mesh['primitives']:
            points = extras.array(part['attributes']['POSITION'])/UNIT
            tris = points[extras.array(part['indices']).reshape(-1,3)]
            bounds.extend(zip(tris.min(1)-.5,tris.max(1)+.5))
    print('overlay triangles',len(bounds),flush=True)
    return bounds


def protect_overlays(points, triangles, bounds, fixed):
    if not bounds:
        return
    lo,hi = points.min(0),points.max(0)
    boxes = [(a,b) for a,b in bounds if (a<=hi).all() and (b>=lo).all()]
    if not boxes:
        return
    low,high = points[triangles].min(1),points[triangles].max(1)
    order = np.argsort(low[:,0])
    x = low[order,0]
    covered = np.zeros(len(triangles),bool)
    for a,b in boxes:
        idx = order[:np.searchsorted(x,b[0],side='right')]
        idx = idx[high[idx,0]>=a[0]]
        covered[idx] |= ((high[idx]>=a)&(low[idx]<=b)).all(1)
    fixed[triangles[covered]] = True
    print('overlay support',int(covered.sum()),flush=True)


def prepare(world, mesh):
    """Split BSP T-junctions before tessellation, keeping each side's own UVs."""
    parts = []
    flipped = 0
    for part in mesh['primitives']:
        attrs = part['attributes']
        v = np.column_stack([world.array(attrs[k]) for k in ('POSITION','TEXCOORD_0','COLOR_0') if k in attrs]).astype(float)
        # GLB float32 round-off at the map perimeter is <1/1024 Source unit.
        v[:,:3] = np.round(v[:,:3] / UNIT * 1024) / 1024
        tri = world.array(part['indices']).reshape(-1,3).astype(np.int64)
        keys = [tuple(row) for row in (v[:,:3]*1024).astype(int)]
        for face,normal in zip(tri,cross(v[:,:3],tri)):
            plane = world.planes.get(tuple(sorted(keys[i] for i in face)))
            if plane is not None and normal@plane < 0:
                flipped += 1
                face[1],face[2] = face[2],face[1]
        parts.append((part['material'],v,tri))
    cloud = np.unique(np.vstack([v[:,:3] for _,v,_ in parts]), axis=0)
    splits = 0
    links = {}
    ready = []
    for mat,v,tri in parts:
        rows, verts = [], list(v)
        # Only split source edges. Radial edges introduced while splitting
        # can otherwise repeatedly pick a nearly collinear third vertex.
        queue = [(tuple(face), (True,True,True)) for face in tri]
        while queue:
            face, active = queue.pop()
            for k in range(3):
                if not active[k]:
                    continue
                i,j,l = face[k],face[(k+1)%3],face[(k+2)%3]
                start,end = verts[i][:3],verts[j][:3]
                d = end-start
                if d@d < 1e-8:
                    break
                candidates = cloud[((cloud >= np.minimum(start,end)-.002) &
                                    (cloud <= np.maximum(start,end)+.002)).all(1)]
                u = (candidates-start)@d/(d@d)
                good = (u>1e-5)&(u<1-1e-5)&(length(candidates-start-u[:,None]*d)<.0015)
                good &= (length(candidates-verts[l][:3])>.003)
                good &= (length(candidates-start)>.003)&(length(candidates-end)>.003)
                if not good.any():
                    continue
                idx = np.argmin(np.where(good,abs(u-.5),2))
                mid = verts[i]+u[idx]*(verts[j]-verts[i])
                mid[:3] = candidates[idx]
                h = len(verts)
                verts.append(mid)
                queue.extend((((i,h,l),(True,False,active[(k+2)%3])),
                              ((h,j,l),(True,active[(k+1)%3],False))))
                splits += 1
                break
            else:
                rows.append(face)
        v = np.array(verts)
        tri = np.asarray(rows)
        area = cross(v[:,:3],tri)
        for face,normal in zip(tri,unit(area)):
            for k in range(3):
                key = tuple(sorted((tuple(v[face[k],:3]),tuple(v[face[(k+1)%3],:3]))))
                links.setdefault(key,[]).append((normal,v[face[(k+2)%3],:3]))
        ready.append((mat,v,tri))
    corners = []
    for (lo,hi),adj in links.items():
        if len(adj)!=2:
            continue
        (a,opp),(b,_) = adj
        if abs(a@b) < .005 and abs((opp-lo)@b) > .001:
            corners.append((np.array(lo),np.array(hi),a,b,1 if (opp-lo)@b < 0 else -1))
    print('orientation fixes',flipped,'T splits',splits,'convex',sum(c[-1]>0 for c in corners),'concave',sum(c[-1]<0 for c in corners),
          'open',sum(len(x)==1 for x in links.values()),
          'nonmanifold',sum(len(x)>2 for x in links.values()),flush=True)
    # Distinct face normals give each side equal weight irrespective of
    # BSP fan triangulation. Do not bend flat panels at hard intersections.
    adjacent = {}
    for _,v,tri in ready:
        for face,normal in zip(tri,unit(cross(v[:,:3],tri))):
            for point in v[face,:3]:
                adjacent.setdefault(tuple(point),set()).add(tuple(normal.round(4)))
    tangents = {}
    for point,values in adjacent.items():
        normals = np.array(sorted(values))
        avg = unit(normals.sum(0))
        tangents[point] = avg if (normals@avg).min()>.92 else np.zeros(3)
    curved = []
    for mat,v,tri in ready:
        normal = np.array([tangents.get(tuple(row),np.zeros(3)) for row in v[:,:3]])
        curved.append((mat,np.column_stack((v,normal,np.zeros_like(normal))),tri))
    return curved,corners


def round_corners(p, corners, delta, relief):
    """Project two orthogonal planes onto their inscribed quarter cylinder."""
    order = np.argsort(p[:,0])
    x = p[order,0]
    depth = np.zeros(len(p))
    for lo,hi,a,b,sign in corners:
        first,last = np.searchsorted(x,[lo[0]-5.1,hi[0]+5.1])
        idx = order[first:last]
        idx = idx[((p[idx] >= np.minimum(lo,hi)-5.1)&(p[idx] <= np.maximum(lo,hi)+5.1)).all(1)]
        along = unit(hi-lo)
        v = p[idx]-lo
        s = v@along
        u,w = -sign*(v@a),-sign*(v@b)
        pick = (s>=-1e-5)&(s<=length(hi-lo)+1e-5)&(abs(np.minimum(u,w))<.025)
        idx,s,d = idx[pick],s[pick],(u+w)[pick]
        # Continuous wear across brush boundaries, with occasional small chips.
        phase = p[idx]@np.array([.419,.323,.571])
        radius = 4.55+.28*np.sin(phase)+.16*np.cos(phase*1.6)
        chip = .34*np.maximum(0,np.cos(phase*1.12))**12
        dist = np.minimum(radius,d)
        h = (2*radius-dist-np.sqrt(2*radius**2-dist**2))*.5
        h += chip*(1-dist/radius)**2
        if sign < 0:
            # Irregular mortar fillet inside a joint. No overlay polygons.
            h *= .49+.11*np.sin(phase*1.7)+.07*np.cos(phase*.57)
            h = np.minimum(h,.48 if max(a[1],b[1])>.68 else .83)
        update = h>depth[idx]
        idx,h,dist,radius = idx[update],h[update],dist[update],radius[update]
        depth[idx] = h
        # Round the edge of the moulding as well as that of the main wall.
        blend = (dist/radius)[:,None]
        profile = np.minimum(relief[idx],0)[:,None]*(1-blend)
        delta[idx] = (a+b)*(-sign*h[:,None]+(.72*profile if sign>0 else 0))+delta[idx]*blend


def relief_profile(world, material, v):
    name = world.doc['materials'][material]['name']
    h = world.relief(material,v[:,3:5])
    if 'stone_base' in name or 'border' in name:
        h = np.clip(2.35*h-.29,-1.95,.12)
        # Keep mortar, but avoid pitting the silhouette of the vault.
        h *= np.where(v[:,1]>416+455,.52,1.)
    else:
        h *= .68
    return h


def sculpt(points, triangles, relief, corners, curves, preserve, name, bounds):
    # Weld for geometry only. Original UVs, colors and material corners stay split.
    p, weld = np.unique(points, axis=0, return_inverse=True)
    weld = weld.ravel()
    t = weld[triangles]
    n = len(p)
    raw = cross(p,t)
    normals = unit(raw)
    a = t.ravel()
    b = t[:, [1,2,0]].ravel()
    key = np.minimum(a,b)*np.int64(n) + np.maximum(a,b)
    ids, first, cnt = np.unique(key, return_index=True, return_counts=True)
    fixed = np.zeros(n, bool)
    fixed[ids[cnt != 2]//n] = fixed[ids[cnt != 2]%n] = True
    fixed[weld[preserve]] = True
    protect_overlays(p,t,bounds,fixed)
    # Match the two face normals and reject concave joints and back-to-back sheets.
    other = np.searchsorted(ids, key)
    last = np.zeros(len(ids), int)
    np.maximum.at(last, other, np.arange(len(a)))
    i, j = first[cnt==2], last[cnt==2]
    na, nb = normals[i//3], normals[j//3]
    dot = (na*nb).sum(1)
    opposite = t[i//3, (i%3+2)%3]
    convex = ((p[opposite]-p[a[i]])*nb).sum(1) < 0
    sharp = dot < .80
    bad = sharp & ((~convex & (abs(dot)>.005)) | (dot < -.45))
    fixed[a[i[bad]]] = fixed[b[i[bad]]] = True
    bevel = np.zeros(n, bool)
    bevel[a[i[sharp]]] = bevel[b[i[sharp]]] = True
    floor = np.zeros(n, bool)
    floor[t[normals[:,1] > .68]] = True

    def mean(values):
        return np.column_stack([np.bincount(a, v, minlength=n) for v in values.T]) / degree[:,None]

    degree = np.maximum(1, np.bincount(a, minlength=n))
    smooth = unit(mean(np.repeat(normals,3,axis=0)))
    # Normal-only fairing leaves planar UVs in place. Convex edges recede,
    # shallow cylindrical joints smooth in either direction.
    bend = np.column_stack([np.bincount(weld,v) for v in curves.T])/np.bincount(weld)[:,None]
    bend[fixed|bevel] = 0
    x = p+bend
    for _ in range(9):
        distance = ((mean(x[b])-x)*smooth).sum(1)
        x += smooth * np.where(fixed, 0, .62*distance)[:,None]
    height = np.bincount(weld, relief) / np.bincount(weld)
    delta = x-p + smooth * np.where(bevel, 0, height)[:,None]
    round_corners(p,corners,delta,height)
    # Restrict only outward motion. Material cut from a corner recedes.
    outward = (delta*smooth).sum(1)
    delta -= smooth*np.maximum(0,outward-np.where(floor,.45,1.8))[:,None]
    delta[floor,1] = np.clip(delta[floor,1],-.9,.48)
    delta[fixed] = 0
    # Back off every vertex of a face that would fold or collapse, including
    # all UV copies. Re-evaluate neighbours after each correction.
    for step in range(80):
        changed = cross(p+delta,t)
        bad = (changed*raw).sum(1) < .20*(raw*raw).sum(1)
        if not bad.any():
            break
        # Dampen the one-ring too, so correction cannot march down a thin strip.
        damp = np.zeros(n, bool)
        damp[t[bad]] = True
        ring = damp[t].any(1)
        if step >= 6:
            # Thin BSP fans can propagate a correction many faces along a
            # strip. Lock a growing connected neighbourhood to its base.
            for _ in range(4):
                damp[t[ring]] = True
                ring = damp[t].any(1)
            delta[damp] = 0
        else:
            delta[np.unique(t[ring])] *= .5
    else:
        raise ValueError('Unresolved folded faces')
    boundary = ids[cnt==1]
    result = p+delta
    np.save(OUT/(name+'.open.npy'),result[np.column_stack((boundary//n,boundary%n))].astype('f'))
    print(name,'final open edges',len(boundary),'nonmanifold',int((cnt>2).sum()),flush=True)
    final = unit(mean(np.repeat(unit(changed),3,axis=0)))
    return (p+delta)[weld], final[weld], fixed[weld]


def export(world, mesh, name, spacing, corridor):
    out = File()
    vertices, faces, heights, groups, curves = [], [], [], [], []
    offset = 0
    parts,corners = prepare(world,mesh)
    preserve = []
    for material,v,tri in parts:
        mat = world.doc['materials'][material]
        out.j['materials'].append(dict(name=mat['name'], doubleSided=True))
        untouched = any(tag in mat['name'].lower() for tag in
                        ('bones','metal','wood','frieze','ornament','relief','water','spider','coffin','parquet'))
        if not untouched:
            v, tri = subdivide(v, tri, spacing, corridor, corners)
        preserve.append(np.full(len(v), untouched))
        curves.append(v[:,-3:])
        v = v[:,:-6]
        height = np.zeros(len(v)) if untouched else relief_profile(world,material,v)
        heights.append(height)
        vertices.append(v[:,:3])
        faces.append(tri+offset)
        groups.append((v,tri,slice(offset,offset+len(v))))
        offset += len(v)
    pos, normals, fixed = sculpt(np.vstack(vertices), np.vstack(faces), np.concatenate(heights), corners, np.vstack(curves), np.concatenate(preserve), name, world.bounds)
    for index,(v,tri,s) in enumerate(groups):
        # Hard boundaries use local face normals instead of welded averages.
        p = pos[s]*UNIT
        local = np.zeros_like(p)
        area = cross(p,tri)
        for corner in tri.T:
            np.add.at(local,corner,area)
        use = fixed[s] | (length(normals[s]) < .5)
        normals[s][use] = unit(local[use])
        attr = dict(POSITION=out.array(p), NORMAL=out.array(normals[s]), TEXCOORD_0=out.array(v[:,3:5]))
        if v.shape[1] > 5:
            attr['COLOR_0'] = out.array(v[:,5:])
        out.j['meshes'][0]['primitives'].append(dict(attributes=attr, indices=out.array(tri.ravel(), True), material=index))
    out.save(OUT / (name+'.glb'))
    print(name, sum(map(len,faces)), 'triangles', len(groups), 'slots', flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('sectors', nargs='+', help='L00Stone Sector003 ... or route or all')
    parser.add_argument('--spacing', type=float, default=13.0, help='max edge in Source units')
    parser.add_argument('--corridor', action='store_true', help='concentrate detail around K1-K3')
    args = parser.parse_args()
    if not 1 <= args.spacing <= 32:
        parser.error('spacing outside 1..32')
    world = World()
    world.planes = bsp_normals()
    world.bounds = overlay_bounds()
    meshes = {('L00Stone' if m['name']=='Sector000' else m['name']):m for m in world.doc['meshes']}
    if args.sectors == ['route']:
        # Playable BSP sectors including the flashback. Exclude the separate
        # 3D skybox, shaft shells and remote caps outside the player route.
        args.sectors = ('Sector010 Sector020 Sector014 Sector023 Sector009 Sector011 Sector012 Sector021 Sector022 Sector008 Sector015 Sector024 L00Stone Sector001 Sector002 Sector003 Sector004 Sector005 Sector006 Sector007 Sector017 Sector018 Sector019 Sector028 Sector029 Sector034 Sector035 Sector049 Sector050 Sector025 Sector031 Sector040 Sector046').split()
    names = list(meshes) if args.sectors == ['all'] else list(dict.fromkeys(
        'L00Stone' if name=='Sector000' else name for name in args.sectors))
    if set(names)-meshes.keys():
        parser.error('unknown sector')
    OUT.mkdir(exist_ok=True)
    for name in names:
        export(world,meshes[name],name,args.spacing,args.corridor)
    (OUT / 'selection.json').write_text(json.dumps(names))
