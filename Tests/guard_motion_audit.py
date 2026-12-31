"""CPU diagnostic audit of arena guard RB01 data vs UE pose/placement (q451-q530)."""
import json
import math
import struct
import sys
from pathlib import Path

import numpy as np

root = Path(__file__).resolve().parents[1]
private = root / 'Private'
sys.path.insert(0, str(root / 'Unreal/Content/Python'))
sys.path.insert(0, str(root / 'Bridge'))
import channel
import rb_wire


def mesh_z_bounds_cm(glb_path, mesh_name):
    data = glb_path.read_bytes()
    size, = struct.unpack_from('<I', data, 12)
    model = json.loads(data[20:20 + size])

    def accessor_xyz(index):
        acc = model['accessors'][index]
        view = model['bufferViews'][acc['bufferView']]
        return np.frombuffer(
            data, '<f4', view['byteLength'] // 4, 28 + size + view['byteOffset']
        ).reshape(-1, 3)

    for mesh in model['meshes']:
        if mesh['name'] != mesh_name:
            continue
        pts = np.concatenate([
            accessor_xyz(prim['attributes']['POSITION'])[:, [0, 2, 1]] * 100.0
            for prim in mesh['primitives']
        ])
        return float(pts[:, 2].min()), float(pts[:, 2].max())
    raise KeyError(mesh_name)


def main():
    frames = {q: (ms, objs) for _, (q, ms, objs) in rb_wire.replay(private / 'frames.bin')}
    scene = json.loads((private / 'scene.json').read_text())
    loop = {p[2]: p for p in channel.fmt.iter_unpack((private / 'loop.bin').read_bytes())}

    # 1. Presence, class stability, and orientation in q451..q530 (plus full span).
    guard_qs = [q for q, (_, objs) in frames.items() if 1066 in objs and objs[1066][1] == 'npc_necro_guard']
    ragdoll_qs = [q for q, (_, objs) in frames.items() if 1068 in objs and objs[1068][1] == 'prop_ragdoll']
    assert guard_qs[0] == 1 and guard_qs[-1] == 669 and len(guard_qs) == 669
    assert ragdoll_qs[0] == 467 and ragdoll_qs[-1] == 580 and len(ragdoll_qs) == 114

    window = range(451, 531)
    guard_rots = {tuple(frames[q][1][1066][3]) for q in window}
    ragdoll_rots = {tuple(frames[q][1][1068][3]) for q in range(467, 531)}
    guard_hulls = {(tuple(frames[q][1][1066][4]), tuple(frames[q][1][1066][5])) for q in window}
    assert guard_rots == {(0.0, 0.0, 0.0)}
    assert ragdoll_rots == {(0.0, 0.0, 0.0)}
    assert guard_hulls == {((-13.0, -13.0, 0.0), (13.0, 13.0, 72.0))}

    # 2. Position update cadence and lag between npc_necro_guard (1066) and prop_ragdoll (1068).
    guard_updates = 0
    ragdoll_updates = 0
    max_lag_su, max_lag_q = 0.0, -1
    prev_g = prev_r = None
    for q in range(467, 531):
        objs = frames[q][1]
        pg, pr = objs[1066][2], objs[1068][2]
        if prev_g is not None and pg != prev_g:
            guard_updates += 1
        if prev_r is not None and pr != prev_r:
            ragdoll_updates += 1
        lag = math.dist(pg, pr)
        if lag > max_lag_su:
            max_lag_su, max_lag_q = lag, q
        prev_g, prev_r = pg, pr
    assert guard_updates == 8 and ragdoll_updates == 31
    assert max_lag_q == 515 and 61.5 < max_lag_su < 62.5

    # 3. q489 comparison: UE BodyFall006 on stale 1066 origin vs Source prop_ragdoll 1068 AABB.
    ms489, objs489 = frames[489]
    g489, r489 = objs489[1066], objs489[1068]
    pkt489 = loop[489]
    pose_name = scene['poses'][pkt489[-2]].split('.')[-1]
    assert pose_name == 'BodyFall006'
    assert tuple(pkt489[9:12]) == tuple(g489[2])
    assert g489[2] == frames[485][1][1066][2]  # stale since q485

    lag489_su = math.dist(g489[2], r489[2])
    mesh_lo_cm, mesh_hi_cm = mesh_z_bounds_cm(private / 'assets/Actors.glb', pose_name)
    ue_guard_z_cm = rb_wire.position(g489[2])[2]
    ue_top_cm = ue_guard_z_cm + mesh_hi_cm
    rag_bot_cm = (r489[2][2] + r489[4][2] + 416.0) * 2.54
    rag_top_cm = (r489[2][2] + r489[5][2] + 416.0) * 2.54
    overshoot_cm = ue_top_cm - rag_top_cm
    assert 189.0 < (mesh_hi_cm - mesh_lo_cm) < 191.0
    assert overshoot_cm > 110.0

    # 4. Wire format check: RB01 Item has no bone/sequence fields; AR02/AR03 omit rot/bounds/ragdoll.
    assert rb_wire.ITEM.size == 80
    assert channel.fmt.size == 64

    print(
        f'q451-530: guard=1066/486 (rot=0, hull=72SU, updates={guard_updates}/64), '
        f'ragdoll=1068/887 q467-580 (rot=0, updates={ragdoll_updates}/64, max_lag={max_lag_su:.1f}SU/{max_lag_su*2.54:.1f}cm@q{max_lag_q})'
    )
    print(
        f'q489: pose={pose_name} span={mesh_hi_cm-mesh_lo_cm:.1f}cm, lag={lag489_su:.1f}SU/{lag489_su*2.54:.1f}cm, '
        f'UE_Z={ue_guard_z_cm+mesh_lo_cm:.1f}..{ue_top_cm:.1f}cm vs ragdoll_Z={rag_bot_cm:.1f}..{rag_top_cm:.1f}cm '
        f'(overshoot=+{overshoot_cm:.1f}cm)'
    )
    print('guard_motion_audit OK')


if __name__ == '__main__':
    main()
