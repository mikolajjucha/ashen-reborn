#!/usr/bin/env python3
"""CPU-only integration tests for UN01 npc_undead routing in Bridge/campaign.py."""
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
from undead import UN01_MAGIC, UNDEAD_ANCHOR, UNDEAD_BSP_YAW  # noqa: E402

CF01_PACK = struct.Struct("<4sI6f")
UN01_PACK = struct.Struct("<4sii4f")
CAMERA = (0.0, 0.0, 0.0, 0.0, 0.0, 0.0)
COFFIN_ANCHOR = (1410.0, -1745.0, 372.0)
COFFIN_ANGLES = (0.0, 90.0, 0.0)
COFFIN_MINS = (-131.5628204345703, -33.935691833496094, -25.836318969726562)
COFFIN_MAXS = (0.0, 33.93568420410156, 29.39242935180664)
UNDEAD_MINS = (-13.0, -13.0, 0.0)
UNDEAD_MAXS = (13.0, 13.0, 72.0)


def obj(
    serial: int,
    classname: str,
    pos: tuple[float, float, float],
    angles: tuple[float, float, float] = (0.0, 0.0, 0.0),
    mins: tuple[float, float, float] = (0.0, 0.0, 0.0),
    maxs: tuple[float, float, float] = (0.0, 0.0, 0.0),
):
    return (serial, classname, pos, angles, mins, maxs)


def unpack_un01(packet: bytes):
    assert len(packet) >= 28 and packet[-28:-24] == UN01_MAGIC
    magic, entity_id, serial, x, y, z, yaw = UN01_PACK.unpack(packet[-28:])
    assert magic == UN01_MAGIC
    return entity_id, serial, (x, y, z), yaw


