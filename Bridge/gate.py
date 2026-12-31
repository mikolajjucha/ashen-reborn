"""Per-sample GT01 gate state for one RB01 sample.

Pure and stateless: no entity IDs, serials, or memory between samples.
Missing, non-finite, malformed, or ambiguous matches encode 65535 for that
field; when both fields are missing the result is b''.
"""
from __future__ import annotations

import math
import struct

_DOOR_POINT = (-648.0, -2693.0)
_DOOR_BASE_Z = 352.0
_DOOR_TOP_Z = 672.0
_DOOR_NUMERIC_TOL = 0.05
_PROP_POINT = (-774.0, -3493.0, 276.0)
_TOL = 1.0
_MISSING = 65535
_PACK = struct.Struct("<4sHH")


def _origin(entity):
    try:
        if len(entity) < 4 or len(entity[2]) != 3:
            return None
        point = tuple(float(value) for value in entity[2])
    except (TypeError, ValueError):
        return None
    return point if all(math.isfinite(value) for value in point) else None


def _angles(entity):
    try:
        if len(entity) < 4 or len(entity[3]) != 3:
            return None
        angles = tuple(float(value) for value in entity[3])
    except (TypeError, ValueError):
        return None
    return angles if all(math.isfinite(value) for value in angles) else None


def _kind(entity):
    try:
        return entity[1] if len(entity) >= 2 else None
    except (TypeError, IndexError):
        return None


def _unique(objects, kind, predicate):
    hits = []
    if not isinstance(objects, dict):
        return None
    for entity in objects.values():
        if _kind(entity) != kind:
            continue
        origin = _origin(entity)
        if origin is not None and predicate(origin):
            hits.append(entity)
    return hits[0] if len(hits) == 1 else None


def encode_gate(objects) -> bytes:
    lift = _MISSING
    door = _unique(
        objects, "func_door",
        lambda p: abs(p[0] - _DOOR_POINT[0]) <= _TOL
        and abs(p[1] - _DOOR_POINT[1]) <= _TOL,
    )
    if door is not None:
        z = _origin(door)[2]
        if math.isfinite(z) and (
            _DOOR_BASE_Z - _DOOR_NUMERIC_TOL
            <= z
            <= _DOOR_TOP_Z + _DOOR_NUMERIC_TOL
        ):
            lift = max(0, min(3200, round((z - _DOOR_BASE_Z) * 10)))

    pitch = _MISSING
    prop = _unique(
        objects, "prop_dynamic",
        lambda p: all(abs(p[i] - _PROP_POINT[i]) <= _TOL for i in range(3)),
    )
    if prop is not None:
        angles = _angles(prop)
        if angles is not None:
            pitch = round(((angles[0] + 180.0) % 360.0) * 10)

    if lift == _MISSING and pitch == _MISSING:
        return b""
    return _PACK.pack(b"GT01", lift, pitch)
