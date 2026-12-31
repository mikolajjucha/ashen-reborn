#!/usr/bin/env python3
"""CPU-only regression tests for Bridge/arena_gate.py."""
from __future__ import annotations

import os
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Bridge"))
sys.path.insert(0, str(ROOT / "Tests"))

from arena_gate import (  # noqa: E402
    DOOR_ANCHOR_XY,
    DOOR_CLOSED_Z,
    DOOR_OPEN_Z,
    DOOR_TRAVEL,
    MESH_BASE_ORIGIN,
    MESH_YAW,
    ArenaGate,
    identify_arena_gate,
)
import replay  # noqa: E402

DOOR_MINS = (-40.0, -5.0, -120.5)
DOOR_MAXS = (40.0, 5.0, 120.5)


def door_obj(
    serial=100,
    classname="func_door",
    pos=(DOOR_ANCHOR_XY[0], DOOR_ANCHOR_XY[1], DOOR_CLOSED_Z),
    angles=(0.0, 0.0, 0.0),
    mins=DOOR_MINS,
    maxs=DOOR_MAXS,
):
    return (serial, classname, pos, angles, mins, maxs)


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


class ArenaGateCpuTests(unittest.TestCase):
    def test_closed_mid_and_open_positions(self):
        gate = ArenaGate()

        closed = gate.update({328: door_obj(serial=125, pos=(1408.0, 120.0, -296.5))}, "L00")
        self.assertTrue(closed.visible)
        self.assertEqual((closed.entity_id, closed.serial), (328, 125))
        self.assertAlmostEqual(closed.displacement_z, 0.0, places=4)
        self.assertEqual(closed.origin, (1371.0, 121.0, -414.0))
        self.assertEqual(closed.yaw, MESH_YAW)
        self.assertEqual(closed.reason, "ok")

        mid = gate.update({328: door_obj(serial=125, pos=(1408.0, 120.0, -204.5))}, "l00")
        self.assertTrue(mid.visible)
        self.assertAlmostEqual(mid.displacement_z, 92.0, places=4)
        self.assertEqual(mid.origin, (1371.0, 121.0, -322.0))
        self.assertEqual(mid.yaw, 180.0)

        opened = gate.update({328: door_obj(serial=125, pos=(1408.0, 120.0, -112.5))}, b"L00")
        self.assertTrue(opened.visible)
        self.assertAlmostEqual(opened.displacement_z, DOOR_TRAVEL, places=4)
        self.assertEqual(opened.origin, (1371.0, 121.0, -230.0))
        self.assertEqual(opened.yaw, 180.0)

    def test_already_open_checkpoint_and_non_hardcoded_ids(self):
        for eid, serial in ((327, 495), (327, 496), (352, 846), (999, 12345)):
            state = identify_arena_gate(
                {eid: door_obj(serial=serial, pos=(1408.0, 120.0, DOOR_OPEN_Z))},
                map_name="L00",
            )
            self.assertTrue(state.visible)
            self.assertEqual((state.entity_id, state.serial), (eid, serial))
            self.assertAlmostEqual(state.displacement_z, 184.0, places=4)
            self.assertEqual(state.origin, (MESH_BASE_ORIGIN[0], MESH_BASE_ORIGIN[1], -230.0))
            self.assertEqual(state.yaw, 180.0)

    def test_hides_wrong_map_missing_ambiguous_and_out_of_range(self):
        gate = ArenaGate()
        valid = {328: door_obj(serial=125, pos=(1408.0, 120.0, -296.5))}
        self.assertTrue(gate.update(valid, "L00").visible)
        self.assertEqual(gate.tracked, (328, 125))

        for bad_map in ("L01_A", b"l01_a", "", None, 0, False):
            st = gate.update(valid, bad_map)
            self.assertFalse(st.visible)
            self.assertIsNone(st.origin)
            self.assertIsNone(st.yaw)
            self.assertEqual(st.reason, "wrong_map")
            self.assertIsNone(gate.tracked)

        # Missing / wrong class / wrong XY / malformed
        self.assertEqual(gate.update({}, "L00").reason, "missing")
        self.assertEqual(gate.update(None, "L00").reason, "missing")
        self.assertEqual(gate.update({326: door_obj(classname="prop_dynamic")}, "L00").reason, "missing")
        self.assertEqual(gate.update({328: door_obj(pos=(1410.0, 120.0, -296.5))}, "L00").reason, "missing")
        self.assertEqual(gate.update({328: door_obj(pos=(1408.0, 122.0, -296.5))}, "L00").reason, "missing")
        self.assertEqual(gate.update({True: door_obj()}, "L00").reason, "missing")
        self.assertEqual(gate.update({328: door_obj(serial=1 << 40)}, "L00").reason, "missing")
        self.assertEqual(gate.update({328: door_obj(pos=(float("nan"), 120.0, -296.5))}, "L00").reason, "missing")
        self.assertEqual(gate.update({328: (125, "func_door", (1408.0, 120.0, -296.5))}, "L00").reason, "missing")

        # Ambiguous duplicates at anchor
        amb = gate.update(
            {
                327: door_obj(serial=495, pos=(1408.0, 120.0, -296.5)),
                328: door_obj(serial=125, pos=(1408.5, 120.0, -112.5)),
            },
            "L00",
        )
        self.assertFalse(amb.visible)
        self.assertEqual(amb.reason, "ambiguous")
        self.assertIsNone(gate.tracked)

        # Numeric tolerance clamps cleanly; outside tolerance hides
        self.assertAlmostEqual(
            gate.update({328: door_obj(pos=(1408.0, 120.0, -296.54))}, "L00").displacement_z,
            0.0,
            places=4,
        )
        self.assertAlmostEqual(
            gate.update({328: door_obj(pos=(1408.0, 120.0, -112.46))}, "L00").displacement_z,
            184.0,
            places=4,
        )
        for bad_z in (-296.56, -112.44, -400.0, 0.0):
            st = gate.update({328: door_obj(pos=(1408.0, 120.0, bad_z))}, "L00")
            self.assertFalse(st.visible)
            self.assertEqual(st.reason, "out_of_range")
            self.assertIsNone(gate.tracked)

    def test_real_recording_verify_1798639016_469213(self):
        run = resolve_run("verify_1798639016_469213")
        if run is None:
            self.skipTest("RB_HOST/runs/verify_1798639016_469213 unavailable")

        gate = ArenaGate()
        checked = 0
        serials = set()
        for q, (_, _, level, objects) in enumerate(replay.frames(run), 1):
            state = gate.update(objects, map_name=level)
            prop = objects.get(326)
            if prop is None or prop[1] != "prop_dynamic":
                self.assertFalse(state.visible)
                continue
            self.assertTrue(state.visible, f"frame q={q} should be visible")
            self.assertEqual(state.entity_id, 327)
            serials.add(state.serial)
            self.assertEqual(state.yaw, 180.0)
            for actual, expected in zip(state.origin, prop[2]):
                self.assertAlmostEqual(actual, expected, places=3)
            checked += 1

        self.assertEqual(checked, 700)
        self.assertEqual(serials, {495, 496})

    def test_real_recording_alternate_ids(self):
        cases = (
            ("verify_1798652188_612528", 328, 125, 713, 1687),
            ("verify_1798652264_613616", 352, 846, 13129, 13769),
        )
        for name, expected_id, expected_serial, q_start, q_end in cases:
            run = resolve_run(name)
            if run is None:
                continue
            gate = ArenaGate()
            seen = 0
            for q, (_, _, level, objects) in enumerate(replay.frames(run), 1):
                state = gate.update(objects, map_name=level)
                if q_start <= q <= q_end:
                    self.assertTrue(state.visible)
                    self.assertEqual((state.entity_id, state.serial), (expected_id, expected_serial))
                    self.assertAlmostEqual(state.displacement_z, 0.0, places=4)
                    self.assertEqual(state.origin, (1371.0, 121.0, -414.0))
                    self.assertEqual(state.yaw, 180.0)
                    seen += 1
                else:
                    self.assertFalse(state.visible)
            self.assertEqual(seen, q_end - q_start + 1)


if __name__ == "__main__":
    unittest.main()
