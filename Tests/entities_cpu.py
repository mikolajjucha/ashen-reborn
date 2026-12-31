"""Synthetic EN01 visibility and debris checks, no game assets."""
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "Bridge"))
from entities import Entities, MISSING_SAMPLES, _RECORD

zero = (0, 0, 0)
with tempfile.TemporaryDirectory() as folder:
    path = Path(folder) / "entities.json"
    path.with_name("ready.json").touch()
    path.write_text(json.dumps(dict(slots=[dict(cls="prop_physics", name="box",
        pos=[50, 0, 50], angles=zero, mins=zero, maxs=zero, mesh="Box", splinter=True)])))
    tracker = Entities(path)

    def sample(x=0, box=None, repeat=1):
        objects = {1: (1, "player", (x, 0, 0), zero, zero, zero)}
        if box is not None:
            objects[2] = (1, "prop_physics", (box, 0, 50), zero, zero, zero)
        for _ in range(repeat):
            data = tracker.suffix(objects)
        return _RECORD.unpack_from(data, 8)[1]

    assert sample(box=50) == 1
    assert sample(repeat=MISSING_SAMPLES-1) == 1
    assert sample() == 2
    tracker.reset()
    assert sample(repeat=MISSING_SAMPLES) == 0
    assert sample(box=50) == 1
    assert sample(1100, repeat=20) == 1
    assert sample(repeat=20) == 0
    assert sample(box=50) == sample(4, 54) == 1
    assert sample(4, repeat=20) == 0
    assert sample(box=50) == 1
    tracker.console(b"input : box.Break()")
    assert sample(repeat=20) == 2
    tracker.reset()
    assert sample(box=50) == 1
    tracker.console(b"input <NULL>: box.Kill()")
    assert sample(repeat=20) == 0
print("EN01 OK")

# L00-sized maps send the full EN01 state; these bytes must not change.
import struct
from entities import FULL_MAX, PARTIAL_CAP, _HEADER

with tempfile.TemporaryDirectory() as folder:
    path = Path(folder) / "entities.json"
    path.with_name("ready.json").touch()
    path.write_text(json.dumps(dict(slots=[
        dict(cls="func_brush", name="wall", pos=[10, 20, 30], angles=zero, mins=zero, maxs=zero,
             mesh="B001"),
        dict(cls="prop_dynamic", name="ghost", pos=[40, 0, 0], angles=zero, mins=zero, maxs=zero,
             mesh=None),
        dict(cls="prop_physics", name="box", pos=[50, 0, 50], angles=[0, 90, 0], mins=zero,
             maxs=zero, mesh="P000", hidden=True)])))
    tracker = Entities(path)
    player = {1: (1, "player", (0, 0, 0), zero, zero, zero)}
    golden = bytes.fromhex("454e303102000000" "000001000000204100"
                           "00a0410000f041000000000000000000000000"
                           "02000000000048420000000000004842000000000000b44200000000")
    assert tracker.suffix(player) == golden, tracker.suffix(player).hex()
    # Enable/Disable inputs are ignored without "toggles".
    tracker.console(b"input : wall.Disable()")
    assert tracker.suffix(player) == golden

# L01_A-sized maps: partial packets, small enough, nothing left behind.
COUNT = 300
assert COUNT > FULL_MAX
with tempfile.TemporaryDirectory() as folder:
    path = Path(folder) / "entities.json"
    path.with_name("ready.json").touch()
    rows = [dict(cls="prop_physics", name="p%d" % i, pos=[i * 100, 0, 0], angles=zero,
                 mins=zero, maxs=zero, mesh="P000", splinter=True) for i in range(COUNT - 2)]
    rows.append(dict(cls="func_brush", name="intact", pos=[0, 100, 0], angles=zero,
                     mins=zero, maxs=zero, mesh="B001"))
    rows.append(dict(cls="func_brush", name="broken", pos=[0, 200, 0], angles=zero,
                     mins=zero, maxs=zero, mesh="B002", hidden=True, toggle=True))
    path.write_text(json.dumps(dict(toggles=True, slots=rows)))
    tracker = Entities(path)
    world = {1: (1, "player", (0, 0, 0), zero, zero, zero),
             2: (1, "func_brush", (0, 100, 0), zero, zero, zero),
             3: (1, "func_brush", (0, 200, 0), zero, zero, zero),
             4: (1, "prop_physics", (100, 0, 0), zero, zero, zero)}

    def packet():
        data = tracker.suffix(world)
        magic, count, _ = _HEADER.unpack_from(data)
        assert magic == b"EN01" and count <= PARTIAL_CAP <= FULL_MAX
        assert len(data) == 8 + 28 * count and len(data) < 4096
        seen = {r[0]: r for r in _RECORD.iter_unpack(data[8:])}
        assert len(seen) == count
        return seen

    state = {}
    for _ in range(4):
        state.update(packet())
    assert len(state) == COUNT
    assert state[298][1] == 1 and state[299][1] == 0

    world[4] = (1, "prop_physics", (110, 0, 0), zero, zero, zero)
    assert packet()[1][2] == 110
    assert all(1 in packet() for _ in range(5))  # repeated after a change

    tracker.console(b"input lever: intact.Disable()")
    tracker.console(b"input lever: broken.Enable()")
    changed = packet()
    assert changed[298][1] == 0 and changed[299][1] == 1

    del world[4]
    for _ in range(MISSING_SAMPLES + 1):
        state.update(packet())
    assert state[1][1] == 2  # destroyed near the player

    # A moved unknown object is matched again after having fitted nothing.
    world[9] = (1, "prop_physics", (5000, 5000, 0), zero, (-9, -9, -9), (9, 9, 9))
    packet()
    assert all(slot.identity != (9, 1) for slot in tracker.slots)
    world[9] = (1, "prop_physics", (230, 0, 0), zero, (-9, -9, -9), (9, 9, 9))
    packet()
    assert tracker.slots[2].identity is None  # bounds differ by more than the limit
    world[9] = (1, "prop_physics", (200, 0, 0), zero, zero, zero)
    packet()
    assert tracker.slots[2].identity == (9, 1)

    tracker.reset()
    fresh = {}
    for _ in range(4):
        fresh.update(packet())
    assert len(fresh) == COUNT
print("EN01 L00/L01 OK")
