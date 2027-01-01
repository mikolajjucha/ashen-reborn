"""Small-scale brittle fractures, shared flake meshes and bedding under rigid scans."""
import numpy as np
from glb import File
from skany_lib import DATA, unit


def flake(name,seed):
    """Split a slate lens into a jagged lip, a fresh fracture and two bedding faces.
    All instances share the same small mesh and rock_face_01 texture set.
    """
    rng = np.random.default_rng(seed)
    n = 15
    a = (np.arange(n)+rng.uniform(-.31,.31,n))*2*np.pi/n
    w = rng.uniform(.87,1.08,n)
    w[rng.choice(n,2,replace=False)] *= .76
    def shape(x):
        return np.sign(x)*abs(x)**.72
    x = .5*w*shape(np.cos(a))
    z = rng.uniform(.22,.37)*w*shape(np.sin(a))+.10*x
    ht = rng.uniform(.13,.21) if name.startswith('lip_') else rng.uniform(.20,.39)
    h = rng.uniform(-.08,.08)*x + rng.uniform(-.08,.08)*z
    thickness = ht*rng.uniform(.81,1.17,n)
    rings = []
    for t,r in [(-.56,.74),(-.39,.96),(.20,1.),(.41,.96),(.49,.81)]:
        radius = r*rng.uniform(.94,1.055,n)
        rings.append(np.c_[x*radius,h+thickness*t+rng.uniform(-.012,.012,n),z*radius])
    blocks,faces,uvs,colors = [],[],[],[]
    def part(p,tri,chart,expo):
        idx = len(blocks)
        blocks.extend(p)
        faces.extend(idx+np.asarray(tri))
        # Sample only a continuous island of the scan, including the edge cuts.
        uvs.extend([.349,.566]+chart*[.125,.17])
        colors.extend([[expo,.05,.22,1.]]*len(p))
    for j in [0,-1]:
        p = np.vstack([[0.,(-.55 if j==0 else .52)*ht,0.],rings[j]])
        tri = np.array([[0,i+1,(i+1)%n+1] for i in range(n)])
        part(p,tri if j==0 else tri[:,::-1],p[:,[0,2]],.78 if j==0 else 1.)
    for j,(lo,hi) in enumerate(zip(rings,rings[1:])):
        for i in range(n):
            k = (i+1)%n
            p = np.array([lo[i],hi[i],hi[k],lo[k]])
            direction = unit(hi[k,[0,2]]-hi[i,[0,2]])
            part(p,[[0,1,2],[0,2,3]],np.c_[p[:,[0,2]]@direction,p[:,1]],.79+.065*j)
    p = np.asarray(blocks)
    f = np.asarray(faces)
    uv = np.asarray(uvs)
    color = np.asarray(colors)
    # Give the fresh cleavage edge smaller angular breaks. Duplicate vertices
    # at a hard edge use the same deformation even across texture seams.
    if name.startswith('lip_'):
        np.savez(DATA/('SC_'+name+'.npz'),positions=p*100,faces=f)
    for _ in range(3 if name.startswith('lip_') else 1):
        edges = np.stack([f[:,[0,1]],f[:,[1,2]],f[:,[2,0]]],axis=1)
        unique,ids = np.unique(np.sort(edges.reshape(-1,2),1),axis=0,return_inverse=True)
        a,b,c = f.T
        ab,bc,ca = ids.reshape(-1,3).T+len(p)
        f = np.vstack([np.c_[a,ab,ca],np.c_[ab,b,bc],np.c_[ca,bc,c],np.c_[ab,bc,ca]])
        p,uv,color = [np.vstack([v,v[unique].mean(1)]) for v in (p,uv,color)]
    jitter = np.zeros_like(p)
    for frequency,amplitude in [(17.,.023),(45.,.012),(90.,.005),(155.,.003)]:
        rays = unit(rng.normal(size=(6,3)))
        height = np.sin(frequency*(p@rays.T)+rng.uniform(-np.pi,np.pi,6))
        jitter += amplitude*height[:,:3]*np.abs(height[:,3:])
    p += jitter
    out = File()
    out.part(p,uv,f,out.material('SC_'+name,None),color)
    out.save(DATA/('SC_'+name+'.glb'))
    return dict(extent_cm=(np.ptp(p,0)*100).tolist(),triangles=len(f))


def fractures(p):
    # Centimetres in the GLB world frame. One strike direction all the way
    # around a corner. Stagger the short cross joints between successive beds.
    x,h,z = p.T
    u = .91*x-.61*z
    v = h-.071*x+.061*z
    # Long beds with a broken, slanted edge. The scale of a split changes
    # along its length so that the surface does not form rows of closed cells.
    v += 4.7*np.sin(.018*u+.016*h) + 3.1*np.sin(.034*u+.027*h) + 1.12*np.sin(.083*u-.071*v)
    def splits(level,width,phase):
        q = level/width
        q += .13*np.sin(phase+.008*u+.42*q)+.09*np.sin(.024*u-.7*q)
        i = np.floor(q)
        r = q-i
        t = i*43.89+phase
        mask = np.clip(.43+.61*np.sin(t+.017*u)+.38*np.sin(.033*u-.4*t),0.,1.)
        crack = np.maximum(0.,1.-np.minimum(r,1.-r)*9.)
        return mask*(.67-r-1.08*crack)
    beds = splits(v+7*np.sin(.04*v+.009*u),57.,.23)*8.4
    veins = splits(v+3*np.cos(.036*v-.012*u),24.,2.34)*3.9
    fault = u+.38*v+7.*np.sin(.059*v+.008*u)
    joint = np.clip(1.-np.abs(np.sin(.021*fault))/.085,0.,1.)*np.clip(np.cos(.029*v-.017*u),0.,1.)
    grain = 1.07*np.sin(u*.107+v*.15)*np.sin(.18*v-.041*u) + .58*np.sin(u*.32+v*.49)
    folds = 2.5*np.sin(.046*v-.012*u)*np.cos(.019*u-.024*v)
    return np.clip(beds+veins-4.9*joint+grain+folds,-17.,8.)


