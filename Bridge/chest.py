"""CH01 Source observations for the L00 chest lid and sword prop.

In manual L00 the sword hides until the real chest2 opening
(tuto_inventory.game_text2a.relay.Trigger, same shape as
Tests/sword_route.py proof) and after pickup; older modes keep the
previous behavior (sword until pickup)."""
from __future__ import annotations

import math
import re
import struct

_PACK = struct.Struct("<4sI12f")
_OPEN_RE = re.compile(
    rb"^input\s+[^:]*:\s*tuto_inventory\.game_text2a\.relay\.Trigger\(\)$")
_DOOR_ANCHOR = (1412.26, -2236.16, 190.0)
_SWORD_ANCHOR = (1424.0, -2223.0, 182.0)
_DOOR_RADIUS = 4.0
_SWORD_RADIUS = 8.0


def _entry(entity):
    try:
        if not isinstance(entity, (tuple, list)) or len(entity) != 6:
            return None
        kind, pos, angles = entity[1], entity[2], entity[3]
        if not isinstance(kind, str) or len(pos) != 3 or len(angles) != 3:
            return None
        pose = tuple(float(v) for v in (*pos, *angles))
        if not all(math.isfinite(v) for v in pose):
            return None
        return kind, pose
    except (TypeError, ValueError, IndexError):
        return None


def _nearest(objects, classname, anchor, radius):
    found = []
    for key in sorted(objects, key=repr):
        entry = _entry(objects[key])
        if entry is None or entry[0] != classname:
            continue
        pose = entry[1]
        if math.dist(pose[:3], anchor) <= radius:
            found.append((math.dist(pose[:3], anchor), repr(key), pose))
    return min(found)[2] if found else None


class ChestProps:
    """Encode objects close to fixed L00 chest anchors."""

    def __init__(self):
        self.sword_enabled = True
        self.opened = False
        self.manual = False

    def reset(self):
        self.sword_enabled = True
        self.opened = False

    def sword_picked_up(self):
        self.sword_enabled = False

    def event(self, raw) -> bool:
        """Latch the real chest2 opening (2a relay); True on first match."""
        if self.opened or not isinstance(raw, (bytes, bytearray)):
            return False
        line = bytes(raw).removesuffix(b"\n").removesuffix(b"\r").strip()
        if _OPEN_RE.fullmatch(line) is None:
            return False
        self.opened = True
        return True

    def encode(self, objects):
        if not isinstance(objects, dict):
            return b""
        mask = 0
        door = _nearest(objects, "prop_door_free_rotating", _DOOR_ANCHOR, _DOOR_RADIUS)
        show_sword = self.sword_enabled and (not self.manual or self.opened)
        sword = (_nearest(objects, "weapon_arxsword", _SWORD_ANCHOR, _SWORD_RADIUS)
                 if show_sword else None)
        if door is not None:
            mask |= 1
        if sword is not None:
            mask |= 2
        if not mask:
            return b""
        return _PACK.pack(b"CH01", mask, *(door or (0.0,) * 6), *(sword or (0.0,) * 6))
