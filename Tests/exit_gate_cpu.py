#!/usr/bin/env python3
"""CPU-only unit and integration tests for Bridge/exit_gate.py (EX01 suffix)."""
from __future__ import annotations

import os
import re
import struct
import sys
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Tests"))
sys.path.insert(0, str(ROOT / "Bridge"))

from campaign import Campaign  # noqa: E402
import replay  # noqa: E402
from exit_gate import (  # noqa: E402
    DOOR_ANCHOR_XY,
    DOOR_CLOSED_Z,
    DOOR_OPEN_Z,
    DOOR_TRAVEL,
    EX01_MAGIC,
    LIFT_MAX,
    encode_exit_gate,
    identify_exit_gate,
)
from undead import UNDEAD_ANCHOR  # noqa: E402

EX01_PACK = struct.Struct("<4sH")
DOOR_MINS = (-39.6400146484375, -5.0, -161.0)
DOOR_MAXS = (40.3599853515625, 5.0, 80.0)


def door_obj(
    serial=482,
    classname="func_door",
    pos=(DOOR_ANCHOR_XY[0], DOOR_ANCHOR_XY[1], DOOR_CLOSED_Z),
    angles=(0.0, 0.0, 0.0),
    mins=DOOR_MINS,
    maxs=DOOR_MAXS,
):
    return (serial, classname, pos, angles, mins, maxs)


def player_obj(serial=1, pos=(0.0, 0.0, 0.0)):
    return (serial, "player", pos, (0.0, 0.0, 0.0), (0.0, 0.0, 0.0), (0.0, 0.0, 0.0))


def undead_obj(serial=448, pos=UNDEAD_ANCHOR):
    return (serial, "npc_undead", pos, (0.0, 0.0, 0.0), (-16.0, -16.0, 0.0), (16.0, 16.0, 72.0))


def resolve_run(name: str) -> Path | None:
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


class ExitGateUnitTests(unittest.TestCase):
    def test_closed_mid_open_and_tenths_encoding(self):
        cases = (
            (DOOR_CLOSED_Z, 0.0, 0),
            (-255.9, 0.1, 1),
            (-164.0, 92.0, 920),
            (DOOR_OPEN_Z, DOOR_TRAVEL, LIFT_MAX),
        )
        for z, expected_dz, expected_lift in cases:
            objs = {358: door_obj(serial=482, pos=(1407.64, 1512.0, z))}
            st = identify_exit_gate(objs, map_name="L00")
            self.assertTrue(st.visible)
            self.assertEqual((st.entity_id, st.serial), (358, 482))
            self.assertAlmostEqual(st.displacement_z, expected_dz, places=4)
            self.assertEqual(st.lift, expected_lift)
            self.assertEqual(st.reason, "ok")
            encoded = encode_exit_gate(objs, map_name="L00")
            self.assertEqual(encoded, EX01_PACK.pack(EX01_MAGIC, expected_lift))

    def test_no_hardcoded_ids(self):
        for eid, serial in ((210, 17), (358, 482), (412, 999), (1024, 54321)):
            objs = {eid: door_obj(serial=serial, pos=(1407.64, 1512.0, -164.0))}
            st = identify_exit_gate(objs, map_name="l00")
            self.assertTrue(st.visible)
            self.assertEqual((st.entity_id, st.serial), (eid, serial))
            self.assertEqual(st.lift, 920)
            self.assertEqual(encode_exit_gate(objs, map_name=b"L00"), EX01_PACK.pack(b"EX01", 920))

    def test_hides_wrong_map_missing_ambiguous_malformed_and_out_of_range(self):
        valid = {358: door_obj(serial=482, pos=(1407.64, 1512.0, -256.0))}
        for bad_map in ("L01_A", b"l01_a", "", None, 0, False):
            st = identify_exit_gate(valid, map_name=bad_map)
            self.assertFalse(st.visible)
            self.assertIsNone(st.lift)
            self.assertEqual(st.reason, "wrong_map")
            self.assertEqual(encode_exit_gate(valid, map_name=bad_map), b"")

        # Missing / wrong class / wrong XY / malformed
        missing_cases = (
            {},
            None,
            {358: door_obj(classname="prop_dynamic")},
            {358: door_obj(pos=(1409.0, 1512.0, -256.0))},
            {358: door_obj(pos=(1407.64, 1513.5, -256.0))},
            {True: door_obj()},
            {358: door_obj(serial=1 << 40)},
            {358: door_obj(pos=(float("nan"), 1512.0, -256.0))},
            {358: door_obj(pos=(1407.64, 1512.0, float("inf")))},
            {358: (482, "func_door", (1407.64, 1512.0, -256.0))},
        )
        for objs in missing_cases:
            st = identify_exit_gate(objs, map_name="L00")
            self.assertFalse(st.visible)
            self.assertEqual(st.reason, "missing")
            self.assertEqual(encode_exit_gate(objs, map_name="L00"), b"")

        # Ambiguous matches at anchor
        ambiguous = {
            358: door_obj(serial=482, pos=(1407.64, 1512.0, -256.0)),
            359: door_obj(serial=483, pos=(1408.1, 1512.0, -72.0)),
        }
        st = identify_exit_gate(ambiguous, map_name="L00")
        self.assertFalse(st.visible)
        self.assertEqual(st.reason, "ambiguous")
        self.assertEqual(encode_exit_gate(ambiguous, map_name="L00"), b"")

        # Tolerance clamps cleanly; outside tolerance hides
        self.assertEqual(encode_exit_gate({358: door_obj(pos=(1407.64, 1512.0, -256.04))}), EX01_PACK.pack(b"EX01", 0))
        self.assertEqual(encode_exit_gate({358: door_obj(pos=(1407.64, 1512.0, -71.96))}), EX01_PACK.pack(b"EX01", LIFT_MAX))
        for bad_z in (-256.06, -71.94, -400.0, 0.0):
            st = identify_exit_gate({358: door_obj(pos=(1407.64, 1512.0, bad_z))})
            self.assertFalse(st.visible)
            self.assertEqual(st.reason, "out_of_range")
            self.assertEqual(encode_exit_gate({358: door_obj(pos=(1407.64, 1512.0, bad_z))}), b"")

    def test_real_recording_verify_1798654383_638162(self):
        run = resolve_run("verify_1798654383_638162")
        if run is None:
            self.skipTest("RB_HOST/runs/verify_1798654383_638162 unavailable")

        seen_visible = 0
        seen_hidden = 0
        for q, (_, _, level, objects) in enumerate(replay.frames(run), 1):
            st = identify_exit_gate(objects, map_name=level)
            encoded = encode_exit_gate(objects, map_name=level)
            if 1295 <= q <= 1571:
                self.assertTrue(st.visible, f"frame q={q} should expose door06.door")
                self.assertEqual((st.entity_id, st.serial), (358, 482))
                self.assertEqual(st.lift, 0)
                self.assertEqual(encoded, EX01_PACK.pack(b"EX01", 0))
                seen_visible += 1
            else:
                self.assertFalse(st.visible, f"frame q={q} should hide door06.door")
                self.assertEqual(encoded, b"")
                seen_hidden += 1

        self.assertEqual(seen_visible, 277)
        self.assertEqual(seen_hidden, 1294)


