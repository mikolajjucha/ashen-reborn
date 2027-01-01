"""Identification and hanging-grid placement for L00 door05.door (arena gate).

Pure Python, no I/O, no packet changes. Objects follow the RB01 layout:
``objects[entity_id] = (serial, classname, pos, angles, mins, maxs)``.

Identifies the ``func_door`` at Source XY ``(1408.0, 120.0)`` with Z in
``[-296.5, -112.5]`` (including already-open checkpoints) by position and
actual ``(entity_id, serial)`` rather than hardcoded IDs. Returns a visible
hanging grid mesh transform at ``(1371.0, 121.0, -414.0) + (0, 0, dz)`` with
``yaw = 180.0``, or a hidden state when missing, ambiguous, out of range,
malformed, or on any map other than L00.
"""
from __future__ import annotations

from dataclasses import dataclass
import math

DOOR_CLASS = "func_door"
DOOR_ANCHOR_XY = (1408.0, 120.0)
DOOR_CLOSED_Z = -296.5
DOOR_OPEN_Z = -112.5
DOOR_TRAVEL = DOOR_OPEN_Z - DOOR_CLOSED_Z
DOOR_XY_TOL = 1.0
DOOR_Z_TOL = 0.05

MESH_BASE_ORIGIN = (1371.0, 121.0, -414.0)
MESH_YAW = 180.0

_INT32_MIN = -(1 << 31)
_INT32_MAX = (1 << 31) - 1


@dataclass(frozen=True)
class ArenaGateState:
    visible: bool
    entity_id: int | None = None
    serial: int | None = None
    displacement_z: float | None = None
    origin: tuple[float, float, float] | None = None
    yaw: float | None = None
    reason: str = ""


def _hidden(reason: str) -> ArenaGateState:
    return ArenaGateState(visible=False, reason=reason)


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


class ArenaGate:
    """Track L00 door05.door by position and live (entity_id, serial)."""

    def __init__(self) -> None:
        self.reset()

    @property
    def tracked(self) -> tuple[int, int] | None:
        return self._tracked

    def reset(self) -> None:
        self._tracked: tuple[int, int] | None = None

    def update(self, objects, map_name: str | bytes = "L00") -> ArenaGateState:
        if not _is_l00(map_name):
            self._tracked = None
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
            self._tracked = None
            return _hidden("ambiguous")

        entity_id, serial, pos = hits[0]
        dz = _displacement(pos[2])
        if dz is None:
            self._tracked = None
            return _hidden("out_of_range")

        # Bind (or re-bind after unambiguous reload/checkpoint change) to the
        # actual observed entity identity instead of hardcoded IDs.
        self._tracked = (entity_id, serial)
        origin = (
            MESH_BASE_ORIGIN[0],
            MESH_BASE_ORIGIN[1],
            MESH_BASE_ORIGIN[2] + dz,
        )
        return ArenaGateState(
            visible=True,
            entity_id=entity_id,
            serial=serial,
            displacement_z=dz,
            origin=origin,
            yaw=MESH_YAW,
            reason="ok",
        )


def identify_arena_gate(objects, map_name: str | bytes = "L00") -> ArenaGateState:
    """Stateless single-sample helper wrapping :class:`ArenaGate`."""
    return ArenaGate().update(objects, map_name=map_name)
