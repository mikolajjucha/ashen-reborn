#!/usr/bin/env python3
"""CPU-only regression tests for CF01 coffin and rope C1 tracking."""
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

from coffin import BIT_COFFIN, BIT_ROPE_C1, CF01_MAGIC, Coffin  # noqa: E402
import replay  # noqa: E402

PACK = struct.Struct("<4sI6f")
CUT_EVENT = b"input tuto_cut_rope.ropeC1: tuto_inventory.game_text6b.relay.Trigger()"
COFFIN_ANCHOR = (1410.0, -1745.0, 372.0)
COFFIN_ANGLES = (0.0, 90.0, 0.0)
COFFIN_MINS = (-131.5628204345703, -33.935691833496094, -25.836318969726562)
COFFIN_MAXS = (0.0, 33.93568420410156, 29.39242935180664)
OTHER_MINS = (-1.430903434753418, -6.136208534240723, -2.820767879486084)
OTHER_MAXS = (1.4111759662628174, 4.333813190460205, 5.209747791290283)


def obj(serial, classname, pos, angles=(0.0, 0.0, 0.0), mins=(0.0, 0.0, 0.0), maxs=(0.0, 0.0, 0.0)):
    return (serial, classname, pos, angles, mins, maxs)


def decode(packet: bytes):
    assert len(packet) == 32, f"CF01 packet must be 32 bytes, got {len(packet)}"
    magic, mask, *pose = PACK.unpack(packet)
    assert magic == CF01_MAGIC
    return mask, pose


def resolve_verify_run() -> Path | None:
    host = os.environ.get("RB_HOST")
    if not host:
        local_sh = ROOT / ".local.sh"
        if local_sh.is_file():
            match = re.search(r"^(?:export\s+)?RB_HOST=(.+)$", local_sh.read_text(), re.MULTILINE)
            if match:
                host = match.group(1).strip().strip("'\"")
    if not host:
        return None
    run = Path(host) / "runs" / "verify_1798649898_587567"
    return run if (run / "frames.bin").is_file() and (run / "map.csv").is_file() else None


