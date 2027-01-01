"""Bake ambient exposure on whole Poly Haven assets. No conform or deformation."""
import sys
import json
from pathlib import Path
import bpy
import numpy as np
from mathutils.bvhtree import BVHTree

sys.path.insert(0,str(Path(__file__).parent))
from skany_lib import DATA, ROOT, scan, unit
from glb import File
from skany_calcite import calcite


def return_edges(name,p,uv,f,proxy=False):
    """Add weathered returns only to the open border of a wall scan.

    Preserve every original position, UV and triangle. Walk opposite the
    directed boundary so that the added rings face out, ending inside rock.
    """
    pts,inv=np.unique(p.round(4),axis=0,return_inverse=True)
    ids=inv.ravel()[f]
    edges=np.vstack((ids[:,[0,1]],ids[:,[1,2]],ids[:,[2,0]]))
    _,i,count=np.unique(np.sort(edges,axis=1),axis=0,return_index=True,return_counts=True)
    boundary=edges[i[count==1]]
    keep,indices=np.unique(boundary.ravel(),return_inverse=True)
    a,b=indices.reshape(-1,2).T
    rim=pts[keep]
    extent=np.ptp(p,axis=0).max()
    # Independent UVs on the return use a continuous patch of the scan,
    # never the unrelated strips and empty parts of the photogrammetry atlas.
    centre,area=([.349,.566],[.083,.113]) if name=='rock_face_01' else ([.145,.696],[.042,.115])
    profiles=[0,.006,.014,.023,.032,.042,.053,.066,.081,.097,.115,.135,.158,.185,.217,.254,.30,.36,.43,.52,.62,.78,1.]
    if proxy:
        profiles = [0,.15,1.]
    blocks=[p]
    coords=[uv]
    faces=[f]
    n=len(keep)
    u,v=(rim[:,:2]/extent).T
    for j,t in enumerate(profiles):
        height=t*(.30*extent+rim[:,2])
        r=rim.copy()
        rough=.011*np.sin(23*u+5*t)*np.sin(35*v+4*t)+.006*np.sin(64*v+13*t)+.004*np.cos(123*u-16*t)
        # Break up the long straight cut where a scan turns into its backing.
        # The return is independent of the scanned surface. The shared first
        # ring remains coincident with the original photogrammetry boundary.
        split = np.clip(np.sin(39*u+24*v+12*t+1.3*np.cos(23*v-7*t))*2.8,-1.,1.)
        chips = np.clip(np.sin(92*u-22*v+33*t+.9*np.sin(71*v+22*t))*2.2,-1.,1.)
        grain = np.sin(211*u+185*v+45*t)*np.cos(96*v-54*t)
        rough += .013*split + .008*chips + .004*grain
        r[:,:2] *= (1+.025*(1-np.exp(-25*t))-.23*t**1.25+rough*np.minimum(1,t*24))[:,None]
        r[:,2]-=height
        blocks.append(r)
        # A folded planar chart gives consistent texel size along deep edges.
        chart=np.c_[u+.41*v-.25*t,v-.28*u+.38*t]
        coords.append(centre+np.arcsin(np.sin(chart*10.4))*(2/np.pi)*area)
        if j:
            k=len(p)+(j-1)*n
            faces.append(k+np.stack([b,a,a+n,b,a+n,b+n],axis=1).reshape(-1,3))
    return np.vstack(blocks),np.vstack(coords),np.vstack(faces)


def prepare(name):
    p,uv,f = (calcite(name=='drips') if name in cfg['custom'] else scan(name))
    if 'face' in name or 'cliff' in name:
        # Put the mean open side on local +Z in glTF (+Y in UE).
        a,b,c = p[f].transpose(1,0,2)
        front = unit(np.cross(b-a,c-a).sum(0))
        right = unit(np.cross([0,1,0],front))
        p = p@np.array([right,np.cross(front,right),front]).T
    p -= (p.min(0)+p.max(0))/2
    collision_p,collision_f = p,f
    if name in ('rock_face_01','rock_face_02'):
        p,uv,f = return_edges(name,p,uv,f)
    bvh = BVHTree.FromPolygons(p.tolist(),f.tolist(),all_triangles=True)
    a,b,c = p[f].transpose(1,0,2)
    normals = np.zeros_like(p)
    for i in range(3):
        np.add.at(normals,f[:,i],np.cross(b-a,c-a))
    n = unit(normals)
    extent = np.ptp(p,axis=0).max()
    # Six short ambient rays in the local hemisphere. Large cavities retain
    # their contrast in the diffuse light of the cave.
    exposure = np.zeros(len(p))
    start = (p+n*extent*.001).tolist()
    for axis in list(np.eye(3))+list(-np.eye(3)):
        rays = unit(n+axis*.93).tolist()
        exposure += np.fromiter((bvh.ray_cast(pt,d,extent*.17)[0] is None
                                 for pt,d in zip(start,rays)),float,len(p))
    out = File()
    color = np.column_stack((exposure/6,np.zeros(len(p)),np.full(len(p),.38),np.ones(len(p))))
    # The green channel selects world-projected stone only on added edges.
    color[len(collision_p):,1] = 1.
    out.part(p/100,uv,f,out.material('SC_'+name,None),color)
    out.save(DATA/('SC_'+name+'.glb'))
    # A completely separate low resolution hull for the optional F10 export.
    points,inv = np.unique(collision_p.round(5),axis=0,return_inverse=True)
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(points.tolist(),[],inv.ravel()[collision_f].tolist())
    obj = bpy.data.objects.new(name,mesh)
    bpy.context.collection.objects.link(obj)
    dec = obj.modifiers.new('Collision','DECIMATE')
    dg = bpy.context.evaluated_depsgraph_get()
    outputs = {}
    for label,limit in [('',1250),('chip_',48)]:
        if label and name not in cfg['chips']:
            continue
        dec.ratio = min(1.,limit/len(collision_f))
        dg.update()
        proxy = obj.evaluated_get(dg).data
        proxy.calc_loop_triangles()
        outputs[label+'positions'] = np.array([list(x.co) for x in proxy.vertices])
        outputs[label+'faces'] = np.array([list(x.vertices) for x in proxy.loop_triangles])
    if name in ('rock_face_01','rock_face_02'):
        v = outputs['positions']
        v,_,t = return_edges(name,v,np.zeros((len(v),2)),outputs['faces'],proxy=True)
        outputs['positions'],outputs['faces'] = v,t
    t = outputs['faces']
    np.savez(DATA/('SC_'+name+'.npz'),**outputs)
    bpy.data.objects.remove(obj,do_unlink=True)
    bpy.data.meshes.remove(mesh)
    print(name,'cm',np.ptp(p,axis=0).round(1),'triangles',len(f),'F10',len(t),flush=True)
    return dict(extent_cm=np.ptp(p,axis=0).tolist(),triangles=len(f),proxy=len(t))


if __name__=='__main__':
    cfg = json.loads((ROOT/'Tools/skany.json').read_text())
    models = {}
    for name in cfg['library']+list(cfg['custom']):
        models[name] = prepare(name)
        (DATA/'library.json').write_text(json.dumps(models,indent=2)+'\n')
