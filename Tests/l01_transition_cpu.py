"""CPU: syntetyczny strumień L00 -> zmiana mapy -> L01_A -> autozapis."""
import os
import struct
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Bridge"))
from campaign import Campaign  # noqa: E402
from manual_l00 import ManualL00  # noqa: E402

FEET = [-1866.0, -5728.0, 93.0]
EYES = (-1866.0, -5728.0, 163.0, 0.0, 90.0, 0.0)
OLD_L00 = (2429.0, 2504.0, -5101.0, 0.0, 0.0, 0.0)


def objects(feet=FEET):
    return {1: (1, "player", list(feet), [0.0] * 3, [-16.0, -16.0, 0.0], [16.0, 16.0, 72.0])}


class Transition(unittest.TestCase):
    def setUp(self):
        env = {"RB_MANUAL_L00": "1", "RB_PLAY": "1", "RB_CAMPAIGN": "1", "RB_VERIFY": "0"}
        with patch.dict(os.environ, env):
            self.campaign = Campaign()  # bez bramki startu L00
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.manual = ManualL00(self.tmp.name)
        self.now = time.monotonic_ns()

    def line(self, raw):
        self.now += 1_000_000
        self.campaign.event(raw, self.now)
        change = self.campaign.console_input(raw)
        self.manual.console(raw, change, self.campaign, True)

    def packet(self, q, magic, camera):
        self.now += 20_000_000
        return self.campaign.encode_live(self.now, q, q * 16, objects(), magic,
                                         camera, self.now, self.now)

    def hint(self):
        return Path(self.tmp.name, "l00-hint.txt").read_text().split("|")

    def test_l00_to_l01_a_and_autosave(self):
        self.line(b"Spawn Server l00")
        first = self.packet(1, b"RB01", EYES)
        self.assertEqual(struct.unpack_from("<4sII", first), (b"AR04", 0, 1))
        self.line(b"Spawn Server L01_A: [info_landmark_L00]")
        # Spóźniona próbka L00 i stara kamera nie mogą przejść.
        self.assertIsNone(self.packet(2, b"RB01", OLD_L00))
        self.assertIsNone(self.packet(3, b"RB1A", OLD_L00))
        chapter = self.packet(4, b"RB1A", EYES)
        self.assertEqual(struct.unpack_from("<4sII", chapter), (b"AR04", 1, 2))
        self.assertEqual(struct.unpack_from("<i", chapter, 12 + 60)[0], 2)  # ręce ukryte
        for suffix in (b"EX01", b"FX01", b"EN01", b"SM01", b"UN02"):
            self.assertNotIn(suffix, chapter)
        self.line(b"input sequence_george_moveto: logic_autosave.Save()")
        _, generation, message = self.hint()
        self.assertEqual((generation, message), ("2", "Autozapis L01_A."))


if __name__ == "__main__":
    unittest.main()