class CoffinCpuTests(unittest.TestCase):
    def test_no_proof_returns_empty_suffix(self):
        coffin = Coffin()
        self.assertEqual(coffin.suffix({}), b"")
        self.assertEqual(coffin.suffix(None), b"")
        # Wrong class at anchor.
        self.assertEqual(coffin.suffix({521: obj(639, "prop_physics", COFFIN_ANCHOR)}), b"")
        # Non-zero mismatched bounds at anchor.
        self.assertEqual(
            coffin.suffix({
                521: obj(639, "prop_dynamic", COFFIN_ANCHOR, COFFIN_ANGLES, OTHER_MINS, OTHER_MAXS),
            }),
            b"",
        )
        # Ambiguous candidates at anchor.
        self.assertEqual(
            coffin.suffix({
                521: obj(639, "prop_dynamic", COFFIN_ANCHOR, COFFIN_ANGLES, COFFIN_MINS, COFFIN_MAXS),
                522: obj(640, "prop_dynamic", COFFIN_ANCHOR, COFFIN_ANGLES, COFFIN_MINS, COFFIN_MAXS),
            }),
            b"",
        )
        # Dropped prop without coffin bounds cannot be guessed.
        self.assertEqual(
            coffin.suffix({521: obj(639, "prop_dynamic", (1410.0, -1760.0, 210.0))}),
            b"",
        )
        # Malformed / non-finite entry.
        self.assertEqual(
            coffin.suffix({521: obj(639, "prop_dynamic", (float("nan"), -1745.0, 372.0))}),
            b"",
        )
        # Cut event alone without coffin identification must not emit a suffix.
        self.assertTrue(coffin.event(CUT_EVENT))
        self.assertEqual(coffin.suffix({}), b"")

    def test_exact_event_matching_and_idempotency(self):
        coffin = Coffin()
        for near_miss in (
            b"tuto_cut_rope.ropeC1: tuto_inventory.game_text6b.relay.Trigger()",
            CUT_EVENT + b" ",
            b" " + CUT_EVENT,
            b"Input tuto_cut_rope.ropeC1: tuto_inventory.game_text6b.relay.Trigger()",
            b"input tuto_cut_rope.ropeC1: tuto_inventory.game_text6b.relay.Trigger",
            b"input : tuto_inventory.game_text6b.relay.Trigger()",
            "not-bytes",
        ):
            self.assertFalse(coffin.event(near_miss))

        self.assertTrue(coffin.event(CUT_EVENT + b"\r\n"))
        self.assertFalse(coffin.event(CUT_EVENT))
        coffin.reset()
        self.assertTrue(coffin.event(CUT_EVENT + b"\n"))

    def test_hanging_cut_fall_out_of_range_and_serial_change(self):
        coffin = Coffin()
        hanging = {
            521: obj(639, "prop_dynamic", COFFIN_ANCHOR, COFFIN_ANGLES, COFFIN_MINS, COFFIN_MAXS),
        }
        mask, pose = decode(coffin.suffix(hanging))
        self.assertEqual(mask, BIT_COFFIN | BIT_ROPE_C1)
        self.assertEqual(pose, [*COFFIN_ANCHOR, *COFFIN_ANGLES])

        # Exact cut event clears bit1 immediately even before the coffin moves.
        self.assertTrue(coffin.event(CUT_EVENT))
        mask, pose = decode(coffin.suffix(hanging))
        self.assertEqual(mask, BIT_COFFIN)
        self.assertEqual(pose, [*COFFIN_ANCHOR, *COFFIN_ANGLES])

        # Follow by (id, serial) during and after fall anywhere it moves.
        fallen_pos = (1412.5, -1768.25, 196.75)
        fallen_ang = (37.5, 91.25, -4.5)
        fallen = {
            521: obj(639, "prop_dynamic", fallen_pos, fallen_ang, COFFIN_MINS, COFFIN_MAXS),
        }
        mask, pose = decode(coffin.suffix(fallen))
        self.assertEqual(mask, BIT_COFFIN)
        for actual, expected in zip(pose, [*fallen_pos, *fallen_ang]):
            self.assertAlmostEqual(actual, expected, places=4)

        # Out of RB01 range: empty suffix, but identity is preserved on return.
        self.assertEqual(coffin.suffix({}), b"")
        mask, pose = decode(coffin.suffix(fallen))
        self.assertEqual(mask, BIT_COFFIN)
        for actual, expected in zip(pose, [*fallen_pos, *fallen_ang]):
            self.assertAlmostEqual(actual, expected, places=4)

        # Different serial or class on same entity ID drops the old binding.
        self.assertEqual(
            coffin.suffix({521: obj(640, "prop_dynamic", (1412.5, -1768.25, 196.75), fallen_ang, OTHER_MINS, OTHER_MAXS)}),
            b"",
        )
        coffin.reset()
        decode(coffin.suffix(hanging))
        self.assertEqual(
            coffin.suffix({521: obj(639, "prop_physics", (1412.5, -1768.25, 196.75), fallen_ang, COFFIN_MINS, COFFIN_MAXS)}),
            b"",
        )

    def test_reload_dropped_coffin_tracks_without_false_rope(self):
        coffin = Coffin()
        # Simulate save reload after drop: new entity id/serial, no console cut event.
        dropped_pos = (1409.5, -1762.0, 205.0)
        dropped_ang = (45.0, 90.0, 1.5)
        reloaded = {
            701: obj(812, "prop_dynamic", dropped_pos, dropped_ang, COFFIN_MINS, COFFIN_MAXS),
        }
        mask, pose = decode(coffin.suffix(reloaded))
        self.assertEqual(mask, BIT_COFFIN)
        self.assertFalse(mask & BIT_ROPE_C1)
        for actual, expected in zip(pose, [*dropped_pos, *dropped_ang]):
            self.assertAlmostEqual(actual, expected, places=4)

        # Rope must not reappear even if the coffin somehow returns near anchor.
        mask, _ = decode(
            coffin.suffix({701: obj(812, "prop_dynamic", COFFIN_ANCHOR, COFFIN_ANGLES, COFFIN_MINS, COFFIN_MAXS)})
        )
        self.assertEqual(mask, BIT_COFFIN)

        # Ambiguous bounds after reload must not guess.
        coffin.reset()
        ambiguous = {
            701: obj(812, "prop_dynamic", dropped_pos, dropped_ang, COFFIN_MINS, COFFIN_MAXS),
            702: obj(813, "prop_dynamic", (1415.0, -1750.0, 210.0), dropped_ang, COFFIN_MINS, COFFIN_MAXS),
        }
        self.assertEqual(coffin.suffix(ambiguous), b"")

        # Out-of-room bounds match must not be claimed.
        coffin.reset()
        far_away = {
            701: obj(812, "prop_dynamic", (0.0, 0.0, 0.0), dropped_ang, COFFIN_MINS, COFFIN_MAXS),
        }
        self.assertEqual(coffin.suffix(far_away), b"")

        # Reload with hanging coffin restores bit1.
        coffin.reset()
        mask, _ = decode(
            coffin.suffix({705: obj(900, "prop_dynamic", COFFIN_ANCHOR, COFFIN_ANGLES, COFFIN_MINS, COFFIN_MAXS)})
        )
        self.assertEqual(mask, BIT_COFFIN | BIT_ROPE_C1)

    def test_real_recording_verify_1798649898_587567(self):
        run = resolve_verify_run()
        if run is None:
            self.skipTest("RB_HOST/runs/verify_1798649898_587567 unavailable")

        coffin = Coffin()
        console_log = run / "console.log"
        if console_log.is_file():
            with console_log.open("rb") as handle:
                for raw in handle:
                    self.assertFalse(coffin.event(raw))

        present = 0
        absent = 0
        sample_with_coffin = None
        for _, _, level, objects in replay.frames(run):
            self.assertEqual(level, "L00")
            packet = coffin.suffix(objects)
            if 521 in objects and objects[521][0] == 639:
                present += 1
                if sample_with_coffin is None:
                    sample_with_coffin = objects
                mask, pose = decode(packet)
                self.assertEqual(mask, BIT_COFFIN | BIT_ROPE_C1)
                self.assertAlmostEqual(pose[0], 1410.0, places=2)
                self.assertAlmostEqual(pose[1], -1745.0, places=2)
                self.assertAlmostEqual(pose[2], 372.0, places=2)
                self.assertAlmostEqual(pose[4], 90.0, places=2)
            else:
                absent += 1
                self.assertEqual(packet, b"")

        self.assertEqual(present, 2938)
        self.assertEqual(absent, 550)
        self.assertEqual(coffin._tracked, (521, 639))

        # Verify post-drop reload on real frame entities with real coffin bounds.
        self.assertIsNotNone(sample_with_coffin)
        real_coffin = sample_with_coffin[521]
        reloaded_objects = {k: v for k, v in sample_with_coffin.items() if k != 521}
        reloaded_objects[612] = (
            999,
            real_coffin[1],
            (1410.0, -1760.0, 210.0),
            (42.0, 90.0, 0.0),
            real_coffin[4],
            real_coffin[5],
        )
        reloaded_coffin = Coffin()
        mask, pose = decode(reloaded_coffin.suffix(reloaded_objects))
        self.assertEqual(mask, BIT_COFFIN)
        self.assertEqual(reloaded_coffin._tracked, (612, 999))
        self.assertAlmostEqual(pose[2], 210.0, places=3)


if __name__ == "__main__":
    unittest.main()
