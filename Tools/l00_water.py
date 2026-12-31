"""Export only the L00 water surface. Run via bash Tools/l00_water.sh."""
import json
import os
import struct
from pathlib import Path

import numpy as np

host = Path(os.environ["RB_HOST"])
if not (host / ".ashen-l00-sandbox").is_file():
    raise RuntimeError("Missing RB_HOST sandbox marker")
import mesh
from codec import decode

out = Path("Private/L00Water")
out.mkdir(parents=True, exist_ok=True)
# RB_HOST has a cheap UnlitGeneric overlay, including for the BSP patches.
# Read the original Water shader from the same sandbox's mounted archives.
raw = mesh.get("mm/materials/nature/water_l00.vmt")
shader, params = mesh._parse_vmt(raw.decode("latin1"))
if shader != "water":
    raise ValueError("Unexpected L00 water shader")
normal = mesh._material_file(params["$normalmap"].lower() + ".vtf")
decode(normal).convert("RGB").save(out / "T_Waves_N.png")
(out / "water_l00.vmt").write_bytes(raw)
(out / "params.json").write_text(json.dumps(params, indent=2))

strings = mesh.lump(43)
names = [strings[i:].split(b'\0')[0].decode('latin1').lower() for i, in mesh.items(44, 'i')]
tex = [(names[i], w, h) for i, w, h in mesh.items(2, '12xiii8x')]
infos = mesh.items(6, '8f56xii')
vertices = np.frombuffer(mesh.lump(3), '<f4').reshape(-1, 3)
edges = np.frombuffer(mesh.lump(12), '<u2').reshape(-1, 2)
se = np.frombuffer(mesh.lump(13), '<i4')
surf = vertices[edges[abs(se), (se < 0).astype(int)]]
world_count = mesh.items(14, '9f4i')[0][-1]
data = bytearray(b'AW01')
faces = []
for i, (_, _, start, count, tid, *_) in enumerate(mesh.items(7, 'HBxihhh2x4xif28x')):
    *axes, flags, j = infos[tid]
    name, width, height = tex[j]
    if mesh.original_name(name) != 'nature/water_l00':
        continue
    if i >= world_count:
        raise ValueError("Unexpected moving water brush in L00")
    pts = surf[start:start+count].astype(float)
    axes = np.array(axes).reshape(2, 4)
    uv = (pts @ axes[:, :3].T + axes[:, 3]) / [width, height]
    faces.append(dict(face=i, material=name, polygon=pts.tolist()))
    for k in range(1, count-1):
        # Source Y is mirrored on the UE side. Keep the UE front face up.
        idx = [0, k, k+1]
        z = np.cross(pts[k]-pts[0], pts[k+1]-pts[0])[2]
        if abs(z) < .001:
            continue
        if z < 0:
            idx.reverse()
        for v in idx:
            data.extend(struct.pack('<5f', *pts[v], *uv[v]))
if len(faces) != 3:
    raise ValueError("Unexpected L00 BSP water layout")
(out / "faces.json").write_text(json.dumps(faces, indent=2))
(out / "surface.bin").write_bytes(data)
print("L00 water", len(faces), "faces", (len(data)-4)//60, "triangles")
