import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'Bridge'))
from channel import Stream, guard_pose


def state(guards=(), camera=True, pos=(0., 0., 0.)):
    obj = {}
    if camera:
        obj[0] = (0, 'camera', pos, (0., 0., 0.), (0.,) * 3, (0.,) * 3)
    obj[1] = (0, 'player', pos, (0., 0., 0.), (0.,) * 3, (0.,) * 3)
    for gid, serial, guard_pos in guards:
        obj[gid] = (serial, 'npc_necro_guard', guard_pos, (0., 0., 0.), (0.,) * 3, (0.,) * 3)
    return (0, 0, obj)


def parse(data):
    assert data[:4] == b'AR03', data[:4]
    count = struct.unpack_from('<I', data, 64)[0]
    assert 0 <= count <= 8
    assert len(data) == 68 + 24 * count, (len(data), count)
    return [struct.unpack_from('<ii3fi', data, 68 + 24 * i) for i in range(count)]


def check_header(live, archive, t, st):
    live_data = live.encode_live(t, st)
    archive_data = archive.encode(t, st)
    assert archive_data is not None and len(archive_data) == 64
    assert live_data is not None and len(live_data) == 68 + 24 * struct.unpack_from('<I', live_data, 64)[0]
    assert live_data[:4] == b'AR03' and archive_data[:4] == b'AR02'
    assert live_data[4:64] == archive_data[4:64], (live_data[:64], archive_data)
    return live_data


live, archive = Stream(), Stream()
assert live.encode_live(0, state([(10, 1, (10., 0., 0.))], camera=False)) is None
assert archive.encode(0, state(camera=False)) is None

samples = [
    (0, state([])),
    (100_000_000, state([(10, 7, (10., 0., 0.))], pos=(1., 0., 0.))),
    (200_000_000, state([(20, 2, (30., 0., 0.)), (10, 1, (10., 0., 0.))], pos=(2., 0., 0.))),
    (300_000_000, state([(100 + i, i, (float(i + 1), 0., 0.)) for i in range(9)], pos=(3., 0., 0.))),
]

# Both encoders receive the same attack event and the same consecutive samples.
live.action(b'EV_ATTACK', 100_000_000)
archive.action(b'EV_ATTACK', 100_000_000)
packets = [check_header(live, archive, t, st) for t, st in samples]
assert [len(parse(packet)) for packet in packets] == [0, 1, 2, 8]
assert parse(packets[1]) == [(10, 7, 10., 0., 0., guard_pose((10., 0., 0.), 0))]
assert [record[0] for record in parse(packets[2])] == [10, 20]
assert [record[0] for record in parse(packets[3])] == [102, 101, 103, 100, 104, 105, 106, 107]
assert [record[1] for record in parse(packets[3])] == [2, 1, 3, 0, 4, 5, 6, 7]
assert packets[1][4:64] != packets[0][4:64]  # camera motion changes the common header
print('guards OK')
