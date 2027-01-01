"""CF01 Source observations for the L00 hanging coffin (l12_coffin.mdl) and rope C1.

Pure Python, no I/O. Objects are ``objects[id] = (serial, classname, pos,
angles, mins, maxs)``.

- ``reset()`` clears tracked entity identity and rope-cut state (on map
  load/spawn).
- ``event(raw: bytes)`` matches the exact Source console input confirming that
  ``tuto_cut_rope.ropeC1`` triggered ``tuto_inventory.game_text6b.relay``.
- ``suffix(objects) -> bytes`` returns ``b""`` without proof of the coffin's
  identity or presence in the current sample, else a 32-byte
  ``struct.pack("<4sI6f", b"CF01", mask, x, y, z, pitch, yaw, roll)`` where:
  - bit 0: coffin ``prop_dynamic`` present in this sample
  - bit 1: uncut rope C1 present (only while uncut and coffin is still at its
    hanging anchor; never fabricated after reloading a dropped coffin)
"""
from __future__ import annotations

import math
import struct

_PACK = struct.Struct("<4sI6f")
CF01_MAGIC = b"CF01"
BIT_COFFIN = 1 << 0
BIT_ROPE_C1 = 1 << 1

_ROPE_CUT_EVENT = (
    b"input tuto_cut_rope.ropeC1: tuto_inventory.game_text6b.relay.Trigger()"
)

# Verified in RB_HOST/runs/verify_1798649898_587567:
# prop_dynamic Detail018 (l12_coffin.mdl) parented to func_physbox *88 at
# (1410.0, -1872.5, 372.5).
_COFFIN_ANCHOR = (1410.0, -1745.0, 372.0)
_ANCHOR_RADIUS = 3.0
_COFFIN_MINS = (-131.5628204345703, -33.935691833496094, -25.836318969726562)
_COFFIN_MAXS = (0.0, 33.93568420410156, 29.39242935180664)
_BOUNDS_TOL = 0.05
_COFFIN_ROOM = ((1100.0, 1750.0), (-2150.0, -1450.0), (-200.0, 500.0))


def _vec3(value):
    try:
        if len(value) != 3:
            return None
        vec = tuple(float(v) for v in value)
    except (TypeError, ValueError):
        return None
    return vec if all(math.isfinite(v) for v in vec) else None


def _entry(objects, key):
    """Return (serial, classname, pos, angles, mins, maxs) or None."""
    try:
        raw = objects.get(key)
        if not isinstance(raw, (tuple, list)) or len(raw) != 6:
            return None
        serial, classname = raw[0], raw[1]
        if not isinstance(classname, str):
            return None
        pos = _vec3(raw[2])
        angles = _vec3(raw[3])
        mins = _vec3(raw[4])
        maxs = _vec3(raw[5])
        if pos is None or angles is None or mins is None or maxs is None:
            return None
        return serial, classname, pos, angles, mins, maxs
    except (TypeError, ValueError):
        return None


def _zero_bounds(mins, maxs) -> bool:
    return mins == (0.0, 0.0, 0.0) and maxs == (0.0, 0.0, 0.0)


def _bounds_match(mins, maxs) -> bool:
    return (
        all(abs(a - b) <= _BOUNDS_TOL for a, b in zip(mins, _COFFIN_MINS))
        and all(abs(a - b) <= _BOUNDS_TOL for a, b in zip(maxs, _COFFIN_MAXS))
    )


def _near_anchor(pos) -> bool:
    return math.dist(pos, _COFFIN_ANCHOR) <= _ANCHOR_RADIUS


def _in_room(pos) -> bool:
    return all(low <= value <= high for value, (low, high) in zip(pos, _COFFIN_ROOM))


class Coffin:
    """Track the L00 hanging coffin prop_dynamic and rope C1 state."""

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self._tracked = None  # (entity_id, serial)
        self._rope_cut = False

    def event(self, raw: bytes) -> bool:
        """Consume an exact Source console line for cutting rope C1."""
        if not isinstance(raw, (bytes, bytearray)):
            return False
        line = bytes(raw).removesuffix(b"\n").removesuffix(b"\r")
        if line != _ROPE_CUT_EVENT:
            return False
        if self._rope_cut:
            return False
        self._rope_cut = True
        return True

    def _identify(self, objects):
        props = sorted((key for key, raw in objects.items()
                        if isinstance(raw, (tuple, list)) and len(raw) == 6
                        and raw[1] == "prop_dynamic"), key=repr)
        # 1. Exact hanging anchor match (reject non-zero mismatched bounds).
        anchor_hits = []
        for key in props:
            entry = _entry(objects, key)
            if entry is None or entry[1] != "prop_dynamic":
                continue
            serial, _, pos, angles, mins, maxs = entry
            if not _near_anchor(pos):
                continue
            if not _zero_bounds(mins, maxs) and not _bounds_match(mins, maxs):
                continue
            anchor_hits.append((key, serial, pos, angles))
        if len(anchor_hits) == 1:
            key, serial, pos, angles = anchor_hits[0]
            self._tracked = (key, serial)
            return pos, angles
        if len(anchor_hits) > 1:
            return None

        # 2. Reload/post-drop identification by unique l12_coffin.mdl bounds
        # inside the coffin room, only when unambiguous.
        bounds_hits = []
        for key in props:
            entry = _entry(objects, key)
            if entry is None or entry[1] != "prop_dynamic":
                continue
            serial, _, pos, angles, mins, maxs = entry
            if _in_room(pos) and _bounds_match(mins, maxs):
                bounds_hits.append((key, serial, pos, angles))
        if len(bounds_hits) == 1:
            key, serial, pos, angles = bounds_hits[0]
            self._tracked = (key, serial)
            return pos, angles
        return None

    def suffix(self, objects) -> bytes:
        if not isinstance(objects, dict):
            return b""

        pose = None
        if self._tracked is not None:
            key, serial = self._tracked
            if key in objects:
                entry = _entry(objects, key)
                if entry is not None and entry[0] == serial and entry[1] == "prop_dynamic":
                    pose = (entry[2], entry[3])
                elif entry is not None:
                    # Serial or classname changed on this slot: drop old binding
                    # and attempt unambiguous re-identification.
                    self._tracked = None
                    pose = self._identify(objects)
                else:
                    return b""
            else:
                # Temporarily out of RB01 range: preserve identity, emit no suffix.
                return b""
        else:
            pose = self._identify(objects)

        if pose is None:
            return b""

        pos, angles = pose
        if not _near_anchor(pos):
            self._rope_cut = True

        mask = BIT_COFFIN
        if not self._rope_cut:
            mask |= BIT_ROPE_C1
        return _PACK.pack(CF01_MAGIC, mask, *pos, *angles)
