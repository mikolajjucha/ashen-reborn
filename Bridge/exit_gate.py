"""Identification and EX01 suffix encoding for L00 door06.door (exit gate).

Pure Python, stateless, no I/O. Objects follow the RB01 layout:
``objects[entity_id] = (serial, classname, pos, angles, mins, maxs)``.

Identifies the unique ``func_door`` at Source XY ``(1407.64, 1512.0)`` with Z in
``[-256.0, -72.0]`` (184.0 Source units of travel) by position rather than
hardcoded entity IDs or serials. Encodes an optional 6-byte
``<4sH>`` ``EX01`` suffix containing ``lift`` in tenths of a Source unit
(``0..1840``). Returns ``b""`` (and hidden state) when missing, ambiguous,
out of range, malformed, non-finite, or on any map other than L00.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
import struct

EX01_MAGIC = b"EX01"
DOOR_CLASS = "func_door"
DOOR_ANCHOR_XY = (1407.64, 1512.0)
DOOR_CLOSED_Z = -256.0
DOOR_OPEN_Z = -72.0
DOOR_TRAVEL = DOOR_OPEN_Z - DOOR_CLOSED_Z
DOOR_XY_TOL = 1.0
DOOR_Z_TOL = 0.05
LIFT_MAX = 1840

_PACK = struct.Struct("<4sH")
_INT32_MIN = -(1 << 31)
_INT32_MAX = (1 << 31) - 1


@dataclass(frozen=True)
class ExitGateState:
    visible: bool
    entity_id: int | None = None
    serial: int | None = None
    displacement_z: float | None = None
    lift: int | None = None
    reason: str = ""


def _hidden(reason: str) -> ExitGateState:
    return ExitGateState(visible=False, reason=reason)


def _int32(value) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value if _INT32_MIN <= value <= _INT32_MAX else None


def _vec3(value) -> tuple[float, float, float] | None:
    try:
        if len(value) != 3:
            return None
        vec = tuple(float(v) for v in value)
    except (TypeError, ValueError):
        return None
    return vec if all(math.isfinite(v) for v in vec) else None


def _is_l00(map_name) -> bool:
    if isinstance(map_name, bytes):
        text = map_name.decode("ascii", errors="ignore")
    elif isinstance(map_name, str):
        text = map_name
    else:
        return False
    return text.strip().rstrip(":").lower() == "l00"


def _entry(objects: dict, key):
    """Return (entity_id, serial, classname, pos) or None."""
    entity_id = _int32(key)
    if entity_id is None:
        return None
    try:
        raw = objects.get(key)
        if not isinstance(raw, (tuple, list)) or len(raw) != 6:
            return None
        serial = _int32(raw[0])
        classname = raw[1]
        if serial is None or not isinstance(classname, str):
            return None
        pos = _vec3(raw[2])
        angles = _vec3(raw[3])
        mins = _vec3(raw[4])
        maxs = _vec3(raw[5])
        if pos is None or angles is None or mins is None or maxs is None:
            return None
        return entity_id, serial, classname, pos
    except (TypeError, ValueError):
        return None


def _matches_xy(pos: tuple[float, float, float]) -> bool:
    return (
        abs(pos[0] - DOOR_ANCHOR_XY[0]) <= DOOR_XY_TOL
        and abs(pos[1] - DOOR_ANCHOR_XY[1]) <= DOOR_XY_TOL
    )


def _displacement(z: float) -> float | None:
    if not (DOOR_CLOSED_Z - DOOR_Z_TOL <= z <= DOOR_OPEN_Z + DOOR_Z_TOL):
        return None
    return max(0.0, min(DOOR_TRAVEL, z - DOOR_CLOSED_Z))


def identify_exit_gate(objects, map_name: str | bytes = "L00") -> ExitGateState:
    """Identify the unique L00 exit func_door in one RB01 sample."""
    if not _is_l00(map_name):
        return _hidden("wrong_map")
    if not isinstance(objects, dict):
        return _hidden("missing")

    hits = []
    for key in sorted((k for k, raw in objects.items()
                       if isinstance(raw, (tuple, list)) and len(raw) == 6 and raw[1] == DOOR_CLASS), key=repr):
        entry = _entry(objects, key)
        if entry is None or entry[2] != DOOR_CLASS:
            continue
        entity_id, serial, _, pos = entry
        if _matches_xy(pos):
            hits.append((entity_id, serial, pos))

    if not hits:
        return _hidden("missing")
    if len(hits) > 1:
        return _hidden("ambiguous")

    entity_id, serial, pos = hits[0]
    dz = _displacement(pos[2])
    if dz is None:
        return _hidden("out_of_range")

    lift = max(0, min(LIFT_MAX, int(round(dz * 10.0))))
    return ExitGateState(
        visible=True,
        entity_id=entity_id,
        serial=serial,
        displacement_z=dz,
        lift=lift,
        reason="ok",
    )


def encode_exit_gate(objects, map_name: str | bytes = "L00") -> bytes:
    """Encode the optional L00 ``EX01 <4sH>`` suffix or return ``b''``."""
    state = identify_exit_gate(objects, map_name=map_name)
    if not state.visible or state.lift is None:
        return b""
    return _PACK.pack(EX01_MAGIC, state.lift)
