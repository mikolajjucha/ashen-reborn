from actors import init, new, original
from firstperson import camera_space
from rig import *


def export_strike():
    arms = data('models/npc/player/first_basic.mdl')
    sword = data('models/items/weapons/sword_short/sword_short.mdl')
    anim = get('mm/models/npc/player/first_animations_sword.mdl')

    # Local animation descriptors in the Dark Messiah model. Names are relative
    # to the descriptor, not to the integer storing the offset.
    clips = {}
    for seq in range(I(anim, 180)):
        h = I(anim, 184) + 100 * seq
        name = st(anim, h + I(anim, h + 4))
        clips[name] = (seq, I(anim, h + 16), struct.unpack_from('<f', anim, h + 8)[0])
    clip = 'anm_fastattack_sword_noshield_A'
    recovery = 'anm_fastattack_sword_noshield_end'
    seq, count, fps = clips[clip]
    end, end_count, end_fps = clips[recovery]
    assert fps == end_fps and fps > 0 and min(count, end_count) > 1
    # Both segments share the contact pose. The last sample returns to idle.
    samples = [(seq, i) for i in range(count)] + [(end, i) for i in range(1, end_count)]

    md = arms[0]
    x = I(md, 244) + 3 * 92
    assert st(md, x + I(md, x)) == 'RightHand'
    attach = np.eye(4)
    attach[:3] = np.array(struct.unpack_from('<12f', md, x + 12)).reshape(3, 4)

    f = init()
    mats = {}

    def part(obj, vertices):
        for label, faces in obj[3]:
            if label not in mats:
                pair = original(label, obj[4])
                if not pair:
                    pair = readmat('player_leather_2')
                mats[label] = bake(
                    f, 'Local_' + label, *pair, n=1024,
                    substrate='brown_leather' if 'player' in label else 'rusty_metal_02')
            f.part(gl(vertices, [0, 0, 0]), obj[2][:, 10:12], faces, mats[label])

    names = []
    for out_i, (seq, frame) in enumerate(samples):
        q = pose(anim, seq, frame)
        points = skin(arms, q)
        hand = q[9] @ attach
        sword_points = sword[2][:, 4:7].copy()
        sword_points = np.column_stack([-sword_points[:, 1], sword_points[:, 0], sword_points[:, 2]])
        sword_points = sword_points @ hand[:3, :3].T + hand[:3, 3]

        name = 'ArmsStrike%03d' % out_i
        new(f, name)
        part(arms, camera_space(q, points))
        part(sword, camera_space(q, sword_points))
        names.append(name)

    f.save('assets/Strikes.glb')
    duration_ms = int(round(len(samples) * 1000.0 / fps))
    Path('strikes.json').write_text(json.dumps({
        'clip': clip, 'recovery': recovery, 'contact_frame': count - 1,
        'duration_ms': duration_ms,
        'frames': names,
    }))

    print('strike', clip, 'fps', fps, 'source_frames', count,
          'samples', len(names), 'duration_ms', duration_ms, flush=True)


if __name__ == '__main__':
    export_strike()
