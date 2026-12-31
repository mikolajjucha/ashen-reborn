"""CPU-only checks for L01_A scene assembly and explicit RB01 capture."""
import importlib.util
import json
import math
import struct
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("chapter_scene", ROOT / "Bridge/chapter_scene.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def sample(q, x=0.0, camera=True):
    objects = [(1, 1, b"player", x, 0, 0, 0, 0, 0, *([0.0] * 6))]
    if camera:
        objects.insert(0, (0, 1, b"camera", 0, 0, 0, 0, q * 30.0, 0, *([0.0] * 6)))
    head = struct.pack("<4sIII3fI", b"RB01", q, q * 16, len(objects), 0, 0, 0, int(camera))
    packet = head + b"".join(struct.pack("<ii24s12f", *entry) for entry in objects)
    return struct.pack("<QI", q * 1_000_000, len(packet)) + packet


class ChapterSceneTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.chapter, self.private = self.root / "L01_A", self.root / "Private"
        self.chapter.mkdir()
        self.private.mkdir()
        (self.private / "poses.json").write_text((ROOT / "Private/poses.json").read_text())
        self.frames = self.root / "frames.bin"
        self.map_path = self.root / "map.csv"

    def write_capture(self, samples, labels=None, qs=None):
        self.frames.write_bytes(b"".join(samples))
        if labels is not None:
            if qs is None:
                qs = list(range(1, len(labels) + 1))
            self.map_path.write_text("".join(f"{q},{label}\n" for q, label in zip(qs, labels)))

    def test_scene_uses_only_chapter_assets_and_shared_poses(self):
        scene, poses = module.load_scene_inputs()
        world, details = scene["rows"][:79], scene["rows"][79:]
        self.assertEqual(len({row[0] for row in world}), 79)
        self.assertTrue(all(row[0].startswith("/Game/Lab/L01Stone/") for row in world))
        self.assertTrue(all(row[1:] == [0, 0, 0, 0, 0, 0] for row in world))
        props = json.loads((module.CHAPTER / "props.json").read_text())
        self.assertEqual(len(details), len(props["inst"]))
        self.assertEqual(len(details), 601)
        self.assertEqual(len({row[0] for row in details}), 136)
        for row, (name, (x, y, z), (pitch, yaw, roll)) in zip(details, props["inst"]):
            self.assertTrue(row[0].startswith("/Game/Lab/L01Details/"))
            self.assertTrue(row[0].endswith(f"/{name}.{name}"))
            self.assertEqual(row[1:], [(x - 1408) * 2.54, (320 - y) * 2.54, (z + 416) * 2.54,
                                       roll, -pitch, -yaw])
        sources = json.loads((module.CHAPTER / "lights.json").read_text())
        self.assertEqual(len(sources), 50)
        self.assertEqual(len(scene["lights"]), len(sources) + 1 + len(module.ROAD_FILLS))
        for (position, _), light in zip(sources, scene["lights"]):
            self.assertEqual(tuple(light[:3]), module.rb_wire.position(position))
        fill = scene["lights"][len(sources)]
        self.assertEqual(fill[6:], [380, 1660, 0])
        self.assertTrue(0 < fill[3] < fill[4] < fill[5] == 1)
        road = scene["lights"][len(sources) + 1:]
        self.assertEqual(len(road), len(module.ROAD_FILLS))
        for source_position, light in zip(module.ROAD_FILLS, road):
            self.assertEqual(tuple(light[:3]), module.rb_wire.position(source_position))
            self.assertEqual(light[3:6], fill[3:6])
            self.assertEqual(light[6:], [module.ROAD_FILL_INTENSITY, 1660, 0])
        self.assertEqual(scene["poses"], poses)
        self.assertEqual(scene["moving"], [])
        self.assertFalse(any(key in scene for key in ("arena", "props", "moving_lights")))

    def test_road_fills_are_fixed_limited_and_cover_dark_approach(self):
        scene, _ = module.load_scene_inputs()
        sources = json.loads((module.CHAPTER / "lights.json").read_text())
        fill, road = scene["lights"][len(sources)], scene["lights"][len(sources) + 1:]
        self.assertGreaterEqual(len(road), 3)
        self.assertLessEqual(len(road), 6)
        self.assertEqual(len({tuple(light[:3]) for light in road}), len(road))
        for light in road:
            self.assertTrue(all(math.isfinite(value) for value in light))
            self.assertGreater(light[6], 0)
            self.assertLess(light[6], fill[6])
            self.assertEqual(light[7:], [1660, 0])
        # Source-coordinate ground points sampled along the recorded L01_A
        # entrance approach from the first road camera to the gate.
        waypoints = (
            (-1780.5, -5559.7, -66.6),
            (-1928.1, -5266.5, -61.2),
            (-2083.4, -4960.0, -89.6),
            (-2254.0, -4662.0, -111.2),
            (-2310.9, -4324.1, -125.0),
            (-2303.4, -3981.6, -116.6),
            (-2267.8, -3640.4, -98.1),
            (-2241.8, -3300.8, -133.7),
            (-2209.4, -2964.4, -139.6),
            (-1949.7, -2767.4, -105.8),
            (-1628.5, -2650.3, -71.3),
            (-1313.5, -2525.0, -27.2),
            (-989.5, -2416.1, -11.4),
            (-645.9, -2423.7, -13.6),
            (-474.0, -2413.6, -14.5),
        )
        for waypoint in waypoints:
            floor = module.rb_wire.position(waypoint)
            self.assertTrue(any(
                math.dist(floor, light[:3]) < light[7] and light[2] > floor[2]
                for light in road), waypoint)

    def test_valid_l01a_map_captures_frames_and_gallery(self):
        idle, guard = module._pose_indices(self.private)
        self.write_capture([sample(1, 0), sample(2, 30), sample(3, 60)], ["L01_A"] * 3)
        self.assertEqual(module.capture(self.frames, self.chapter, self.private), (3, 3))
        loop = (self.chapter / "loop.bin").read_bytes()
        self.assertEqual(len(loop), 3 * 64)
        self.assertEqual(len((self.chapter / "shots.bin").read_bytes()), 3 * 64)
        for offset in range(0, len(loop), 64):
            values = module.AR02.unpack_from(loop, offset)
            self.assertEqual(values[0], b"AR02")
            self.assertEqual(values[12], idle)
            self.assertEqual(values[13], guard)
            self.assertEqual(values[-1], 2)

    def test_packet_uses_eye_position_above_player_origin(self):
        objects = {0: (1, "camera", (10, 20, 94), (0, 0, 0), [], []),
                   1: (1, "player", (10, 20, 30), (0, 0, 0), [], [])}
        packet = module._frame_packet(1, (42, 0, objects), 0, 0)
        self.assertEqual(module.AR02.unpack(packet)[3:6], (10, 20, 94))

    def test_rotating_camera_with_stationary_player_picks_eight_distinct_shots(self):
        records = []
        for i, yaw in enumerate([0, 30, 60, 90, 120, 150, 180, -170, 170, 10]):
            state = (i + 1, i * 1000, {0: (1, "camera", (0.0, 0.0, 0.0), (0.0, float(yaw), 0.0), [], []),
                                        1: (1, "player", (0.0, 0.0, 0.0), (0.0, 0.0, 0.0), [], [])})
            records.append((0, state, f"pkt{i}".encode()))
        shots = module._pick_shots(records)
        self.assertEqual(len(shots), 8)
        self.assertEqual(len(set(shots)), 8)
        self.assertEqual(shots[0], b"pkt0")

    @staticmethod
    def view(q, ms, yaw, pitch=0, x=0):
        camera = (1, "camera", (x, 0, 0), (pitch, yaw, 0), [], [])
        return (ms * 1_000_000, (q, ms, {0: camera}), bytes([q]))

    def test_reserves_seven_seconds_and_end_before_late_motion(self):
        records = [self.view(1, 12000, -45, pitch=89.99999),
                   self.view(2, 12035, 45, x=0.5), self.view(3, 19002, 45)]
        records.extend(self.view(q, 45000 + 200 * q, 20 * q) for q in range(4, 21))
        shots = module._pick_shots(records)
        self.assertEqual(len(shots), 8)
        self.assertEqual(shots, sorted(set(shots)))
        self.assertEqual(shots[0], bytes([3]))
        self.assertEqual(shots[-1], bytes([20]))
        self.assertEqual(module._pick_shots(records, 2), [bytes([3]), bytes([20])])

    def test_short_sequence_wrap_duplicates_and_single_limit(self):
        first = self.view(1, 0, 180)
        same = self.view(2, 10, -180)
        moved = self.view(3, 20, -180, x=40)
        self.assertEqual(module._pick_shots([]), [])
        self.assertEqual(module._pick_shots([first, same]), [first[2]])
        records = [first, same, self.view(2, 15, 40), moved]
        self.assertEqual(module._pick_shots(records), [first[2], moved[2]])
        self.assertEqual(module._pick_shots(records, 1), [first[2]])
        self.assertEqual(module._angle_diff((179,), (-179,)), 2)

    def test_still_camera_picks_one_shot(self):
        records = []
        for i in range(10):
            state = (i + 1, i * 1000, {0: (1, "camera", (0.0, 0.0, 0.0), (0.0, 0.0, 0.0), [], []),
                                        1: (1, "player", (0.0, 0.0, 0.0), (0.0, 0.0, 0.0), [], [])})
            records.append((0, state, f"pkt{i}".encode()))
        self.assertEqual(module._pick_shots(records), [b"pkt0"])

    def test_mapped_sample_without_camera_is_counted_but_not_rendered(self):
        self.write_capture([sample(1, camera=False), sample(2, 30)], ["L01_A", "L01_A"])
        self.assertEqual(module.capture(self.frames, self.chapter, self.private), (1, 1))
        self.assertEqual(len((self.chapter / "loop.bin").read_bytes()), 64)

    def test_rejects_missing_foreign_or_mixed_map_before_output_changes(self):
        cases = (
            (None, "Brak map.csv"),
            (["L00", "L00"], "obcą mapę"),
            (["L01_A", "L00"], "obcą mapę"),
        )
        for labels, message in cases:
            with self.subTest(labels=labels):
                (self.chapter / "loop.bin").write_bytes(b"old loop")
                (self.chapter / "shots.bin").write_bytes(b"old shots")
                self.write_capture([sample(1), sample(2)], labels)
                with self.assertRaisesRegex(ValueError, message):
                    module.capture(self.frames, self.chapter, self.private)
                self.assertEqual((self.chapter / "loop.bin").read_bytes(), b"old loop")
                self.assertEqual((self.chapter / "shots.bin").read_bytes(), b"old shots")

    def test_rejects_missing_extra_and_out_of_order_map_rows(self):
        source = [sample(1), sample(2), sample(3)]
        for qs, expected in (([1, 2], "Liczba wierszy"), ([1, 2, 3, 4], "Liczba wierszy"), ([1, 3, 2], "Niezgodne q")):
            with self.subTest(qs=qs):
                self.write_capture(source, ["L01_A"] * len(qs), qs)
                with self.assertRaisesRegex(ValueError, expected):
                    module.capture(self.frames, self.chapter, self.private)

    def test_rejects_bad_q_and_malformed_map_row(self):
        self.write_capture([sample(1), sample(2)], ["L01_A", "L01_A"], [1, 9])
        with self.assertRaisesRegex(ValueError, "Niezgodne q"):
            module.capture(self.frames, self.chapter, self.private)
        self.map_path.write_text("1,L01_A\nnot-a-q,L01_A\n")
        with self.assertRaisesRegex(ValueError, "Niepoprawny wiersz"):
            module.capture(self.frames, self.chapter, self.private)

    def test_l00_private_frames_without_sidecar_is_rejected_and_preserves_outputs(self):
        (self.chapter / "loop.bin").write_bytes(b"old loop")
        (self.chapter / "shots.bin").write_bytes(b"old shots")
        with self.assertRaisesRegex(ValueError, "Brak map.csv"):
            module.capture(ROOT / "Private/frames.bin", self.chapter, self.private)
        self.assertEqual((self.chapter / "loop.bin").read_bytes(), b"old loop")
        self.assertEqual((self.chapter / "shots.bin").read_bytes(), b"old shots")

    def test_capture_requires_camera_and_never_uses_l00_defaults(self):
        idle, guard = module._pose_indices(ROOT / "Private")
        self.assertGreaterEqual(idle, 0)
        self.assertGreaterEqual(guard, 0)
        self.assertIsNone(module._frame_packet(1, (1, 0, {1: (1, "player", [1, 2, 3], [0, 0, 0], [], [])}), idle, guard))
        lights_source = json.loads((ROOT / "Private/L01_A/lights.json").read_text())
        scene, _ = module.load_scene_inputs()
        self.assertEqual(tuple(scene["lights"][0][:3]), module.rb_wire.position(lights_source[0][0]))


if __name__ == "__main__":
    unittest.main()
