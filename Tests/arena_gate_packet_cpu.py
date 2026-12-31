#!/usr/bin/env python3
"""CPU-only campaign packet tests for the L00 arena gate flags."""
from __future__ import annotations

import struct
import sys
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Bridge"))

from campaign import Campaign  # noqa: E402

FLAGS_OFFSET = 12 + 60
GATE_PRESENT = 1 << 4
GATE_LIFT_MASK = 0xFF00
DOOR_MINS = (-40.0, -5.0, -120.5)
DOOR_MAXS = (40.0, 5.0, 120.5)


def obj(serial, classname, pos):
    return (serial, classname, pos, (0.0, 0.0, 0.0), (0.0, 0.0, 0.0), (0.0, 0.0, 0.0))


class ArenaGatePacketTests(unittest.TestCase):
    def setUp(self):
        self.campaign = Campaign()
        self.now = time.monotonic_ns()
        self.q = 0
        self.campaign.event(b"Spawn Server l00", self.now)

    def encode(self, objects, magic=b"RB01"):
        self.q += 1
        self.now += 1_000_000
        return self.campaign.encode_live(
            self.now, self.q, self.q * 16, objects, magic,
            (0.0, 0.0, 0.0, 0.0, 0.0, 0.0), self.now, self.now + 1_000_000,
        )

    @staticmethod
    def flags(packet):
        assert packet is not None
        return struct.unpack_from("<I", packet, FLAGS_OFFSET)[0]

    def test_dynamic_gate_uses_identified_func_door_not_scene_actor_id(self):
        objects = {
            1: obj(1, "player", (0.0, 0.0, 0.0)),
            # Scene actor 326 remains in the base stream; the live Source door is 328.
            326: obj(77, "prop_dynamic", (1408.0, 120.0, -112.5)),
            328: (125, "func_door", (1408.0, 120.0, -204.5), (0.0, 0.0, 0.0), DOOR_MINS, DOOR_MAXS),
        }
        flags = self.flags(self.encode(objects))
        self.assertTrue(flags & GATE_PRESENT)
        self.assertEqual(flags & GATE_LIFT_MASK, 92 << 8)

    def test_closed_gate_is_present_at_zero_lift(self):
        flags = self.flags(self.encode({
            1: obj(1, "player", (0.0, 0.0, 0.0)),
            328: (125, "func_door", (1408.0, 120.0, -296.5), (0.0, 0.0, 0.0), DOOR_MINS, DOOR_MAXS),
        }))
        self.assertTrue(flags & GATE_PRESENT)
        self.assertEqual(flags & GATE_LIFT_MASK, 0)

    def test_absence_ambiguous_and_wrong_map_clear_gate_bits(self):
        valid = {1: obj(1, "player", (0.0, 0.0, 0.0)),
                 328: (125, "func_door", (1408.0, 120.0, -204.5), (0.0, 0.0, 0.0), DOOR_MINS, DOOR_MAXS)}
        self.assertTrue(self.flags(self.encode(valid)) & GATE_PRESENT)
        absent = self.flags(self.encode({1: valid[1]}))
        self.assertEqual(absent & (GATE_PRESENT | GATE_LIFT_MASK), 0)

        ambiguous = dict(valid)
        ambiguous[327] = (495, "func_door", (1408.5, 120.0, -296.5), (0.0, 0.0, 0.0), DOOR_MINS, DOOR_MAXS)
        ambiguous_flags = self.flags(self.encode(ambiguous))
        self.assertEqual(ambiguous_flags & (GATE_PRESENT | GATE_LIFT_MASK), 0)

        self.campaign.event(b"Spawn Server l01_a", self.now + 1_000_000)
        chapter = self.encode(valid, b"RB1A")
        self.assertIsNotNone(chapter)
        chapter_flags = self.flags(chapter)
        self.assertEqual(chapter_flags & (GATE_PRESENT | GATE_LIFT_MASK), 0)


if __name__ == "__main__":
    unittest.main()
