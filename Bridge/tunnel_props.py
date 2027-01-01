"""TN01 tunnel props: 3 prop_dynamic planks and 3 tracked prop_physics crates.

Pure Python, no I/O. Objects are ``objects[id]=(serial, classname, pos,
angles, mins, maxs)``. ``encode`` returns ``b''`` when no tunnel object is
present or tracked, else an 80-byte ``struct.pack('<4sI18f', b'TN01', mask,
*crate_poses)``. Planks only set mask bits; the 18 floats are the three crate
position/angle tuples.

Bits 0-2: prop_dynamic within 1.0 of (825.604, -2278, z) for
z=354.696, 369.696, 385.696. Bits 3-5: prop_physics crates first seen
within 6.0 of (858,-2302,355), (818,-2305,350), (833,-2313,384); once
bound they are followed by (id, serial) wherever they move. A present
object whose serial differs is a new entity: the old binding is dropped
and the object may bind again near its anchor. Disappeared tracked
crates keep their bit with a zero pose until a serial or class mismatch
clears the binding.
"""
from __future__ import annotations

import math
import struct

_PACK = struct.Struct("<4sI18f")
_DYNAMIC_ANCHORS = (
    (825.604, -2278.0, 354.696),
    (825.604, -2278.0, 369.696),
    (825.604, -2278.0, 385.696),
)
_DYNAMIC_TOL = 1.0
_PHYSICS_ANCHORS = (
    (858.0, -2302.0, 355.0),
    (818.0, -2305.0, 350.0),
    (833.0, -2313.0, 384.0),
)
_PHYSICS_TOL = 6.0
_MIN_Y = min(min(a[1] for a in _DYNAMIC_ANCHORS) - _DYNAMIC_TOL,
             min(a[1] for a in _PHYSICS_ANCHORS) - _PHYSICS_TOL)
_MAX_Y = max(max(a[1] for a in _DYNAMIC_ANCHORS) + _DYNAMIC_TOL,
             max(a[1] for a in _PHYSICS_ANCHORS) + _PHYSICS_TOL)


def _candidate(entry):
    # Only for new matches. A bound crate can move anywhere in the map.
    if not isinstance(entry, (tuple, list)) or len(entry) != 6 or entry[1] not in (
        "prop_dynamic", "prop_physics"
    ):
        return False
    pos = entry[2]
    if isinstance(pos, (list, tuple)) and len(pos) == 3 and isinstance(pos[1], float):
        return _MIN_Y <= pos[1] <= _MAX_Y
    return True  # Leave other representations to _entry's full validation.


def _vec3(value):
    try:
        if len(value) != 3:
            return None
        vec = tuple(float(v) for v in value)
    except (TypeError, ValueError):
        return None
    return vec if all(math.isfinite(v) for v in vec) else None


def _entry(objects, key):
    """Return (serial, classname, pos, angles) or None for a malformed entry."""
    try:
        entry = objects.get(key)
        if not isinstance(entry, (tuple, list)) or len(entry) != 6:
            return None
        serial, classname = entry[0], entry[1]
        pos, angles = _vec3(entry[2]), _vec3(entry[3])
        if pos is None or angles is None or not isinstance(classname, str):
            return None
        return serial, classname, pos, angles
    except (TypeError, ValueError):
        return None


def _near(pos, anchor, tol):
    return all(abs(pos[i] - anchor[i]) <= tol for i in range(3))


class TunnelProps:
    def __init__(self):
        self.reset()

    def reset(self):
        # slot -> (id, serial) for the three tracked physics crates.
        self._tracked = {}

    def encode(self, objects):
        if not isinstance(objects, dict):
            return b""
        mask = 0
        # Only these classes can match; sorted once, not once per anchor.
        props = sorted((key for key, entry in objects.items() if _candidate(entry)), key=repr)

        # Bits 0-2: prop_dynamic currently within tolerance of its anchor.
        for slot, anchor in enumerate(_DYNAMIC_ANCHORS):
            found = None
            for key in props:
                entry = _entry(objects, key)
                if entry is not None and entry[1] == "prop_dynamic" and _near(
                    entry[2], anchor, _DYNAMIC_TOL
                ):
                    found = entry
                    break
            if found is not None:
                mask |= 1 << slot

        # Validate all existing bindings first so a new slot cannot claim an
        # object already tracked by a later slot. Missing entities remain bound.
        claimed = set()
        valid = {}
        for slot in range(len(_PHYSICS_ANCHORS)):
            bound = self._tracked.get(slot)
            if bound is None:
                continue
            key, serial = bound
            entry = _entry(objects, key)
            if entry is not None and (entry[0] != serial or entry[1] != "prop_physics"):
                self._tracked.pop(slot, None)
                continue
            if key in claimed:
                self._tracked.pop(slot, None)
                continue
            claimed.add(key)
            valid[slot] = entry

        poses = []
        for slot, anchor in enumerate(_PHYSICS_ANCHORS):
            bound = self._tracked.get(slot)
            if bound is not None:
                entry = valid.get(slot)
                mask |= 1 << (3 + slot)
                if entry is not None:
                    poses.append(entry[2] + entry[3])
                else:
                    poses.append((0.0,) * 6)
                continue
            # (Re)bind the nearest unclaimed prop_physics near the anchor.
            best = None
            for key in props:
                if key in claimed:
                    continue
                entry = _entry(objects, key)
                if (
                    entry is not None
                    and entry[1] == "prop_physics"
                    and _near(entry[2], anchor, _PHYSICS_TOL)
                ):
                    best = (key, entry)
                    break
            if best is not None:
                self._tracked[slot] = (best[0], best[1][0])
                claimed.add(best[0])
                mask |= 1 << (3 + slot)
                poses.append(best[1][2] + best[1][3])
            else:
                poses.append((0.0,) * 6)

        if mask == 0:
            return b""
        return _PACK.pack(b"TN01", mask, *(value for pose in poses for value in pose))
