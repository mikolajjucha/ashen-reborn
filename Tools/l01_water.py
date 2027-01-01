"""Export the water surfaces of RB_MAP. Run via bash Tools/l01_water.sh [map].

Counterpart of Tools/l00_water.py for water_l01_a and water_l05_a_beneath
(114 world faces each in L01_A; other maps: every water material
with world faces). Per material: VMT copy, params, normal map, AW01
surface (Source coords + UV, same layout as L00) and faces.json.
Writes only Private/<tag>Water/.
"""
import json
import os
import struct
from pathlib import Path

import numpy as np

host = Path(os.environ["RB_HOST"])
if not (host / ".ashen-l00-sandbox").is_file():
    raise RuntimeError("Missing RB_HOST sandbox marker")
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
import chapter
import mesh
from codec import decode
from maps import MAP, NAME, TAG

chosen, _alt = chapter.select_maps(chapter.ROOT / "mm/gameinfo.txt")
mesh.b = chosen.read_bytes()

out = Path(f"Private/{TAG}Water")
out.mkdir(parents=True, exist_ok=True)

strings = mesh.lump(43)
names = [strings[i:].split(b'\0')[0].decode('latin1').lower() for i, in mesh.items(44, 'i')]
tex = [(names[i], w, h) for i, w, h in mesh.items(2, '12xiii8x')]
infos = mesh.items(6, '8f56xii')
vertices = np.frombuffer(mesh.lump(3), '<f4').reshape(-1, 3)
edges = np.frombuffer(mesh.lump(12), '<u2').reshape(-1, 2)
se = np.frombuffer(mesh.lump(13), '<i4')
surf = vertices[edges[abs(se), (se < 0).astype(int)]]
world_count = mesh.items(14, '9f4i')[0][-1]

WANTED = ('nature/water_l01_a', 'nature/water_l05_a_beneath')
faces = mesh.items(7, 'HBxihhh2x4xif28x')
if MAP != 'l01_a':
    used = {mesh.original_name(tex[infos[row[4]][-1]][0]) for row in faces[:world_count]}
    WANTED = [n for n in sorted(used)
              if mesh._parse_vmt((mesh._material_file(n + '.vmt') or b'').decode('latin1'))[0] == 'water']
by_material = {name: [] for name in WANTED}
for i, (_, _, start, count, tid, *_rest) in enumerate(faces):
    *axes, flags, j = infos[tid]
    name, width, height = tex[j]
    original = mesh.original_name(name)
    if original not in by_material:
        continue
    if i >= world_count:
        raise ValueError(f"Unexpected moving water brush in {NAME}: {name}")
    pts = surf[start:start + count].astype(float)
    axes_arr = np.array(axes).reshape(2, 4)
    uv = (pts @ axes_arr[:, :3].T + axes_arr[:, 3]) / [width, height]
    by_material[original].append((i, name, pts, uv))

report = {}
for original, faces in by_material.items():
    if MAP == "l01_a" and len(faces) != 114:
        raise ValueError(f"Unexpected L01_A water layout for {original}: {len(faces)} faces")
    stem = Path(original).name
    raw = mesh._material_file(original + ".vmt")
    if raw is None:
        raise ValueError(f"Missing VMT {original}.vmt")
    shader, params = mesh._parse_vmt(raw.decode("latin1"))
    if shader != "water":
        raise ValueError(f"Unexpected water shader for {original}: {shader}")
    wave = str(params.get("$normalmap") or "").lower()
    normal = mesh._material_file(wave + ".vtf") if wave else None
    if normal is None and original != "nature/waternull":  # plain black under water, no waves by design
        print(f"brak-poz materiał {original} woda bez mapy fal")  # listed by map_all.py
    elif normal is not None:
        decode(normal).convert("RGB").save(out / f"T_Waves_N_{stem}.png")
    (out / f"{stem}.vmt").write_bytes(raw)
    data = bytearray(b'AW01')
    face_rows = []
    for i, name, pts, uv in faces:
        face_rows.append(dict(face=i, material=name, polygon=pts.tolist()))
        for k in range(1, len(pts) - 1):
            idx = [0, k, k + 1]
            z = np.cross(pts[k] - pts[0], pts[k + 1] - pts[0])[2]
            if abs(z) < .001:
                continue
            if z < 0:
                idx.reverse()
            for v in idx:
                data.extend(struct.pack('<5f', *pts[v], *uv[v]))
    (out / f"surface_{stem}.bin").write_bytes(data)
    (out / f"faces_{stem}.json").write_text(json.dumps(face_rows, indent=2))
    report[stem] = dict(material=original, shader=shader, params=params,
                        faces=len(faces), triangles=(len(data) - 4) // 60,
                        normal=params.get("$normalmap"))
    print(TAG, "water", stem, len(faces), "faces", (len(data) - 4) // 60, "triangles")
(out / "params.json").write_text(json.dumps(report, indent=2))
