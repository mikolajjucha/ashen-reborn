"""CPU checks for PL01 board detection and serial-bound beam tracking."""
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "Bridge"))
from planks import Planks  # noqa: E402

BOARD_POINTS = (
    (249.073, -2453.0, 25.806),
    (256.782, -2445.0, 23.668),
    (250.277, -2437.25, 25.472),
    (242.568, -2445.25, 27.61),
)
BEAM_POS = (347.0, -2341.0, 201.5)
BEAM_ANGLES = (89.5, -144.6, 252.0)
BEAM_MINS = (-6.9064345, -7.8923612, -0.7377480)
BEAM_MAXS = (10.0104036, 9.0037165, 51.3863335)
PACK = struct.Struct("<4sI6f")


def ent(serial, kind, pos, angles=(0.0, 0.0, 0.0), mins=None, maxs=None):
    return serial, kind, pos, angles, mins or (0.0,) * 3, maxs or (0.0,) * 3


def unpack(data):
    return PACK.unpack(data)


def test_empty_and_each_board_bit():
    assert Planks().encode({}) == b""
    for bit, point in enumerate(BOARD_POINTS):
        state = Planks().encode({100 + bit: ent(bit + 1, "prop_dynamic", point)})
        assert unpack(state) == (b"PL01", 1 << bit, *(0.0,) * 6)


def test_board_radius_class_and_ambiguity():
    encoder = Planks()
    near = tuple(v + (0.99 if i == 0 else 0.0) for i, v in enumerate(BOARD_POINTS[0]))
    assert unpack(encoder.encode({1: ent(7, "prop_dynamic", near)}))[1] == 1
    # Event state: an absent board stays in the mask until break_boards().
    assert unpack(encoder.encode({1: ent(7, "prop_dynamic", (251.0, -2453.0, 25.806))}))[1] == 1
    encoder.break_boards()
    assert unpack(encoder.encode({1: ent(7, "prop_dynamic", (251.0, -2453.0, 25.806))}))[1] == 0
    encoder.reset()
    assert encoder.encode({1: ent(7, "prop_physics", BOARD_POINTS[0])}) == b""
    assert encoder.encode({1: ent(7, "prop_dynamic", BOARD_POINTS[0]),
                           2: ent(8, "prop_dynamic", BOARD_POINTS[0])}) == b""


def test_beam_latches_identity_and_tracks_position_angles():
    encoder = Planks()
    start = ent(91, "prop_physics", BEAM_POS, BEAM_ANGLES)
    assert encoder.encode({300: start}) == PACK.pack(b"PL01", 16, *BEAM_POS, *BEAM_ANGLES)
    moved = ent(91, "prop_physics", (669.0, -2375.0, -113.0), (42.0, 136.0, 193.0))
    assert encoder.encode({300: moved}) == PACK.pack(
        b"PL01", 16, 669.0, -2375.0, -113.0, 42.0, 136.0, 193.0
    )


def test_beam_disappears_on_id_or_serial_change_and_reset_rediscovers():
    encoder = Planks()
    encoder.encode({300: ent(91, "prop_physics", BEAM_POS, BEAM_ANGLES)})
    changed_id = ent(91, "prop_physics", (669.0, -2375.0, -113.0), BEAM_ANGLES)
    assert unpack(encoder.encode({301: changed_id}))[1] == 0
    changed_serial = ent(92, "prop_physics", BEAM_POS, BEAM_ANGLES)
    assert unpack(encoder.encode({300: changed_serial}))[1] == 0
    encoder.reset()
    assert unpack(encoder.encode({301: changed_serial}))[1] == 16


def test_reset_rediscovers_moved_beam_by_unique_beam10_bounds():
    encoder = Planks()
    encoder.encode({300: ent(91, "prop_physics", BEAM_POS, BEAM_ANGLES,
                             BEAM_MINS, BEAM_MAXS)})
    encoder.reset()
    moved = ent(92, "prop_physics", (669.0, -2375.0, -113.0),
                (42.0, 136.0, 193.0), BEAM_MINS, BEAM_MAXS)
    assert encoder.encode({301: moved}) == PACK.pack(
        b"PL01", 16, 669.0, -2375.0, -113.0, 42.0, 136.0, 193.0
    )
    assert encoder.beam_identity == (301, 92)
    tracked = ent(92, "prop_physics", (670.0, -2374.0, -112.0),
                  (43.0, 137.0, 194.0), BEAM_MINS, BEAM_MAXS)
    assert unpack(encoder.encode({301: tracked}))[1:] == (
        16, 670.0, -2374.0, -112.0, 43.0, 137.0, 194.0
    )


def test_reset_moved_beam_requires_unambiguous_bounds_and_room():
    encoder = Planks()
    moved = ent(92, "prop_physics", (669.0, -2375.0, -113.0),
                BEAM_ANGLES, BEAM_MINS, BEAM_MAXS)
    duplicate = ent(93, "prop_physics", (700.0, -2375.0, -113.0),
                    BEAM_ANGLES, BEAM_MINS, BEAM_MAXS)
    assert encoder.encode({301: moved, 302: duplicate}) == b""

    bad_mins = (BEAM_MINS[0] + 0.011, *BEAM_MINS[1:])
    assert encoder.encode({301: ent(92, "prop_physics", moved[2], BEAM_ANGLES,
                                    bad_mins, BEAM_MAXS)}) == b""
    assert encoder.encode({301: ent(92, "prop_physics", (951.0, -2375.0, -113.0),
                                    BEAM_ANGLES, BEAM_MINS, BEAM_MAXS)}) == b""


def test_boards_and_untracked_beam_encode_zero_values():
    encoder = Planks()
    boards = {i + 1: ent(i, "prop_dynamic", point) for i, point in enumerate(BOARD_POINTS)}
    assert unpack(encoder.encode(boards)) == (b"PL01", 15, *(0.0,) * 6)
    # Boards stay in the mask until break_boards()/reset, even unsampled.
    assert unpack(encoder.encode({1: ent(1, "prop_dynamic", BOARD_POINTS[0])}))[1] == 15


if __name__ == "__main__":
    tests = sorted((name, fn) for name, fn in globals().items() if name.startswith("test_"))
    for name, fn in tests:
        fn()
        print(f"ok {name}")
    print(f"all {len(tests)} planks_cpu tests passed")
