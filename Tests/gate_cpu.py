"""CPU-only checks for Bridge/gate.py encode_gate."""
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "Bridge"))

import gate


def ent(serial, kind, origin, angles=(0.0, 0.0, 0.0)):
    return (serial, kind, tuple(origin), tuple(angles))


def door(serial=1, z=352.0, kind="func_door", x=-648.0, y=-2693.0):
    return ent(serial, kind, (x, y, z))


def prop(serial=2, pitch=0.0, kind="prop_dynamic"):
    return ent(serial, kind, (-774.0, -3493.0, 276.0), (pitch, 0.0, 0.0))


def unpack(data):
    return struct.unpack("<4sHH", data)


def test_missing_returns_empty():
    assert gate.encode_gate({}) == b""
    assert gate.encode_gate({1: door(x=-100.0)}) == b""
    assert gate.encode_gate({1: door(kind="prop_dynamic")}) == b""


def test_door_only_and_prop_only():
    assert unpack(gate.encode_gate({1: door()})) == (b"GT01", 0, 65535)
    assert unpack(gate.encode_gate({2: prop(pitch=0.0)})) == (b"GT01", 65535, 1800)


def test_lift_bounds():
    assert unpack(gate.encode_gate({1: door(z=352.0)}))[1] == 0
    assert unpack(gate.encode_gate({1: door(z=672.0)}))[1] == 3200
    assert unpack(gate.encode_gate({1: door(z=351.96)}))[1] == 0
    assert unpack(gate.encode_gate({1: door(z=672.04)}))[1] == 3200
    assert gate.encode_gate({1: door(z=351.94)}) == b""
    assert gate.encode_gate({1: door(z=672.06)}) == b""


def test_out_of_range_door_does_not_clamp_and_keeps_independent_prop():
    assert gate.encode_gate({1: door(z=0.0)}) == b""
    assert gate.encode_gate({1: door(z=999.0)}) == b""
    assert unpack(gate.encode_gate({1: door(z=999.0), 2: prop(pitch=-45.0)})) == (
        b"GT01", 65535, 1350
    )


def test_pitch_minus_45():
    assert unpack(gate.encode_gate({2: prop(pitch=-45.0)}))[2] == 1350
    assert unpack(gate.encode_gate({1: door(z=672.0), 2: prop(pitch=-45.0)})) == (b"GT01", 3200, 1350)


def test_duplicates_are_ambiguous():
    assert unpack(gate.encode_gate({1: door(), 3: door(), 2: prop(pitch=-45.0)})) == (b"GT01", 65535, 1350)
    assert unpack(gate.encode_gate({1: door(), 2: prop(), 4: prop(pitch=10.0)})) == (b"GT01", 0, 65535)
    assert gate.encode_gate({1: door(), 3: door()}) == b""


def test_id_changes_do_not_matter():
    a = gate.encode_gate({1: door(z=672.0), 2: prop(pitch=-45.0)})
    b = gate.encode_gate({99: door(z=672.0), 42: prop(pitch=-45.0)})
    assert a == b == struct.pack("<4sHH", b"GT01", 3200, 1350)


def test_non_finite_and_malformed():
    assert gate.encode_gate({1: door(z=float("nan"))}) == b""
    assert gate.encode_gate({1: (1, "func_door", (-648.0, -2693.0))}) == b""
    assert gate.encode_gate(None) == b""
    assert gate.encode_gate({1: prop(kind="func_door")}) == b""


if __name__ == "__main__":
    for name, fn in sorted({k: v for k, v in globals().items() if k.startswith("test_")}.items()):
        fn()
        print(f"ok {name}")
    print("all gate_cpu tests passed")
