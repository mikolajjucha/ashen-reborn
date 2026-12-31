"""Shared L00 constants and RB01 replay helpers for the mod's own tests."""
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'Unreal/Content/Python'))
import rb_wire  # noqa: E402

TRUE_START = (-2071, -4584, 192.3)
KEY_AT = (-648, -4156)
KEY = (-647, -4100.87, 232)
SOCLE_AT = (-648, -3850)
DOOR_Y, DOOR_X = -3791, (-680, -616)
EYE = 70


def wrap(degrees):
    return (degrees+180) % 360-180


def heading(a, b):
    return math.degrees(math.atan2(b[1]-a[1], b[0]-a[0]))


def frames(host):
    maps = (host/'map.csv').read_text().splitlines()
    for line, (t, (q, _, obj)) in zip(maps, rb_wire.replay(host/'frames.bin'), strict=True):
        seq, level = line.split(',')
        if int(seq) != q:
            raise ValueError(f'Bad map sequence {seq} vs {q}')
        yield t, q, level, obj
