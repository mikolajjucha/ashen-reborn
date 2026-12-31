"""Raport NPC (npc_necro_guard) z nagrań RB01 przez rb_wire.replay.

Domyślnie: Private/frames.bin; albo ścieżki z argumentów. Bez zależności
zewnętrznych. Pojawienie/zniknięcie liczone między kolejnymi próbkami
według id; ponowne użycie id = to samo id z serialem, którego wcześniej
nie widziano dla tego id (różna instancja, nie ta sama).
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'Unreal' / 'Content' / 'Python'))
import rb_wire  # noqa: E402

GUARD = 'npc_necro_guard'


def analyze(samples):
    """samples: iterable of dicts id -> (serial, kind, ...). Zwraca statystyki."""
    stats = {'samples': 0, 'max_simultaneous': 0, 'identities': set(),
             'appearances': 0, 'disappearances': 0, 'id_reuses': 0,
             'per_id': {}}
    prev_ids = set()
    last_serial = {}  # id -> ostatni widziany serial; przetrwa zniknięcie
    for objs in samples:
        stats['samples'] += 1
        cur = {k: v for k, v in objs.items() if v[1] == GUARD}
        stats['max_simultaneous'] = max(stats['max_simultaneous'], len(cur))
        for gid, ent in cur.items():
            stats['identities'].add((gid, ent[0]))
            if gid in last_serial and last_serial[gid] != ent[0]:
                stats['id_reuses'] += 1
                stats['per_id'].setdefault(gid, []).append(
                    f"serial {last_serial[gid]} -> {ent[0]}")
            last_serial[gid] = ent[0]
        stats['appearances'] += len(set(cur) - prev_ids)
        stats['disappearances'] += len(prev_ids - set(cur))
        prev_ids = set(cur)
    return stats


def report(path):
    try:
        samples = (objs for _, (_, _, objs) in rb_wire.replay(path))
        stats = analyze(samples)
    except (OSError, ValueError) as exc:
        print(f'{path}: BŁĄD: {exc}')
        return 1
    if stats['samples'] == 0:
        print(f'{path}: BŁĄD: puste nagranie')
        return 1
    print(f'{path}: {stats["samples"]} próbek • maks. jednocześnie '
          f'{stats["max_simultaneous"]} x {GUARD}')
    print(f'  tożsamości (id, serial): '
          f'{sorted(stats["identities"]) or "brak"}')
    print(f'  pojawienia: {stats["appearances"]} • '
          f'zniknięcia: {stats["disappearances"]} • '
          f'ponowne użycie id z innym serialem: {stats["id_reuses"]}')
    for gid, events in sorted(stats['per_id'].items()):
        print(f'  id {gid}: {"; ".join(events)}')
    return 0


def _self_test():
    # id 10: 1 -> 2 -> 1 (dwa ponowne użycia); id 11 znika i wraca
    # z tym samym serialem (bez ponownego użycia).
    def guard(serial):
        return (serial, GUARD, (0, 0, 0), (0, 0, 0), (0, 0, 0), (0, 0, 0))
    samples = [
        {1: (0, 'player', (), (), (), ()), 10: guard(1), 11: guard(2)},
        {1: (0, 'player', (), (), (), ()), 10: guard(1)},
        {1: (0, 'player', (), (), (), ()), 10: guard(2), 11: guard(2)},
        {1: (0, 'player', (), (), (), ()), 10: guard(1)},
        {1: (0, 'player', (), (), (), ()), 10: guard(1)},
    ]
    stats = analyze(samples)
    assert stats['samples'] == 5, stats
    assert stats['max_simultaneous'] == 2, stats
    assert stats['identities'] == {(10, 1), (10, 2), (11, 2)}, stats
    assert stats['appearances'] == 3, stats  # 10, 11; potem powrót 11
    assert stats['disappearances'] == 2, stats  # 11 znika dwukrotnie
    assert stats['id_reuses'] == 2, stats  # id 10: 1 -> 2 -> 1
    assert stats['per_id'] == {10: ['serial 1 -> 2', 'serial 2 -> 1']}, stats
    print('self-test OK: 5 próbek • maks. 2 • tożsamości '
          '(10, 1), (10, 2), (11, 2) • 3 pojawienia • 2 zniknięcia • '
          '2 ponowne użycia id 10 (1 -> 2 -> 1)')


if __name__ == '__main__':
    if '--self-test' in sys.argv[1:]:
        _self_test()
    else:
        sys.exit(max(report(arg) for arg in
                     sys.argv[1:] or [str(ROOT / 'Private' / 'frames.bin')]))
