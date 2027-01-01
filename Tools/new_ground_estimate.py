"""Cost of NewGround for one map, without making it: cd Private && RB_MAP=l02_a python3 ../Tools/new_ground_estimate.py

One line: map, sectors, m2, of it paved, million triangles, MB in Content, minutes.
The triangles follow the edge length new_ground.py asks for, scaled to what
L01_A really has; MB and minutes per triangle are those of L01_A.
"""
import os
import sys

import numpy as np

import new_ground as n

SCALE, MB, BASE, MINUTES = 2.17, 65., .8, .9      # MB and minutes per million triangles


def main():
    world = n.Glb(n.Path(n.TAG + "Materials") / (n.TAG + "Stone.glb"))
    hush, sys.stdout = sys.stdout, open(os.devnull, "w")
    try:
        ground = n.Ground(world)
        v, g, f, t = n.split(ground.v, ground.g, ground.f, ground.t, lambda v, g, a, b: n.norm(v[a, :3] - v[b, :3]) > 40)
    except SystemExit:                                   # none of it in this map
        hush.write(f"{os.environ.get('RB_MAP', 'l00').upper()}\t0\t0\t0\t0\t0\t0\n")
        return
    finally:
        sys.stdout = hush
    tri = v[f][..., :3]
    area = n.norm(np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])) / 2
    mid, kind, c = v[f].mean(1), g[f[:, 0]], n.CFG
    near = ground.detail(mid, kind)
    stone, turf = ground.share(mid, kind, "stone"), ground.share(mid, kind, "grass")
    edge = c["earth_fine"] + (c["turf_fine"] - c["earth_fine"]) * n.ramp(turf, .45, .8)
    edge = np.where(stone > .25, c["fine"] * 1.3, edge)
    if ground.bones:
        edge = np.where(ground.share(mid, kind, "bones") > .2, c["bone_fine"], edge)
    edge = np.clip(edge / np.maximum(near, .12) ** .9, None, c["coarse"])
    million = SCALE * (area / (.43 * (.87 * edge) ** 2)).sum() / 1e6
    m2 = .0254 ** 2
    print(f"{os.environ.get('RB_MAP', 'l00').upper()}\t{len({p['sector'] for p in ground.parts})}\t{area.sum() * m2:.0f}\t{(area * stone).sum() * m2:.0f}"
          f"\t{million:.2f}\t{million * MB:.0f}\t{BASE + million * MINUTES:.1f}")


if __name__ == "__main__":
    main()
