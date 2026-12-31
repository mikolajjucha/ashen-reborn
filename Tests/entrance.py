"""CPU checks for L00 entrance state and the AR04/AR03 flags contract."""
import os
from pathlib import Path
import struct
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'Bridge'))
from campaign import Campaign
from entrance import Entrance, ENTRANCE_MASK
from replay import frames

KEY, DOOR, LOCK = 1 << 16, 1 << 17, 1 << 25
POINT = (-647, -4100.87, 232)


def scene(dx=0, angle=0, serial=7):
    return {
        1: (1, 'player', (-648, -3900, 192), (0, 0, 0)),
        10: (serial, 'prop_physics', POINT, (0, angle, 0)),
        11: (serial, 'func_door', (-638.86+dx, -3790.98, 352), (0, 0, 0)),
        12: (serial, 'func_door_rotating', (-647.5+dx, -3800, 240.5), (0, 0, angle)),
    }


def encode(campaign, q, objects, magic=b'RB01'):
    camera = (*objects[1][2], 0, 90, 0)
    return campaign.encode_live(q, q, q*16, objects, magic, camera, q, q)


def flags(packet):
    return struct.unpack_from('<I', packet, 12+60)[0]


class EntranceTests(unittest.TestCase):
    def test_radius_and_missing(self):
        tracker = Entrance()
        for distance, expected in [(951, 0), (950, KEY), (951, 0), (949, KEY)]:
            data = scene()
            data[1] = (1, 'player', (POINT[0]-distance, *POINT[1:]), (0, 0, 0))
            self.assertEqual(tracker.encode(data), expected)
        self.assertEqual(tracker.encode({}), 0)
        self.assertEqual(tracker.encode(scene()), KEY | DOOR | LOCK)
        self.assertEqual(tracker.encode({1: scene()[1]}), 0)

    def test_ambiguity_class_and_serial(self):
        tracker = Entrance()
        duplicate = scene()
        duplicate[20] = duplicate[10]
        self.assertFalse(tracker.encode(duplicate) & KEY)
        tracker.encode(scene())
        changed = scene(32, 90, serial=8)
        changed[10] = (7, 'prop_dynamic', POINT, (0, 0, 0))
        self.assertEqual(tracker.encode(changed), DOOR | 32 << 18 | LOCK | 31 << 26)
        self.assertEqual(tracker.encode(scene(serial=8)), KEY | DOOR | LOCK)
        self.assertEqual(tracker.key, (10, 8))
        self.assertEqual(tracker.door, (11, 8))
        self.assertEqual(tracker.lock[:2], (12, 8))

    def test_turn_slide_and_reset(self):
        tracker = Entrance()
        self.assertEqual(ENTRANCE_MASK, 0x7fff0000)
        # 350 is -10 from the BSP base (0,0,0): 10 degrees -> 3 steps.
        self.assertEqual(tracker.encode(scene(angle=350)), KEY | DOOR | LOCK | 3 << 26)
        for dx, angle, step in [(0, 35, 12), (21, 80, 28), (64, 80, 28)]:
            data = scene(dx, angle)
            del data[10]
            self.assertEqual(tracker.encode(data), DOOR | LOCK | dx << 18 | step << 26)
        tracker.reset()
        self.assertEqual((tracker.key, tracker.door, tracker.lock), (None, None, None))

    def test_partial_door_positions_and_ambiguous_or_foreign_entities(self):
        for dx in (1, 17, 32, 63, 64):
            tracker = Entrance()
            data = scene(dx, 90)
            del data[10]
            expected_shift = round(dx)
            self.assertEqual(tracker.encode(data), DOOR | expected_shift << 18 | LOCK | 31 << 26, dx)

        tracker = Entrance()
        ambiguous = scene(32, 90)
        ambiguous[20] = (8, 'func_door', (-620, -3790.98, 352), (0, 0, 0))
        self.assertFalse(tracker.encode(ambiguous) & DOOR)
        foreign = scene(64, 90)
        foreign[11] = (7, 'prop_dynamic', (-574.86, -3790.98, 352), (0, 0, 0))
        foreign[12] = (7, 'func_door_rotating', (-583.5, -3800, 240.5), (0, 0, 90))
        self.assertEqual(tracker.encode(foreign), KEY)

    def test_first_sample_after_reset_rotated_no_shift(self):
        tracker = Entrance()
        tracker.reset()
        data = scene(0, 45)
        del data[10]
        # 45 degrees from BSP base (0,0,0) -> 16 steps, despite no shift.
        self.assertEqual(tracker.encode(data), DOOR | LOCK | 16 << 26)

    def test_campaign(self):
        c = Campaign()
        c.event('Spawn Server L00', 0)
        data = scene()
        data[326] = (10, 'prop_dynamic', (0, 0, -230), (0, 0, 0))
        packet = encode(c, 1, data)
        self.assertEqual(struct.unpack_from('<4sII4s', packet), (b'AR04', 0, 1, b'AR03'))
        self.assertEqual(flags(packet), KEY | DOOR | LOCK | 16 | 184 << 8)
        self.assertEqual(flags(encode(c, 2, scene(64, 90))), KEY | DOOR | LOCK | 64 << 18 | 31 << 26)
        c.event('Loading game from SAVE', 3)
        self.assertIsNone(encode(c, 3, data))
        self.assertIsNone(c.entrance.door)
        c.event('Spawn Server L00', 4)
        self.assertEqual(flags(encode(c, 4, data)), flags(packet))
        c.event('Spawn Server L01_A: [info_landmark_L00]', 5)
        self.assertIsNone(c.entrance.key)
        self.assertIsNone(encode(c, 5, data))
        self.assertEqual(flags(encode(c, 5, data, b'RB1A')), 2)
        self.assertIsNone(c.entrance.lock)

    def test_first_sample_after_open_door_save(self):
        c = Campaign()
        c.event('Spawn Server L00', 0)
        data = scene(64, 90)
        del data[10]
        self.assertEqual(flags(encode(c, 1, data)), DOOR | 64 << 18 | LOCK | 31 << 26)

    def test_archived_approach(self):
        if not os.getenv('RB_HOST') and not (ROOT/'.local.sh').is_file():
            self.skipTest('No local RB_HOST configured')
        host = os.getenv('RB_HOST') or subprocess.check_output(
            ['bash', '-ec', 'source .local.sh; printf "%s" "${RB_HOST:?}"'], cwd=ROOT, text=True)
        root = Path(host).resolve()
        self.assertTrue((root/'.ashen-l00-sandbox').is_file())
        path = root/'runs/verify_1798639738_476878'
        if not path.exists():
            self.skipTest('Local reference recording unavailable')
        for file in ('frames.bin', 'map.csv'):
            self.assertEqual((path/file).resolve(), path/file)
        c = Campaign()
        c.event('Spawn Server L00', 0)
        tracker = Entrance()
        visible = []
        sent = 0
        for t, q, level, obj in frames(path):
            self.assertEqual(level, 'L00')
            expected = KEY if 457 in obj else 0
            self.assertEqual(tracker.encode(obj), expected, q)
            if expected:
                visible.append(q)
            if 0 in obj:
                packet = c.encode_live(t, q, 0, obj, b'RB01', (*obj[0][2], *obj[0][3]), t, t)
                self.assertEqual(flags(packet) & 0xffff0000, expected, q)
                sent += bool(expected)
        self.assertEqual(visible, list(range(3219, 4104)))
        self.assertEqual(tracker.key, (457, 541))
        self.assertGreater(sent, 0)


if __name__ == '__main__':
    unittest.main()
