#!/usr/bin/env python3
"""CPU-only checks for bow-guard AR03 identity and L01_A filtering."""
from __future__ import annotations

import struct
import sys
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Bridge"))

from campaign import Campaign  # noqa: E402
from channel import Stream, guard_pose  # noqa: E402

AR03_HEADER = struct.Struct("<4sQI9f3i")
AR03_RECORD = struct.Struct("<ii3fi")


def entity(serial: int, classname: str, position: tuple[float, float, float]):
    return (serial, classname, position, (0.0, 0.0, 0.0), (0.0, 0.0, 0.0), (0.0, 0.0, 0.0))


def decode_guards(packet: bytes, offset: int = 0):
    magic = packet[offset:offset + 4]
    if magic == b"AR04":
        offset += 12
    header = packet[offset:offset + AR03_HEADER.size]
    assert AR03_HEADER.unpack(header)[0] == b"AR03"
    count = struct.unpack_from("<I", packet, offset + AR03_HEADER.size)[0]
    start = offset + AR03_HEADER.size + 4
    return [AR03_RECORD.unpack_from(packet, start + i * AR03_RECORD.size) for i in range(count)]


class ArcherCpuTests(unittest.TestCase):
    def test_reused_id_uses_new_bow_guard_serial_and_placeholder_pose(self) -> None:
        stream = Stream()
        camera = entity(1, "player", (0.0, 0.0, 0.0))

        before = stream.encode_live(1, (1, 16, {0: camera, 1: camera, 99: entity(138, "npc_necro_guard", (10.0, 0.0, 0.0))}))
        self.assertIsNotNone(before)
        self.assertEqual([(row[0], row[1]) for row in decode_guards(before)], [(99, 138)])

        after = stream.encode_live(2, (2, 32, {0: camera, 1: camera, 99: entity(391, "npc_necro_guard_bow", (11.0, 0.0, 0.0))}))
        self.assertIsNotNone(after)
        rows = decode_guards(after)
        self.assertEqual([(row[0], row[1]) for row in rows], [(99, 391)])
        self.assertEqual(rows[0][-1], guard_pose((11.0, 0.0, 0.0), 32))

    def test_campaign_keeps_both_guard_kinds_on_l00_and_filters_them_on_l01a(self) -> None:
        campaign = Campaign()
        now_ns = time.monotonic_ns()
        q = 0
        guards = {
            99: entity(391, "npc_necro_guard_bow", (10.0, 0.0, 0.0)),
            744: entity(138, "npc_necro_guard", (20.0, 0.0, 0.0)),
        }

        def encode(level: bytes) -> bytes:
            nonlocal now_ns, q
            now_ns += 1_000_000
            campaign.event(b"Spawn Server " + level, now_ns)
            q += 1
            objects = {1: entity(1, "player", (0.0, 0.0, 0.0)), **guards}
            packet = campaign.encode_live(
                now_ns, q, q * 16, objects, b"RB01" if level == b"l00" else b"RB1A",
                (0.0, 0.0, 0.0, 0.0, 0.0, 0.0), now_ns, now_ns,
            )
            self.assertIsNotNone(packet)
            return packet

        l00_guards = decode_guards(encode(b"l00"))
        self.assertEqual({(row[0], row[1]) for row in l00_guards}, {(99, 391), (744, 138)})

        l01a_guards = decode_guards(encode(b"l01_a"))
        self.assertEqual(l01a_guards, [])


if __name__ == "__main__":
    unittest.main()
