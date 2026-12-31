#!/usr/bin/env python3
"""CPU-only regression tests for CH01 chest observations and AR04 routing."""
import struct
import sys
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Bridge"))
from chest import ChestProps  # noqa: E402
from campaign import Campaign  # noqa: E402

PACK = struct.Struct("<4sI12f")
CAMERA = (0, 0, 0, 0, 0, 0)


def obj(serial, classname, pos, angles=(0, 0, 0)):
    return (serial, classname, pos, angles, (0, 0, 0), (0, 0, 0))


def unpack(packet):
    assert len(packet) >= 56 and packet[-56:-52] == b"CH01"
    return PACK.unpack(packet[-56:])


class ChestCpuTests(unittest.TestCase):
    def test_no_objects_or_out_of_radius_objects_have_no_suffix(self):
        chest = ChestProps()
        self.assertEqual(chest.encode({}), b"")
        self.assertEqual(chest.encode({1: obj(1, "prop_door_free_rotating", (1416.27, -2236.16, 190))}), b"")
        self.assertEqual(chest.encode({2: obj(1, "weapon_arxsword", (1432.01, -2223, 182))}), b"")

    def test_door_and_sword_poses_use_mask_bits_and_zero_missing_pose(self):
        chest = ChestProps()
        door = (1412.26, -2236.16, 190, 12, 34, 56)
        sword = (1424, -2223, 182, -1, 2, -3)
        magic, mask, *pose = unpack(chest.encode({
            9: obj(1, "prop_door_free_rotating", door[:3], door[3:]),
            3: obj(1, "weapon_arxsword", sword[:3], sword[3:]),
        }))
        self.assertEqual(magic, b"CH01")
        self.assertEqual(mask, 3)
        for actual, expected in zip(pose, door + sword):
            self.assertAlmostEqual(actual, expected, delta=0.001)

        magic, mask, *pose = unpack(chest.encode({
            4: obj(1, "weapon_arxsword", sword[:3], sword[3:]),
        }))
        self.assertEqual((magic, mask), (b"CH01", 2))
        self.assertEqual(pose[:6], [0.0] * 6)
        self.assertEqual(pose[6:], list(sword))

    def test_pickup_trigger_hides_sword_until_new_generation_and_only_l00(self):
        campaign = Campaign()
        now = time.monotonic_ns()
        campaign.event(b"Spawn Server l00", now)
        sword = {9: obj(1, "weapon_arxsword", (1424, -2223, 182))}
        self.assertEqual(campaign.chest.encode(sword)[0:4], b"CH01")
        self.assertEqual(campaign.console_input(
            b"input : tuto_inventory.game_text2b.relay.Trigger()"), "chest-sword-picked-up")
        self.assertIsNone(campaign.console_input(
            b"input : tuto_inventory.game_text2b.relay.Trigger()"))
        self.assertEqual(campaign.chest.encode(sword), b"")
        campaign.event(b"Spawn Server l00", now + 1)
        self.assertTrue(campaign.chest.sword_enabled)
        self.assertEqual(campaign.chest.encode(sword)[0:4], b"CH01")
        campaign.event(b"Spawn Server l01_a", now + 2)
        self.assertIsNone(campaign.console_input(
            b"input : tuto_inventory.game_text2b.relay.Trigger()"))

    def test_ch01_follows_existing_suffixes_and_is_l00_only(self):
        campaign = Campaign()
        now = time.monotonic_ns()
        campaign.event(b"Spawn Server l00", now)
        # GT01, PL01 and TN01 candidates plus the two chest props.
        entities = {
            1: obj(1, "player", (0, 0, 0)),
            2: obj(2, "func_door", (-648, -2693, 352)),
            3: obj(3, "prop_dynamic", (825.604, -2278, 354.696)),
            4: obj(4, "prop_dynamic", (249.073, -2453, 25.806)),
            5: obj(5, "prop_door_free_rotating", (1412.26, -2236.16, 190)),
            6: obj(6, "weapon_arxsword", (1424, -2223, 182)),
        }
        packet = campaign.encode_live(10, 1, 16, entities, b"RB01", CAMERA,
                                      now + 1, now + 2)
        self.assertIsNotNone(packet)
        self.assertEqual(packet[-56:-52], b"CH01")
        self.assertEqual(len(packet), 12 + 68 + 8 + 32 + 80 + 56)
        campaign.event(b"Spawn Server l01_a", now + 3)
        chapter = campaign.encode_live(11, 2, 32, entities, b"RB1A", CAMERA,
                                       now + 4, now + 5)
        self.assertIsNotNone(chapter)
        self.assertNotIn(b"CH01", chapter)


if __name__ == "__main__":
    unittest.main()
