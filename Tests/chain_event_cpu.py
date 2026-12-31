"""CPU-only checks for the exact L00 chain break event and flag lifetime."""
import struct
import sys
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Bridge"))
from campaign import Campaign  # noqa: E402

BREAK = b"input : r3.ropeA.2.Break()"
CAMERA = (10.0, 20.0, 30.0, 0.0, 45.0, 0.0)
CHAIN_BIT = 1 << 5


class ChainEventCPU(unittest.TestCase):
    def setUp(self):
        self.now = time.monotonic_ns()
        self.campaign = Campaign(new_save=True)
        self.campaign.event(b"Loading game from SAVE new", self.now)
        self.now += 1_000_000
        self.campaign.event(b"Spawn Server l00", self.now)

    def packet_flags(self, q=1):
        self.now += 1_000_000
        objects = {1: (1, "player", [0.0, 0.0, 0.0], [0.0] * 3, [0.0] * 3, [0.0] * 3)}
        packet = self.campaign.encode_live(
            self.now, q, q * 16, objects, b"RB01", CAMERA,
            self.now, self.now,
        )
        self.assertIsNotNone(packet)
        return struct.unpack_from("<I", packet, 12 + 60)[0]

    def test_exact_break_sets_bit_5_once(self):
        for near_miss in (
            b"input r3.ropeA.2.Break()",
            BREAK + b" ",
            b"Input : r3.ropeA.2.Break()",
        ):
            self.assertIsNone(self.campaign.console_input(near_miss))
        self.assertFalse(self.packet_flags() & CHAIN_BIT)
        self.assertEqual(self.campaign.console_input(BREAK), "chain-broken")
        self.assertIsNone(self.campaign.console_input(BREAK))
        flags = self.packet_flags(2)
        self.assertTrue(flags & CHAIN_BIT)
        self.assertTrue(flags & (1 << 1))  # Existing new-save weapon flag remains.

    def test_bit_resets_at_generation_and_is_gated_to_new_save_l00(self):
        self.campaign.console_input(BREAK)
        self.campaign.event(b"Spawn Server l00", self.now + 1_000_000)
        self.assertFalse(self.packet_flags(2) & CHAIN_BIT)
        self.campaign.console_input(BREAK)
        self.campaign.event(b"Spawn Server l01_a", self.now + 2_000_000)
        self.assertIsNone(self.campaign.console_input(BREAK))

        old_campaign = Campaign(new_save=False)
        old_campaign.event(b"Spawn Server l00", self.now)
        self.assertIsNone(old_campaign.console_input(BREAK))


if __name__ == "__main__":
    unittest.main()
