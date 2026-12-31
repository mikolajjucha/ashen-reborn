#!/usr/bin/env python3
"""CPU-only regression tests for the TN01 tunnel props packet."""
import struct
import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "Bridge"))
from tunnel_props import TunnelProps  # noqa: E402


def obj(serial, classname, pos, angles=(0, 0, 0)):
    return (serial, classname, pos, angles, (0, 0, 0), (0, 0, 0))


def decode(packet):
    assert len(packet) == 80, f"TN01 packet must be 80 bytes, got {len(packet)}"
    magic, mask, *floats = struct.unpack("<4sI18f", packet)
    assert magic == b"TN01"
    return mask, floats


class TunnelPropsCpuTests(unittest.TestCase):
    def test_planks_set_only_bits_and_packet_has_fixed_size(self):
        props = TunnelProps()
        packet = props.encode({
            1: obj(1, "prop_dynamic", (825.604, -2278, 354.696)),
            2: obj(1, "prop_dynamic", (825.604, -2278, 385.696)),
        })
        mask, floats = decode(packet)
        self.assertEqual(mask, 0b101)
        self.assertEqual(floats, [0.0] * 18)

    def test_crates_bind_and_follow_movement(self):
        props = TunnelProps()
        first = {10: obj(7, "prop_physics", (858, -2302, 355), (1, 2, 3))}
        mask, floats = decode(props.encode(first))
        self.assertEqual(mask, 1 << 3)
        self.assertEqual(floats[:6], [858, -2302, 355, 1, 2, 3])

        moved = {10: obj(7, "prop_physics", (900, -2200, 400), (4, 5, 6))}
        mask, floats = decode(props.encode(moved))
        self.assertEqual(mask, 1 << 3)
        self.assertEqual(floats[:6], [900, -2200, 400, 4, 5, 6])

    def test_disappearance_keeps_slot_with_zero_pose(self):
        props = TunnelProps()
        decode(props.encode({10: obj(7, "prop_physics", (858, -2302, 355))}))
        mask, floats = decode(props.encode({}))
        self.assertEqual(mask, 1 << 3)
        self.assertEqual(floats, [0.0] * 18)

    def test_reset_clears_bindings_and_empty_mask_returns_empty_bytes(self):
        props = TunnelProps()
        decode(props.encode({10: obj(7, "prop_physics", (858, -2302, 355))}))
        props.reset()
        self.assertEqual(props.encode({}), b"")
        # A new crate can bind normally after reset.
        mask, _ = decode(props.encode({11: obj(8, "prop_physics", (858, -2302, 355))}))
        self.assertEqual(mask, 1 << 3)

    def test_serial_and_class_mismatch_drop_old_binding(self):
        props = TunnelProps()
        decode(props.encode({10: obj(7, "prop_physics", (858, -2302, 355))}))
        self.assertEqual(props.encode({10: obj(8, "prop_physics", (900, -2200, 400))}), b"")

        # Same serial on a different class must not be treated as the crate.
        props.reset()
        decode(props.encode({10: obj(7, "prop_physics", (858, -2302, 355))}))
        self.assertEqual(props.encode({10: obj(7, "prop_dynamic", (900, -2200, 400))}), b"")

    def test_moved_crate_is_not_reassigned_to_another_slot(self):
        props = TunnelProps()
        start = {
            10: obj(7, "prop_physics", (858, -2302, 355)),
            20: obj(9, "prop_physics", (818, -2305, 350)),
        }
        mask, _ = decode(props.encode(start))
        self.assertEqual(mask, (1 << 3) | (1 << 4))

        # Crate 10 crosses the second anchor and crate 20 is elsewhere. Both
        # must stay attached to their original ID/serial slots.
        moved = {
            10: obj(7, "prop_physics", (818, -2305, 350)),
            20: obj(9, "prop_physics", (700, -2100, 300)),
            30: obj(11, "prop_physics", (818, -2305, 350)),
        }
        mask, floats = decode(props.encode(moved))
        self.assertEqual(mask, (1 << 3) | (1 << 4))
        self.assertEqual(floats[:3], [818, -2305, 350])
        self.assertEqual(floats[6:12], [700, -2100, 300, 0, 0, 0])
        self.assertNotEqual(props._tracked[0][0], props._tracked[1][0])


if __name__ == "__main__":
    unittest.main()
