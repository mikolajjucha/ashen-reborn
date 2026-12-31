"""CPU checks for playcheck's RB01 samples, outgoing poses and UE identities."""
import re


def match_poses(samples, sync, poses):
    # record.py emits one POSE per camera-bearing L00 frame. Match in
    # recording order, since sequence numbers may repeat after a load.
    rows = (line.split() for line in sync.splitlines() if line.startswith('POSE '))
    result = []
    for (time_ns, seq, _), (_, q, index) in zip(samples, rows, strict=True):
        assert seq == int(q), ('POSE sequence', seq, q, time_ns)
        assert 0 <= int(index) < len(poses), ('POSE index', index)
        result.append((time_ns, poses[int(index)].split('.')[-1]))
    return result


def check_actions(events, marks, clip):
    def stage(start, end):
        return [(t, name) for t, name in events if marks[start] <= t < marks[end]]

    duration = clip['duration_ms'] * 1_000_000
    phases = clip['frames']
    full = stage('strike', 'block')
    seen = [phases.index(name) for _, name in full if name in phases]
    assert len(set(seen)) >= 10 and seen == sorted(seen), ('full strike', seen)
    assert seen[0] <= 2 and seen[-1] >= len(phases)-3, ('incomplete strike', seen)
    assert full[-1][1].startswith('ArmsIdle'), 'Missing recovery after full strike'
    assert any(n.startswith('ArmsBlock') for _, n in stage('block', 'interrupt')), 'Missing standalone block'
    print('CHECK ArmsStrike', len(set(seen)))

    # Releasing early leaves time to detect an incorrectly resumed swing.
    second = stage('interrupt', 'walk')
    swing = [(t, phases.index(n)) for t, n in stage('interrupt', 'cancel') if n in phases]
    assert len(set(i for _, i in swing)) >= 3, ('Missing second strike', swing)
    start = swing[0][0]
    blocks = [t for t, n in stage('cancel', 'release') if n.startswith('ArmsBlock')]
    assert blocks and blocks[-1]-blocks[0] >= 100_000_000, 'Missing sustained interrupt block'
    assert all(n in phases for t, n in second if start <= t < blocks[0]), 'Strike ended before block'
    neutral = [t for t, n in stage('release', 'walk') if n.startswith('ArmsIdle')]
    assert neutral and neutral[0] < start+duration, 'No early recovery after release'
    assert all(n.startswith('ArmsBlock') for t, n in second if blocks[0] <= t < neutral[0]), 'Block interrupted'
    assert all(n.startswith('ArmsIdle') for t, n in second if t >= neutral[0]), 'Attack resumed after block'
    assert neutral[-1] >= start+duration, 'Recovery observation too short'
    print('CHECK ArmsBlock interrupt and idle (ms)', (blocks[0]-start)//10**6, (neutral[0]-start)//10**6)
    kicks = {n for _, n in stage('kick', 'reload') if n.startswith('ArmsKick')}
    assert kicks, 'Missing kick'
    print('CHECK ArmsKick', len(kicks))


def check_guard(before, loaded, prior, report):
    def guards(obj):
        return {key: value[0] for key, value in obj.items() if value[1] == 'npc_necro_guard'}

    def bindings(log):
        active = {}
        for line in log.splitlines():
            match = re.fullmatch(r'AR03 identity slot=(\d+) id=(\d+) serial=(\d+)( removed)?', line)
            if not match:
                continue
            slot, key, serial = map(int, match.groups()[:3])
            if match[4]:
                assert active.pop(slot, None) == (key, serial), line
            else:
                assert slot not in active, line
                active[slot] = (key, serial)
        return set(active.values())

    assert report.startswith(prior), 'UE report replaced during reload'
    old, new = guards(before), guards(loaded)
    previous, current = bindings(prior), bindings(report)
    changed = {key for key in old.keys() & new.keys() if old[key] != new[key]}
    assert changed, ('No guard serial change on F9', old, new)
    for key in sorted(changed):
        assert (key, old[key]) in previous and (key, old[key]) not in current, ('AR03 stale or missing guard', key)
        assert (key, new[key]) in current, ('Missing AR03 replacement', key, new[key])
        print('CHECK AR03 guard F9', key, old[key], '->', new[key])
