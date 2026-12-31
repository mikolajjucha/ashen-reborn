"""Synthetic SM01 smoke-event checks, no game assets."""
import json
import struct
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "Bridge"))
from smoke_events import SmokeEvents

_HEADER = struct.Struct("<4sHH")


def mask_of(data):
    magic, count, _ = _HEADER.unpack_from(data)
    assert magic == b"SM01"
    body = data[_HEADER.size:]
    assert len(body) == (count + 7) // 8
    return count, [bool(body[i // 8] >> (i % 8) & 1) for i in range(count)]


with tempfile.TemporaryDirectory() as folder:
    path = Path(folder) / "smoke.json"
    path.write_text(json.dumps(dict(emitters=[
        dict(index=0, name="smokehead", enabled=True),
        dict(index=1, name="env_smokestack_door_opening_2a", enabled=False),
        dict(index=2, name="env_smokestack_door_opening_2a", enabled=False),
        dict(index=3, name="tuto_cut_rope.smokestack", enabled=False),
        dict(index=4, name="ash04_dust_1", enabled=True),
    ])))
    tracker = SmokeEvents(path)

    # Initial state comes from the map; every sample carries the full mask.
    assert mask_of(tracker.suffix()) == (5, [True, False, False, False, True])

    # TurnOn hits every same-named emitter (door dust repeats).
    tracker.console(b"input door04.door: env_smokestack_door_opening_2a.TurnOn()")
    assert mask_of(tracker.suffix()) == (5, [True, True, True, False, True])

    # Dotted targetnames split at the last dot.
    tracker.console(b"input tuto_cut_rope.ropeC1: tuto_cut_rope.smokestack.TurnOn()")
    assert mask_of(tracker.suffix()) == (5, [True, True, True, True, True])

    # Unknown names and unrelated lines change nothing.
    tracker.console(b"input x: no_such_stack.TurnOn()")
    tracker.console(b"input : tuto_physics.break.clip.Kill()")
    tracker.console(b"not a console line")
    tracker.console("input x: ash04_dust_1.TurnOff()")  # str is ignored, bytes only
    assert mask_of(tracker.suffix()) == (5, [True, True, True, True, True])

    tracker.console(b"input <NULL>: ash04_dust_1.TurnOff()")
    tracker.console(b"input y: tuto_cut_rope.smokestack.Toggle()")
    assert mask_of(tracker.suffix()) == (5, [True, True, True, False, False])

    # After loading a save with no evidence, back to the map state.
    tracker.reset()
    assert mask_of(tracker.suffix()) == (5, [True, False, False, False, True])

    # A lost packet changes nothing: the next sample still holds everything.
    tracker.console(b"input d: env_smokestack_door_opening_2a.TurnOn()")
    first = tracker.suffix()
    assert tracker.suffix() == first  # no delta, no sequence
    assert mask_of(first) == (5, [True, True, True, False, True])

with tempfile.TemporaryDirectory() as folder:
    # Missing or malformed manifests stay silent instead of guessing.
    assert SmokeEvents(Path(folder) / "smoke.json").suffix() == b""
    bad = Path(folder) / "bad.json"
    bad.write_text(json.dumps(dict(emitters=[dict(index=1, name="x")])))
    assert SmokeEvents(bad).suffix() == b""
    bad.write_text(json.dumps(dict(emitters=[])))
    assert SmokeEvents(bad).suffix() == b""

print("SM01 OK")
