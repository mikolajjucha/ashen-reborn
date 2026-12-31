#!/usr/bin/env python3
"""CPU-only regression tests for UN01 first L00 npc_undead tracking."""
from __future__ import annotations

import os
import re
import struct
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Bridge"))
sys.path.insert(0, str(ROOT / "Tests"))

from undead import UN01_MAGIC, UNDEAD_ANCHOR, UNDEAD_BSP_YAW, Undead  # noqa: E402
import replay  # noqa: E402

PACK = struct.Struct("<4sii4f")
UNDEAD_MINS = (-13.0, -13.0, 0.0)
UNDEAD_MAXS = (13.0, 13.0, 72.0)


def obj(
    serial,
    classname,
    pos,
    angles=(0.0, 0.0, 0.0),
    mins=UNDEAD_MINS,
    maxs=UNDEAD_MAXS,
):
    return (serial, classname, pos, angles, mins, maxs)


def decode(packet: bytes):
    assert len(packet) == 28, f"UN01 packet must be 28 bytes, got {len(packet)}"
    magic, entity_id, serial, x, y, z, yaw = PACK.unpack(packet)
    assert magic == UN01_MAGIC
    return entity_id, serial, (x, y, z), yaw


def resolve_verify_run(name: str = "verify_1798650106_590127") -> Path | None:
    host = os.environ.get("RB_HOST")
    if not host:
        local_sh = ROOT / ".local.sh"
        if local_sh.is_file():
            match = re.search(r"^(?:export\s+)?RB_HOST=(.+)$", local_sh.read_text(), re.MULTILINE)
            if match:
                host = match.group(1).strip().strip("'\"")
    if not host:
        return None
    run = Path(host) / "runs" / name
    return run if (run / "frames.bin").is_file() and (run / "map.csv").is_file() else None


