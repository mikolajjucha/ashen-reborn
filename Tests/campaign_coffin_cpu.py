#!/usr/bin/env python3
"""CPU-only integration tests for CF01 coffin routing in Bridge/campaign.py."""
from __future__ import annotations

import struct
import sys
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Bridge"))

from campaign import Campaign  # noqa: E402
from coffin import BIT_COFFIN, BIT_ROPE_C1, CF01_MAGIC  # noqa: E402

CF01_PACK = struct.Struct("<4sI6f")
CAMERA = (0.0, 0.0, 0.0, 0.0, 0.0, 0.0)
CUT_EVENT = b"input tuto_cut_rope.ropeC1: tuto_inventory.game_text6b.relay.Trigger()"
COFFIN_ANCHOR = (1410.0, -1745.0, 372.0)
COFFIN_ANGLES = (0.0, 90.0, 0.0)
COFFIN_MINS = (-131.5628204345703, -33.935691833496094, -25.836318969726562)
COFFIN_MAXS = (0.0, 33.93568420410156, 29.39242935180664)


def obj(
    serial: int,
    classname: str,
    pos: tuple[float, float, float],
    angles: tuple[float, float, float] = (0.0, 0.0, 0.0),
    mins: tuple[float, float, float] = (0.0, 0.0, 0.0),
    maxs: tuple[float, float, float] = (0.0, 0.0, 0.0),
):
    return (serial, classname, pos, angles, mins, maxs)


def unpack_cf01(packet: bytes):
    assert len(packet) >= 32 and packet[-32:-28] == CF01_MAGIC
    magic, mask, *pose = CF01_PACK.unpack(packet[-32:])
    assert magic == CF01_MAGIC
    return mask, pose