class ExitGateCampaignIntegrationTests(unittest.TestCase):
    def _make_campaign(self, now=None):
        campaign = Campaign()
        ts = time.monotonic_ns() if now is None else now
        campaign.event(b"Spawn Server l00", ts)
        return campaign, ts

    def _encode(self, campaign, now, q, objects, magic=b"RB01"):
        t = now + q * 1_000_000
        return campaign.encode_live(
            t, q, q * 16, objects, magic,
            (0.0, 0.0, 0.0, 0.0, 0.0, 0.0), t, t + 1_000_000,
        )

    def test_absent_leaves_packet_unchanged(self):
        now = time.monotonic_ns()
        c1, n1 = self._make_campaign(now)
        c2, n2 = self._make_campaign(now)
        base = {1: player_obj()}
        with_unrelated_door = {
            1: player_obj(),
            327: door_obj(serial=495, pos=(1408.0, 120.0, -296.5)),
        }
        p1 = self._encode(c1, n1, 1, base)
        p2 = self._encode(c2, n2, 1, with_unrelated_door)
        self.assertIsNotNone(p1)
        self.assertIsNotNone(p2)
        self.assertNotIn(EX01_MAGIC, p1)
        self.assertNotIn(EX01_MAGIC, p2)

        # Absent vs ambiguous produce identical bytes.
        ambiguous = {
            1: player_obj(),
            358: door_obj(serial=482, pos=(1407.64, 1512.0, -256.0)),
            359: door_obj(serial=483, pos=(1407.9, 1512.0, -100.0)),
        }
        c3, n3 = self._make_campaign(now)
        p3 = self._encode(c3, n3, 1, ambiguous)
        self.assertEqual(p3, p1)

    def test_ex01_appended_after_un01_and_omitted_when_absent(self):
        now = time.monotonic_ns()
        c_with, n_with = self._make_campaign(now)
        c_without, n_without = self._make_campaign(now)
        base = {
            1: player_obj(),
            2: undead_obj(),
        }
        with_exit = dict(base)
        with_exit[358] = door_obj(serial=482, pos=(1407.64, 1512.0, -164.0))

        p_without = self._encode(c_without, n_without, 1, base)
        p_with = self._encode(c_with, n_with, 1, with_exit)
        self.assertIsNotNone(p_without)
        self.assertIsNotNone(p_with)

        # UN01 is the last 28 bytes when EX01 is absent.
        self.assertEqual(p_without[-28:-24], b"UN01")
        # With EX01 present, exact prefix matches p_without, followed by 6-byte EX01.
        self.assertEqual(p_with, p_without + EX01_PACK.pack(EX01_MAGIC, 920))
        self.assertEqual(p_with[-34:-30], b"UN01")
        self.assertEqual(p_with[-6:], EX01_PACK.pack(b"EX01", 920))

    def test_ex01_absent_on_l01_a(self):
        campaign = Campaign()
        now = time.monotonic_ns()
        campaign.event(b"Spawn Server l01_a", now)
        objs = {
            1: player_obj(),
            358: door_obj(serial=482, pos=(1407.64, 1512.0, -164.0)),
        }
        pkt = self._encode(campaign, now, 1, objs, magic=b"RB1A")
        self.assertIsNotNone(pkt)
        self.assertNotIn(EX01_MAGIC, pkt)


if __name__ == "__main__":
    unittest.main()
