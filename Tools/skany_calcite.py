"""Small shared Blender primitives for forms absent from the scan set.

Both models grow downwards from a broad, buried root. The folds run the
length of each column and are broken by ledges of accumulated calcite.
"""
import numpy as np


def calcite(hanging):
    rng = np.random.default_rng(128 if hanging else 554)
    pos,uv,faces = [],[],[]
    base = 0
    count = 11 if hanging else 7
    for i in range(count):
        u = (i-(count-1)*.5)/(count-1)
        x = (225 if hanging else 186)*u+rng.uniform(-6,6)
        z = rng.uniform(-12,10)-75*u*u
        radius = rng.uniform(12,21) if hanging else rng.uniform(26,41)
        length = rng.uniform(46,156) if hanging else rng.uniform(252,355)
        if i==count//2:
            length = 197 if hanging else 385
        rings,sides = (65,32) if hanging else (121,56)
        t,a = np.meshgrid(np.linspace(0,1,rings),np.linspace(0,2*np.pi,sides+1),indexing='ij')
        phase = rng.uniform(0,6.28,5)
        edge = a+.14*np.sin(10*t+phase[1])+.05*np.cos(17*t+phase[0])
        wave = t+.009*np.sin(3*a+phase[2])+.006*np.sin(7*a+.5*phase[1])
        fold = (.11*np.cos(5*edge+phase[0])+.065*np.sin(11*edge+phase[1])+
                .031*np.sin(17*edge+phase[2])+.04*np.cos(23*wave+phase[3])+
                .035*np.sin(53*wave+phase[1])+.022*np.cos(108*wave+phase[4]))
        if hanging:
            profile = (1-t)**.70*(1+.79*np.exp(-9*t))
        else:
            profile = (.71+.43*np.exp(-9*t)+.18*np.cos(9*t+phase[4])+
                       .18*np.sin(15*t+phase[0]))*np.minimum(1,((1-t)*6)**.48)
        r = radius*profile*(1+fold)
        r[0] = 0
        v = x+r*np.cos(a)+radius*.14*np.sin(7*t+phase[0])+u*16*t
        w = z+r*np.sin(a)+radius*.19*np.sin(9*t+phase[2])-t*(5 if hanging else 28)
        xyz = np.stack((v,-t*length,w),axis=-1).reshape(-1,3)
        pos.append(xyz)
        uv.append(np.stack((a*radius/170+.4*i,t*length/210+.19*i),axis=-1).reshape(-1,2))
        j = np.arange(len(xyz)).reshape(rings,-1)[:-1,:-1].ravel()
        # Positive glTF winding. At a=0, +Z crossed with -Y points along +X.
        faces.append((j[:,None]+base+[0,1,sides+1, 1,sides+2,sides+1]).reshape(-1,3))
        base += len(xyz)
    return np.concatenate(pos),np.concatenate(uv),np.concatenate(faces)