class CampaignCoffinCpuTests(unittest.TestCase):
    def setUp(self) -> None:
        self.campaign = Campaign()
        self.now_ns = time.monotonic_ns()
        self.q = 0

    def spawn(self, level: bytes = b"l00", with_load: bool = True) -> None:
        if with_load:
            self.now_ns += 1_000_000
            self.campaign.event(b"Loading game from SAVE r96guards", self.now_ns)
        self.now_ns += 1_000_000
        self.campaign.event(b"Spawn Server " + level, self.now_ns)

    def encode(self, entities: dict, magic: bytes = b"RB01") -> bytes | None:
        self.q += 1
        self.now_ns += 1_000_000
        return self.campaign.encode_live(
            self.now_ns,
            self.q,
            self.q * 16,
            entities,
            magic,
            CAMERA,
            self.now_ns,
            self.now_ns + 1_000_000,
        )

    def test_cf01_appended_after_ch01_on_l00_and_absent_on_l01a(self) -> None:
        self.spawn(b"l00")
        entities = {
            1: obj(1, "player", (0.0, 0.0, 0.0)),
            2: obj(2, "func_door", (-648.0, -2693.0, 352.0)),
            3: obj(3, "prop_dynamic", (825.604, -2278.0, 354.696)),
            4: obj(4, "prop_dynamic", (249.073, -2453.0, 25.806)),
            5: obj(5, "prop_door_free_rotating", (1412.26, -2236.16, 190.0)),
            6: obj(6, "weapon_arxsword", (1424.0, -2223.0, 182.0)),
            521: obj(639, "prop_dynamic", COFFIN_ANCHOR, COFFIN_ANGLES, COFFIN_MINS, COFFIN_MAXS),
        }
        packet = self.encode(entities, b"RB01")
        self.assertIsNotNone(packet)
        self.assertEqual(len(packet), 12 + 68 + 8 + 32 + 80 + 56 + 32)
        self.assertEqual(packet[-88:-84], b"CH01")
        self.assertEqual(packet[-32:-28], CF01_MAGIC)
        mask, pose = unpack_cf01(packet)
        self.assertEqual(mask, BIT_COFFIN | BIT_ROPE_C1)
        for actual, expected in zip(pose, COFFIN_ANCHOR + COFFIN_ANGLES):
            self.assertAlmostEqual(actual, expected, delta=0.001)

        self.spawn(b"l01_a")
        self.assertIsNone(self.campaign.console_input(CUT_EVENT))
        chapter = self.encode(entities, b"RB1A")
        self.assertIsNotNone(chapter)
        self.assertNotIn(CF01_MAGIC, chapter)
        self.assertEqual(len(chapter), 12 + 68)

    def test_confirmed_cut_event_clears_rope_bit_and_is_l00_oneshot(self) -> None:
        # Before spawn, cut input is ignored.
        self.assertIsNone(self.campaign.console_input(CUT_EVENT))

        self.spawn(b"l00")
        hanging = {
            1: obj(1, "player", (0.0, 0.0, 0.0)),
            521: obj(639, "prop_dynamic", COFFIN_ANCHOR, COFFIN_ANGLES, COFFIN_MINS, COFFIN_MAXS),
        }
        before = self.encode(hanging)
        self.assertIsNotNone(before)
        mask, _ = unpack_cf01(before)
        self.assertEqual(mask, BIT_COFFIN | BIT_ROPE_C1)

        # Near-miss lines do not trigger rope cut.
        self.assertIsNone(self.campaign.console_input(CUT_EVENT + b" "))
        self.assertIsNone(self.campaign.console_input(b"input : tuto_inventory.game_text6b.relay.Trigger()"))
        still_hanging = self.encode(hanging)
        self.assertEqual(unpack_cf01(still_hanging)[0], BIT_COFFIN | BIT_ROPE_C1)

        # Exact confirmation is accepted once (works with CRLF too).
        self.assertEqual(self.campaign.console_input(CUT_EVENT + b"\r\n"), "coffin-rope-cut")
        self.assertIsNone(self.campaign.console_input(CUT_EVENT))
        after_cut = self.encode(hanging)
        self.assertIsNotNone(after_cut)
        self.assertEqual(unpack_cf01(after_cut)[0], BIT_COFFIN)

    def test_reset_on_load_and_spawn_clears_identity_and_cut_state(self) -> None:
        self.spawn(b"l00")
        hanging = {
            1: obj(1, "player", (0.0, 0.0, 0.0)),
            521: obj(639, "prop_dynamic", COFFIN_ANCHOR, COFFIN_ANGLES, COFFIN_MINS, COFFIN_MAXS),
        }
        dropped_no_bounds = {
            1: obj(1, "player", (0.0, 0.0, 0.0)),
            521: obj(639, "prop_dynamic", (1410.0, -1760.0, 210.0), (15.0, 90.0, 0.0)),
        }
        self.assertEqual(unpack_cf01(self.encode(hanging))[0], BIT_COFFIN | BIT_ROPE_C1)
        self.assertEqual(self.campaign.console_input(CUT_EVENT), "coffin-rope-cut")
        self.assertEqual(unpack_cf01(self.encode(dropped_no_bounds))[0], BIT_COFFIN)

        # Reset via Loading game from SAVE + Spawn Server l00.
        self.now_ns += 1_000_000
        self.campaign.event(b"Loading game from SAVE r96guards", self.now_ns)
        self.assertIsNone(self.campaign.console_input(CUT_EVENT))
        self.spawn(b"l00", with_load=False)

        # Tracked identity was cleared: dropped prop without bounds emits no CF01.
        no_proof = self.encode(dropped_no_bounds)
        self.assertIsNotNone(no_proof)
        self.assertNotIn(CF01_MAGIC, no_proof)

        # Cut state was cleared: hanging coffin at anchor restores BIT_ROPE_C1.
        rearmed = self.encode(hanging)
        self.assertEqual(unpack_cf01(rearmed)[0], BIT_COFFIN | BIT_ROPE_C1)

        # Direct Spawn Server l00 (without preceding Loading line) also resets.
        self.assertEqual(self.campaign.console_input(CUT_EVENT), "coffin-rope-cut")
        self.assertEqual(unpack_cf01(self.encode(hanging))[0], BIT_COFFIN)
        self.spawn(b"l00", with_load=False)
        self.assertNotIn(CF01_MAGIC, self.encode(dropped_no_bounds))
        self.assertEqual(unpack_cf01(self.encode(hanging))[0], BIT_COFFIN | BIT_ROPE_C1)

    def test_no_cf01_without_coffin_proof_on_l00(self) -> None:
        self.spawn(b"l00")
        only_player = {1: obj(1, "player", (0.0, 0.0, 0.0))}
        packet = self.encode(only_player)
        self.assertIsNotNone(packet)
        self.assertNotIn(CF01_MAGIC, packet)
        self.assertEqual(len(packet), 12 + 68)

        self.assertEqual(self.campaign.console_input(CUT_EVENT), "coffin-rope-cut")
        after = self.encode(only_player)
        self.assertIsNotNone(after)
        self.assertNotIn(CF01_MAGIC, after)


if __name__ == "__main__":
    unittest.main()