class CampaignUndeadCpuTests(unittest.TestCase):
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

    def test_un01_after_cf01_with_coffin_on_l00_and_absent_on_l01a(self) -> None:
        self.spawn(b"l00")
        entities = {
            1: obj(1, "player", (0.0, 0.0, 0.0)),
            2: obj(448, "npc_undead", UNDEAD_ANCHOR, (0.0, 0.0, 0.0), UNDEAD_MINS, UNDEAD_MAXS),
            3: obj(2, "func_door", (-648.0, -2693.0, 352.0)),
            4: obj(3, "prop_dynamic", (825.604, -2278.0, 354.696)),
            5: obj(4, "prop_dynamic", (249.073, -2453.0, 25.806)),
            6: obj(5, "prop_door_free_rotating", (1412.26, -2236.16, 190.0)),
            7: obj(6, "weapon_arxsword", (1424.0, -2223.0, 182.0)),
            521: obj(639, "prop_dynamic", COFFIN_ANCHOR, COFFIN_ANGLES, COFFIN_MINS, COFFIN_MAXS),
        }
        packet = self.encode(entities, b"RB01")
        self.assertIsNotNone(packet)
        self.assertEqual(len(packet), 12 + 68 + 8 + 32 + 80 + 56 + 32 + 28)
        self.assertEqual(packet[-116:-112], b"CH01")
        self.assertEqual(packet[-60:-56], CF01_MAGIC)
        self.assertEqual(packet[-28:-24], UN01_MAGIC)

        cf_magic, cf_mask, *_ = CF01_PACK.unpack(packet[-60:-28])
        self.assertEqual(cf_magic, CF01_MAGIC)
        self.assertEqual(cf_mask, BIT_COFFIN | BIT_ROPE_C1)

        eid, serial, pos, yaw = unpack_un01(packet)
        self.assertEqual((eid, serial), (2, 448))
        for actual, expected in zip(pos, UNDEAD_ANCHOR):
            self.assertAlmostEqual(actual, expected, delta=0.001)
        self.assertAlmostEqual(yaw, UNDEAD_BSP_YAW, delta=0.001)

        # On L01_A, neither CF01 nor UN01 is emitted.
        self.spawn(b"l01_a")
        chapter = self.encode(entities, b"RB1A")
        self.assertIsNotNone(chapter)
        self.assertNotIn(CF01_MAGIC, chapter)
        self.assertNotIn(UN01_MAGIC, chapter)
        self.assertEqual(len(chapter), 12 + 68)

    def test_un01_without_coffin_on_l00(self) -> None:
        self.spawn(b"l00")
        entities = {
            1: obj(1, "player", (0.0, 0.0, 0.0)),
            2: obj(448, "npc_undead", (1408.0, -1050.2, 0.03125), (0.0, 0.0, 0.0), UNDEAD_MINS, UNDEAD_MAXS),
        }
        packet = self.encode(entities)
        self.assertIsNotNone(packet)
        self.assertNotIn(CF01_MAGIC, packet)
        self.assertEqual(len(packet), 12 + 68 + 28)
        eid, serial, pos, yaw = unpack_un01(packet)
        self.assertEqual((eid, serial), (2, 448))
        self.assertAlmostEqual(pos[2], 0.03125, delta=0.001)
        self.assertAlmostEqual(yaw, UNDEAD_BSP_YAW, delta=0.001)

    def test_out_of_range_and_disappearance_omit_un01(self) -> None:
        self.spawn(b"l00")
        far_pos = (1450.0, -980.0, 0.0)
        only_player = {1: obj(1, "player", (0.0, 0.0, 0.0))}

        # Untracked undead outside anchor range emits no UN01.
        untracked = {
            1: obj(1, "player", (0.0, 0.0, 0.0)),
            2: obj(448, "npc_undead", far_pos, (0.0, 0.0, 0.0), UNDEAD_MINS, UNDEAD_MAXS),
        }
        pkt = self.encode(untracked)
        self.assertIsNotNone(pkt)
        self.assertNotIn(UN01_MAGIC, pkt)
        self.assertEqual(len(pkt), 12 + 68)

        # Confirm at anchor, then leave range (absent from RB01 sample).
        anchored = {
            1: obj(1, "player", (0.0, 0.0, 0.0)),
            2: obj(448, "npc_undead", UNDEAD_ANCHOR, (0.0, 0.0, 0.0), UNDEAD_MINS, UNDEAD_MAXS),
        }
        self.assertEqual(unpack_un01(self.encode(anchored))[:2], (2, 448))

        absent = self.encode(only_player)
        self.assertIsNotNone(absent)
        self.assertNotIn(UN01_MAGIC, absent)
        self.assertEqual(len(absent), 12 + 68)

        # Same (entity_id, serial) returning away from anchor resumes tracking.
        returned = self.encode(untracked)
        self.assertIsNotNone(returned)
        eid, serial, pos, yaw = unpack_un01(returned)
        self.assertEqual((eid, serial), (2, 448))
        for actual, expected in zip(pos, far_pos):
            self.assertAlmostEqual(actual, expected, delta=0.001)
        self.assertAlmostEqual(yaw, UNDEAD_BSP_YAW, delta=0.001)

    def test_identity_change_requires_anchor_reconfirmation(self) -> None:
        self.spawn(b"l00")
        moved = (1440.0, -1010.0, 0.0)
        eid, serial, pos, yaw = unpack_un01(
            self.encode({
                1: obj(1, "player", (0.0, 0.0, 0.0)),
                2: obj(448, "npc_undead", UNDEAD_ANCHOR, (0.0, -45.0, 0.0), UNDEAD_MINS, UNDEAD_MAXS),
            })
        )
        self.assertEqual((eid, serial), (2, 448))
        for actual, expected in zip(pos, UNDEAD_ANCHOR):
            self.assertAlmostEqual(actual, expected, delta=0.001)
        self.assertAlmostEqual(yaw, -45.0, delta=0.001)

        # Serial change on same slot away from anchor drops binding.
        dropped = self.encode({
            1: obj(1, "player", (0.0, 0.0, 0.0)),
            2: obj(449, "npc_undead", moved, (0.0, 0.0, 0.0), UNDEAD_MINS, UNDEAD_MAXS),
        })
        self.assertIsNotNone(dropped)
        self.assertNotIn(UN01_MAGIC, dropped)

        # Re-confirmation at anchor with new serial binds and resets live-yaw state.
        rebound = self.encode({
            1: obj(1, "player", (0.0, 0.0, 0.0)),
            2: obj(449, "npc_undead", UNDEAD_ANCHOR, (0.0, 0.0, 0.0), UNDEAD_MINS, UNDEAD_MAXS),
        })
        self.assertIsNotNone(rebound)
        eid, serial, _, yaw = unpack_un01(rebound)
        self.assertEqual((eid, serial), (2, 449))
        self.assertAlmostEqual(yaw, UNDEAD_BSP_YAW, delta=0.001)

        # Classname change on same slot drops binding.
        self.assertNotIn(
            UN01_MAGIC,
            self.encode({
                1: obj(1, "player", (0.0, 0.0, 0.0)),
                2: obj(449, "prop_physics", moved),
            }),
        )
        self.assertNotIn(
            UN01_MAGIC,
            self.encode({
                1: obj(1, "player", (0.0, 0.0, 0.0)),
                2: obj(449, "npc_undead", moved, (0.0, 0.0, 0.0), UNDEAD_MINS, UNDEAD_MAXS),
            }),
        )

        # Replacement on another entity ID binds only when confirmed at anchor.
        self.assertEqual(
            unpack_un01(
                self.encode({
                    1: obj(1, "player", (0.0, 0.0, 0.0)),
                    2: obj(450, "npc_undead", UNDEAD_ANCHOR, (0.0, 0.0, 0.0), UNDEAD_MINS, UNDEAD_MAXS),
                })
            )[:2],
            (2, 450),
        )
        self.assertNotIn(
            UN01_MAGIC,
            self.encode({
                1: obj(1, "player", (0.0, 0.0, 0.0)),
                7: obj(500, "npc_undead", moved, (0.0, 0.0, 0.0), UNDEAD_MINS, UNDEAD_MAXS),
            }),
        )
        self.assertEqual(
            unpack_un01(
                self.encode({
                    1: obj(1, "player", (0.0, 0.0, 0.0)),
                    7: obj(500, "npc_undead", UNDEAD_ANCHOR, (0.0, 0.0, 0.0), UNDEAD_MINS, UNDEAD_MAXS),
                })
            )[:2],
            (7, 500),
        )

    def test_reset_on_load_and_spawn_clears_identity_and_live_yaw(self) -> None:
        self.spawn(b"l00")
        moved = (1445.0, -1005.0, 0.0)
        anchored_live = {
            1: obj(1, "player", (0.0, 0.0, 0.0)),
            2: obj(448, "npc_undead", UNDEAD_ANCHOR, (0.0, 15.0, 0.0), UNDEAD_MINS, UNDEAD_MAXS),
        }
        anchored_zero = {
            1: obj(1, "player", (0.0, 0.0, 0.0)),
            2: obj(448, "npc_undead", UNDEAD_ANCHOR, (0.0, 0.0, 0.0), UNDEAD_MINS, UNDEAD_MAXS),
        }
        away = {
            1: obj(1, "player", (0.0, 0.0, 0.0)),
            2: obj(448, "npc_undead", moved, (0.0, 0.0, 0.0), UNDEAD_MINS, UNDEAD_MAXS),
        }

        # Establish tracking and live yaw.
        self.assertAlmostEqual(unpack_un01(self.encode(anchored_live))[3], 15.0, delta=0.001)
        self.assertAlmostEqual(unpack_un01(self.encode(away))[3], 0.0, delta=0.001)

        # Reset via Loading game from SAVE + Spawn Server l00.
        self.spawn(b"l00", with_load=True)
        self.assertNotIn(UN01_MAGIC, self.encode(away))
        self.assertAlmostEqual(unpack_un01(self.encode(anchored_zero))[3], UNDEAD_BSP_YAW, delta=0.001)

        # Direct Spawn Server l00 (without preceding Loading line) also resets.
        self.assertAlmostEqual(unpack_un01(self.encode(anchored_live))[3], 15.0, delta=0.001)
        self.spawn(b"l00", with_load=False)
        self.assertNotIn(UN01_MAGIC, self.encode(away))
        self.assertAlmostEqual(unpack_un01(self.encode(anchored_zero))[3], UNDEAD_BSP_YAW, delta=0.001)

    def test_verify_recording_undead_start_hides_chest_sword(self) -> None:
        import os

        rb_host = os.getenv("RB_HOST")
        if not rb_host:
            self.skipTest("RB_HOST not set")
        frames_path = Path(rb_host) / "runs/verify_1798651695_607117/frames.bin"
        if not frames_path.is_file():
            self.skipTest(f"Recording not found: {frames_path}")

        sys.path.insert(0, str(ROOT / "Unreal/Content/Python"))
        import rb_wire as rb

        campaign = Campaign(undead_start=True)
        baseline = Campaign()
        now_ns = 1_000_000_000
        for inst in (campaign, baseline):
            inst.event(b"Loading game from SAVE\\autosave.sav...", now_ns)
            inst.event(b"Spawn Server l00", now_ns + 1_000)

        masks: dict[int, int] = {}
        seen_q50 = False
        un01_count = 0
        for t, (q, ms, objs) in rb.replay(frames_path):
            if 0 not in objs:
                continue
            cam = (*objs[0][2], *objs[0][3])
            raw_objs = {k: v for k, v in objs.items() if k != 0}
            sample_ns = max(now_ns + 2_000, t)
            pkt = campaign.encode_live(sample_ns, q, ms, raw_objs, b"RB01", cam, sample_ns, sample_ns)
            self.assertIsNotNone(pkt)
            base_pkt = baseline.encode_live(sample_ns, q, ms, raw_objs, b"RB01", cam, sample_ns, sample_ns)
            self.assertIsNotNone(base_pkt)

            if b"CH01" in pkt:
                mask = struct.unpack_from("<I", pkt, pkt.index(b"CH01") + 4)[0]
            else:
                mask = 0
            masks[mask] = masks.get(mask, 0) + 1
            if UN01_MAGIC in pkt:
                un01_count += 1

            if q == 50:
                seen_q50 = True
                self.assertIn(111, raw_objs)
                self.assertEqual(raw_objs[111][1], "weapon_arxsword")
                self.assertIn(746, raw_objs)
                self.assertEqual(raw_objs[746][1], "weapon_arxsword")
                self.assertEqual(mask, 1)
                self.assertEqual(struct.unpack_from("<I", base_pkt, base_pkt.index(b"CH01") + 4)[0], 3)
                flags = struct.unpack_from("<I", pkt, 12 + 60)[0]
                self.assertFalse(flags & (1 << 1))
                self.assertTrue(flags & (1 << 5))
                self.assertFalse(flags & (1 << 16))

        self.assertTrue(seen_q50)
        self.assertEqual(set(masks.keys()), {0, 1})
        self.assertGreater(masks[1], 0)
        self.assertGreater(un01_count, 0)


if __name__ == "__main__":
    unittest.main()