class UndeadCpuTests(unittest.TestCase):
    def test_no_proof_returns_empty_suffix(self):
        undead = Undead()
        self.assertEqual(undead.suffix({}), b"")
        self.assertEqual(undead.suffix(None), b"")
        # Wrong class at anchor.
        self.assertEqual(undead.suffix({2: obj(448, "npc_necro_guard", UNDEAD_ANCHOR)}), b"")
        self.assertEqual(undead.suffix({2: obj(448, "prop_physics", UNDEAD_ANCHOR)}), b"")
        # Away from anchor before identification.
        self.assertEqual(undead.suffix({2: obj(448, "npc_undead", (1420.0, -1050.2, 0.0))}), b"")
        # Ambiguous candidates at anchor.
        self.assertEqual(
            undead.suffix({
                2: obj(448, "npc_undead", UNDEAD_ANCHOR),
                3: obj(449, "npc_undead", (1408.5, -1050.0, 0.0)),
            }),
            b"",
        )
        # Malformed / non-finite / bad int32 entries.
        self.assertEqual(
            undead.suffix({2: obj(448, "npc_undead", (float("nan"), -1050.2, 0.0))}),
            b"",
        )
        self.assertEqual(
            undead.suffix({2: obj(448, "npc_undead", UNDEAD_ANCHOR, (0.0, float("inf"), 0.0))}),
            b"",
        )
        self.assertEqual(
            undead.suffix({True: obj(448, "npc_undead", UNDEAD_ANCHOR)}),
            b"",
        )
        self.assertEqual(
            undead.suffix({2: obj(1 << 40, "npc_undead", UNDEAD_ANCHOR)}),
            b"",
        )

    def test_anchor_calibration_tracking_and_live_yaw(self):
        undead = Undead()
        settled = (1408.0, -1050.2, 0.03125)
        eid, serial, pos, yaw = decode(undead.suffix({2: obj(448, "npc_undead", settled)}))
        self.assertEqual((eid, serial), (2, 448))
        for actual, expected in zip(pos, settled):
            self.assertAlmostEqual(actual, expected, places=4)
        self.assertAlmostEqual(yaw, UNDEAD_BSP_YAW, places=4)

        # Follow by (id, serial) away from anchor; constant 0 yaw keeps BSP calibration
        # without fabricating heading from movement.
        moved = (1440.5, -1012.75, 0.25)
        eid, serial, pos, yaw = decode(undead.suffix({2: obj(448, "npc_undead", moved)}))
        self.assertEqual((eid, serial), (2, 448))
        for actual, expected in zip(pos, moved):
            self.assertAlmostEqual(actual, expected, places=4)
        self.assertAlmostEqual(yaw, UNDEAD_BSP_YAW, places=4)

        # Real non-zero yaw from RB01 overrides BSP calibration directly.
        eid, serial, pos, yaw = decode(
            undead.suffix({2: obj(448, "npc_undead", moved, angles=(0.0, -135.25, 0.0))})
        )
        self.assertEqual((eid, serial), (2, 448))
        self.assertAlmostEqual(yaw, -135.25, places=4)

        # Once live yaw has been observed on this entity, turning through 0.0 stays 0.0.
        _, _, _, yaw = decode(
            undead.suffix({2: obj(448, "npc_undead", moved, angles=(0.0, 0.0, 0.0))})
        )
        self.assertAlmostEqual(yaw, 0.0, places=4)

    def test_disappearance_respawn_and_serial_change(self):
        undead = Undead()
        moved = (1450.0, -980.0, 0.0)
        decode(undead.suffix({2: obj(448, "npc_undead", UNDEAD_ANCHOR)}))

        # Disappearance emits empty suffix; same (id, serial) returning still tracks.
        self.assertEqual(undead.suffix({}), b"")
        eid, serial, pos, yaw = decode(undead.suffix({2: obj(448, "npc_undead", moved)}))
        self.assertEqual((eid, serial), (2, 448))
        self.assertAlmostEqual(pos[0], 1450.0, places=4)
        self.assertAlmostEqual(yaw, UNDEAD_BSP_YAW, places=4)

        # Serial change on same slot away from anchor drops binding and requires re-confirmation.
        self.assertEqual(undead.suffix({2: obj(449, "npc_undead", moved)}), b"")
        self.assertEqual(undead.suffix({2: obj(448, "npc_undead", moved)}), b"")

        # Re-confirmation at anchor with new serial succeeds and resets live-yaw state.
        eid, serial, _, yaw = decode(
            undead.suffix({2: obj(449, "npc_undead", UNDEAD_ANCHOR, angles=(0.0, 12.5, 0.0))})
        )
        self.assertEqual((eid, serial), (2, 449))
        self.assertAlmostEqual(yaw, 12.5, places=4)

        # Classname change on same slot drops binding.
        self.assertEqual(undead.suffix({2: obj(449, "prop_physics", moved)}), b"")
        self.assertEqual(undead.suffix({2: obj(449, "npc_undead", moved)}), b"")

        # Respawn on another entity ID: ignored away from anchor, confirmed at anchor.
        decode(undead.suffix({2: obj(450, "npc_undead", UNDEAD_ANCHOR)}))
        self.assertEqual(undead.suffix({7: obj(500, "npc_undead", moved)}), b"")
        eid, serial, _, yaw = decode(undead.suffix({7: obj(500, "npc_undead", UNDEAD_ANCHOR)}))
        self.assertEqual((eid, serial), (7, 500))
        self.assertAlmostEqual(yaw, UNDEAD_BSP_YAW, places=4)

        # reset() requires fresh anchor confirmation.
        undead.reset()
        self.assertEqual(undead.suffix({7: obj(500, "npc_undead", moved)}), b"")

    def test_hall_templates_emergence_ambiguity_and_switch(self):
        undead = Undead()
        # Hall template 1: (1504, -112, -394) yaw 240, including Z rise/drop.
        for pos in (
            (1504.0, -112.0, -394.0),
            (1504.0, -112.0, -399.63),
            (1504.077, -112.32, -350.0),
        ):
            undead.reset()
            eid, serial, out_pos, yaw = decode(undead.suffix({214: obj(844, "npc_undead", pos)}))
            self.assertEqual((eid, serial), (214, 844))
            for actual, expected in zip(out_pos, pos):
                self.assertAlmostEqual(actual, expected, places=3)
            self.assertAlmostEqual(yaw, 240.0, places=4)

        # Hall template 2: (1220, -404, -372) yaw 30, including Z rise/drop.
        for pos in (
            (1220.0, -404.0, -372.0),
            (1220.5, -403.5, -380.0),
            (1219.5, -404.25, -325.0),
        ):
            undead.reset()
            eid, serial, out_pos, yaw = decode(undead.suffix({300: obj(901, "npc_undead", pos)}))
            self.assertEqual((eid, serial), (300, 901))
            for actual, expected in zip(out_pos, pos):
                self.assertAlmostEqual(actual, expected, places=3)
            self.assertAlmostEqual(yaw, 30.0, places=4)

        # Outside Z or XY bounds does not bind.
        undead.reset()
        for bad_pos in (
            (1504.0, -112.0, -410.0),
            (1504.0, -112.0, -340.0),
            (1510.0, -112.0, -394.0),
            (1220.0, -404.0, -390.0),
            (1220.0, -404.0, -320.0),
            (1226.0, -404.0, -372.0),
        ):
            self.assertEqual(undead.suffix({214: obj(844, "npc_undead", bad_pos)}), b"")

        # Ambiguity across hall templates rejects binding.
        self.assertEqual(
            undead.suffix({
                214: obj(844, "npc_undead", (1504.0, -112.0, -394.0)),
                300: obj(901, "npc_undead", (1220.0, -404.0, -372.0)),
            }),
            b"",
        )

        # Keep single active enemy while previous is present; switch after it disappears;
        # preserve movement and reset BSP yaw for the new entity.
        undead.reset()
        decode(undead.suffix({744: obj(138, "npc_undead", UNDEAD_ANCHOR, angles=(0.0, 12.0, 0.0))}))
        eid, serial, _, yaw = decode(undead.suffix({
            744: obj(138, "npc_undead", (1455.0, -633.0, -383.0), angles=(0.0, 0.0, 0.0)),
            214: obj(844, "npc_undead", (1504.0, -112.0, -394.0)),
        }))
        self.assertEqual((eid, serial), (744, 138))
        self.assertAlmostEqual(yaw, 0.0, places=4)

        # Previous disappeared -> switch to template 1 and follow movement freely.
        eid, serial, pos, yaw = decode(undead.suffix({
            214: obj(844, "npc_undead", (1504.0, -112.0, -399.63)),
        }))
        self.assertEqual((eid, serial), (214, 844))
        self.assertAlmostEqual(yaw, 240.0, places=4)
        self.assertAlmostEqual(pos[2], -399.63, places=3)

        moved = (1480.25, -180.5, -400.0)
        eid, serial, pos, yaw = decode(undead.suffix({
            214: obj(844, "npc_undead", moved),
        }))
        self.assertEqual((eid, serial), (214, 844))
        for actual, expected in zip(pos, moved):
            self.assertAlmostEqual(actual, expected, places=3)
        self.assertAlmostEqual(yaw, 240.0, places=4)

        # Same slot with changed serial away from anchor drops binding.
        self.assertEqual(undead.suffix({214: obj(845, "npc_undead", moved)}), b"")
        # Previous gone -> switch to template 2 and reset BSP yaw to 30.
        eid, serial, _, yaw = decode(undead.suffix({
            300: obj(901, "npc_undead", (1220.0, -404.0, -372.0)),
        }))
        self.assertEqual((eid, serial), (300, 901))
        self.assertAlmostEqual(yaw, 30.0, places=4)

    def test_real_recording_verify_1798650106_590127(self):
        run = resolve_verify_run()
        if run is None:
            self.skipTest("RB_HOST/runs/verify_1798650106_590127 unavailable")

        undead = Undead()
        present = 0
        absent = 0
        for q_index, (_, _, level, objects) in enumerate(replay.frames(run), 1):
            self.assertEqual(level, "L00")
            packet = undead.suffix(objects)
            if 3595 <= q_index <= 3679:
                present += 1
                eid, serial, pos, yaw = decode(packet)
                self.assertEqual((eid, serial), (2, 448))
                self.assertAlmostEqual(pos[0], 1408.0, places=2)
                self.assertAlmostEqual(pos[1], -1050.2, places=2)
                self.assertGreaterEqual(pos[2], -0.05)
                self.assertLessEqual(pos[2], 0.1)
                self.assertAlmostEqual(yaw, UNDEAD_BSP_YAW, places=4)
            else:
                absent += 1
                self.assertEqual(packet, b"")

        self.assertEqual(present, 85)
        self.assertEqual(absent, 3594)
        self.assertEqual(undead._tracked, (2, 448))

    def test_real_recording_verify_1798652188_612528(self):
        run = resolve_verify_run("verify_1798652188_612528")
        if run is None:
            self.skipTest("RB_HOST/runs/verify_1798652188_612528 unavailable")

        undead = Undead()
        first = 0
        gap = 0
        second = 0
        for q_index, (_, _, level, objects) in enumerate(replay.frames(run), 1):
            self.assertEqual(level, "L00")
            packet = undead.suffix(objects)
            if 1 <= q_index <= 1348:
                first += 1
                eid, serial, _, yaw = decode(packet)
                self.assertEqual((eid, serial), (744, 138))
                self.assertAlmostEqual(yaw, UNDEAD_BSP_YAW, places=4)
            elif 1349 <= q_index <= 1616:
                gap += 1
                self.assertEqual(packet, b"")
            elif 1617 <= q_index <= 1687:
                second += 1
                eid, serial, pos, yaw = decode(packet)
                self.assertEqual((eid, serial), (214, 844))
                self.assertAlmostEqual(yaw, 240.0, places=4)
                if q_index == 1617:
                    self.assertAlmostEqual(pos[2], -394.0, places=2)
                elif q_index == 1687:
                    self.assertAlmostEqual(pos[0], 1504.077, places=2)
                    self.assertAlmostEqual(pos[1], -112.32, places=2)
                    self.assertAlmostEqual(pos[2], -399.63, places=2)
            else:
                self.fail(f"unexpected frame q={q_index}")

        self.assertEqual((first, gap, second), (1348, 268, 71))
        self.assertEqual(undead._tracked, (214, 844))


if __name__ == "__main__":
    unittest.main()