def shell(row,arrays,steps):
    """Add shallow local relief to the closed substrate, keeping common seams welded.
    UV, vertex paint and the diagonal of each BSP triangle survive subdivision.
    """
    f = row['f']
    n = row['n']
    i,j = np.indices((steps+1,steps+1))
    i,j = i[i+j<=steps],j[i+j<=steps]
    indices = np.full((steps+2,steps+2),-1)
    indices[i,j] = np.arange(len(i))
    a,b,c,d = indices[i,j],indices[i+1,j],indices[i,j+1],indices[i+1,j+1]
    sub = np.vstack([np.c_[a,b,c][b>=0],np.c_[b,d,c][d>=0]]).astype(int)
    weights = np.c_[steps-i-j,i,j]/steps
    tri = (sub[None]+len(i)*np.arange(len(f))[:,None,None]).reshape(-1,3)
    def mix(x):
        return (weights@x[f]).reshape(-1,x.shape[1])
    # Deduplicate along all the internal diagonals before computing normals.
    grid = mix(np.indices((n,n)).reshape(2,-1).T)
    key = np.rint(grid*steps).astype(int)
    _,keep,inv = np.unique(key[:,0]*(n*steps)+key[:,1],return_index=True,return_inverse=True)
    tri = inv.ravel()[tri]
    p = mix(row['p'])[keep]
    recessed = mix(row['backing'])[keep]
    grid = grid[keep]
    fade = np.clip(mix(row['weight'])[keep,0]*3.,0.,1.)
    # Do not raise walkable terrain or cross the boundary of the old surface.
    fade *= mix(row['allowed'])[keep,0]
    normals = unit(mix(row['directions'])[keep])
    dist = fractures(p)*fade
    pts = recessed+normals*dist[:,None]
    a,b,c = pts[tri].transpose(1,0,2)
    cross = np.cross(b-a,c-a)
    shading = np.zeros_like(pts)
    for k in range(3):
        np.add.at(shading,tri[:,k],cross)
    changed = {k:mix(x)[keep] for k,x in arrays.items()}
    changed['POSITION'] = pts/100.
    smooth = .88*fade[:,None]
    changed['NORMAL'] = unit(smooth*unit(shading)+(1.-smooth)*normals)
    return changed,tri


def join_surfaces(rows):
    """Average directions across paired grid boundaries, lock only the outer edges.
    Independent UV/paint seams on the two materials remain intact.
    """
    # Some original double-sided wall grids have the reverse winding.
    # A shared edge must run in opposite directions on neighbouring faces.
    sides = {}
    neighbours = {row['key']:[] for row in rows}
    for row in rows:
        corners = [tuple(x.round(2)) for x in row['p']]
        row['corners'] = corners
        for tri in row['f']:
            for i,j in zip(tri,np.roll(tri,1)):
                a,b = corners[i],corners[j]
                sides.setdefault(tuple(sorted((a,b))),[]).append((row['key'],a<b))
    for owners in sides.values():
        if len(owners)!=2:
            continue
        (a,d),(b,f) = owners
        if a!=b:
            neighbours[a].append((b,d==f))
            neighbours[b].append((a,d==f))
    flip = {}
    for key in neighbours:
        if key in flip:
            continue
        group = [key]
        flip[key] = False
        for member in group:
            for other,same in neighbours[member]:
                reverse = flip[member]^same
                if other not in flip:
                    flip[other] = reverse
                    group.append(other)
                elif flip[other]!=reverse:
                    raise ValueError('Inconsistent rock surface adjacency')
        if sum(flip[k] for k in group)>len(group)/2:
            for k in group:
                flip[k] = not flip[k]
    totals = {}
    pinned = {v for edge,owners in sides.items() if len(owners)==1 for v in edge}
    protected = set()
    for row in rows:
        if flip[row['key']]:
            row['f'] = row['f'][:,[0,2,1]]
        f = row['f']
        a,b,c = row['p'][f].transpose(1,0,2)
        for tri,normal,walk in zip(f,unit(np.cross(b-a,c-a)),row['walk']):
            if walk or normal[1]>.69:
                protected.update(row['corners'][i] for i in tri)
            for i in tri:
                v = row['corners'][i]
                totals[v] = totals.get(v,0)+normal
    # A vertex touching a path on either side is immutable in both grids.
    # Otherwise one of the two coincident outlines would pull away.
    pinned.update(protected)
    for row in rows:
        row['allowed'] = np.array([float(c not in protected) for c in row['corners']])[:,None]
        row['directions'] = unit(np.array([totals[c] for c in row['corners']]))
        row['weight'] = np.array([float(c not in pinned) for c in row['corners']])[:,None]
