"""L00 regression check against converted GLB geometry, before UE mesh processing."""
import json
import struct
import sys
from pathlib import Path

import numpy as np

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / 'Unreal/Content/Python'))
import rb_wire

private = root / 'Private'


def read_meshes(group, names):
    # Tools/glb.py writes tightly packed float positions and uint32 indices.
    data = (private / 'assets' / (group + '.glb')).read_bytes()
    size, = struct.unpack_from('<I', data, 12)
    model = json.loads(data[20:20 + size])

    def array(index):
        accessor = model['accessors'][index]
        view = model['bufferViews'][accessor['bufferView']]
        dtype = {5125: '<u4', 5126: '<f4'}[accessor['componentType']]
        return np.frombuffer(data, dtype, view['byteLength'] // 4,
                             28 + size + view['byteOffset']).reshape(-1, 3)

    result = {}
    for mesh in model['meshes']:
        if mesh['name'] not in names:
            continue
        triangles = []
        for part in mesh['primitives']:
            xyz = array(part['attributes']['POSITION'])[:, [0, 2, 1]] * 100.
            triangles.append(xyz[array(part['indices'])])
        result[mesh['name']] = np.concatenate(triangles)
    return result


def surface_z(triangles, points):
    # Vertical rays through shoe vertices. Use the highest triangle at each XY.
    a, b, c = triangles.transpose(1, 0, 2)
    u, v = b - a, c - a
    det = u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0]
    det[abs(det) < 1e-6] = np.nan
    dx = points[:, 0, None] - a[:, 0]
    dy = points[:, 1, None] - a[:, 1]
    s = (dx * v[:, 1] - dy * v[:, 0]) / det
    t = (dy * u[:, 0] - dx * u[:, 1]) / det
    z = a[:, 2] + s * u[:, 2] + t * v[:, 2]
    return np.where((s >= 0) & (t >= 0) & (s + t <= 1), z, -np.inf).max(axis=1)


scene = json.loads((private / 'scene.json').read_text())
props = json.loads((private / 'props.json').read_text())
bones = props['paths']['models/props/archi/cr/l08_bonescatacomb07.mdl']
instances = [row for row in scene['rows'] if row[0].split('.')[-1] == bones]
surface = read_meshes('Details', {bones})[bones]
# The first airborne sample is 467. Measure the grounded sequence, including recoil.
shots = {p[2]: p for p in struct.iter_unpack('<4sQI9f3i', (private / 'loop.bin').read_bytes()) if p[2]<467}
poses = {q: scene['poses'][packet[-2]].split('.')[-1] for q,packet in shots.items()}
actors = read_meshes('Actors', set(poses.values()))
seen = {}
outside = []
for q, pose in poses.items():
    key = pose, tuple(shots[q][9:12])
    if key in seen:
        if max(map(abs,seen[key])) >= 3: outside.append(q)
        continue
    origin = np.array(rb_wire.position(shots[q][9:12]))
    nearest = min(instances, key=lambda row: np.linalg.norm(origin - row[1:4]))
    assert not any(nearest[4:]), 'Expected unrotated L00 arena prop'
    ground = surface + nearest[1:4]
    vertices = np.unique(actors[pose].reshape(-1, 3), axis=0)
    feet = vertices[vertices[:, 2] < 5].copy()
    # Mirror the two arena headings in Ashen02.cpp.
    if pose.startswith('BodyGuard'):
        feet[:, :2] = feet[:, [1, 0]] * [1, -1]
    else:
        assert pose.startswith('BodyHit')
        feet[:, :2] *= -1
    gaps = []
    for side in (-1, 1):
        boot = feet[feet[:, 0] * side > 0] + origin
        gaps.append(min(boot[:, 2] - surface_z(ground, boot)))
    seen[key] = gaps
    if max(map(abs,gaps)) >= 3:
        outside.append(q)
    if q in (69,441,449,457) or q in outside:
        print(f'{q} {pose}  min Z buta względem podłoża {gaps[0]:+.1f} / {gaps[1]:+.1f} cm')
    assert all(abs(gap) < (6.1 if q in (465,466) else 3) for gap in gaps), (q, gaps)
assert len(shots)==398
print(f'{len(shots)} próbek • {len(seen)} różnych ustawień • odstęp co najmniej 3 cm w próbkach {outside}')
