"""UN01 Source observations for the active L00 npc_undead.

Pure Python, no I/O. Objects are ``objects[id] = (serial, classname, pos,
angles, mins, maxs)``.

- ``reset()`` clears tracked entity identity and live-yaw state (on map
  load/spawn).
- ``suffix(objects) -> bytes`` returns ``b""`` without proof of the undead's
  identity or presence in the current sample, else a 28-byte
  ``struct.pack("<4sii4f", b"UN01", entity_id, serial, x, y, z, yaw)`` in
  Source coordinates.
- ``impale_event(raw)`` consumes exact Source console evidence for the
  kick/impale/spawn flow (feed only on live L00).
- ``suffix_un02(objects) -> bytes`` returns ``b""`` unless the first kicked
  target is engaged and present, else a 32-byte
  ``struct.pack("<4sii4fI", b"UN02", entity_id, serial, x, y, z, yaw,
  phase)`` where xyz is the RAW target position (UE adds +8 for aim)
  and phase is 1 (falling), 2 (lying) or 3 (impaled, only from
  canFinish/relayB Source events). No data means no suffix; positions
  are never fabricated. ``impale_state`` mirrors the last evaluation
  for telemetry or None. ``impale_active`` stays true from engagement
  (confirmed kick or observed fall) until the hall handoff, so the
  caller can suppress UN01 for the same character while UN02 has no
  confirmed position.

RB01 currently reports constant ``0.0`` angles for ``npc_undead``; until a real
non-zero yaw is observed for the tracked entity, the matching static BSP yaw
is used for calibration only (no synthetic animation or heading estimation).
"""
from __future__ import annotations

import math
import struct

_PACK = struct.Struct("<4sii4f")
UN01_MAGIC = b"UN01"
_PACK2 = struct.Struct("<4sii4fI")
UN02_MAGIC = b"UN02"

# Impale flow tokens, exact as in Tests/undead_route.py / Tests/impale_route.py.
_KICK_TOKEN = b"tuto_kick_undead.game_text3b.relay.Trigger()"
_ON_DEATH_LINE = b"input tuto_kick_undead.npc_undead: canFinish.SetValueTest(1)"
_RELAY_B_LINE = b"input canFinish: tuto_GroundImpale.game_textb.relay.Trigger()"
_SPAWN_TOKEN = b"tuto_slashes.npc_undead_01.template.ForceSpawn()"

# Pit target window, identical to Tests/impale_route.py.
_PIT_X = (1280.0, 1536.0)
_PIT_Y = (-1050.0, -500.0)
_PIT_MARGIN = 30.0
_PIT_FLOOR_Z = (-425.0, -180.0)
_TARGET_Z = (-425.0, 15.0)
_FALL_Z = -40.0  # below ledge START_Z: the old npc is falling into the pit
# NOTE: xyz is packed RAW; UE adds IMPALE_AIM_Z (+8) on its side.

# Verified in RB_HOST/runs/verify_1798650106_590127 (q3595..3679):
# npc_undead id=2 serial=448 at (1408.0, -1050.2, 0.0..0.03125), BSP yaw 90.
UNDEAD_ANCHOR = (1408.0, -1050.2, 0.0)
UNDEAD_BSP_YAW = 90.0
_ANCHOR_RADIUS = 3.0

# Alternating L00 hall templates from BSP. In verify_1798652188_612528:
# id=214 serial=844 appeared at (1504.0, -112.0, -394.0) (q1617..1618) and
# settled to (1504.0, -112.0, -399.63) (q1619..1684), then shifted slightly
# to (1504.077, -112.32, -399.63) (q1685..1687).
# Each entry is (anchor_xyz, bsp_yaw, xy_radius, z_down, z_up).
UNDEAD_HALL_ANCHORS = (
    ((1504.0, -112.0, -394.0), 240.0, 3.0, 12.0, 48.0),
    ((1220.0, -404.0, -372.0), 30.0, 3.0, 12.0, 48.0),
)
UNDEAD_ANCHORS = (
    (UNDEAD_ANCHOR, UNDEAD_BSP_YAW, _ANCHOR_RADIUS, _ANCHOR_RADIUS, _ANCHOR_RADIUS),
    *UNDEAD_HALL_ANCHORS,
)

_INT32_MIN = -(1 << 31)
_INT32_MAX = (1 << 31) - 1


def _int32(value):
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value if _INT32_MIN <= value <= _INT32_MAX else None


def _vec3(value):
    try:
        if len(value) != 3:
            return None
        vec = tuple(float(v) for v in value)
    except (TypeError, ValueError):
        return None
    return vec if all(math.isfinite(v) for v in vec) else None


def _kind(raw):
    """Classname of a raw RB01 row, "" if malformed: a cheap filter before _entry."""
    if isinstance(raw, (tuple, list)) and len(raw) == 6 and isinstance(raw[1], str):
        return raw[1]
    return ""


def _entry(objects, key):
    """Return (entity_id, serial, classname, pos, angles, mins, maxs) or None."""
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
        return entity_id, serial, classname, pos, angles, mins, maxs
    except (TypeError, ValueError):
        return None


def _in_target_window(pos) -> bool:
    x, y, z = pos
    return (_PIT_X[0] - _PIT_MARGIN <= x <= _PIT_X[1] + _PIT_MARGIN
            and _PIT_Y[0] - _PIT_MARGIN <= y <= _PIT_Y[1] + _PIT_MARGIN
            and _TARGET_Z[0] <= z <= _TARGET_Z[1])


def _on_floor(z) -> bool:
    return _PIT_FLOOR_Z[0] <= z <= _PIT_FLOOR_Z[1]


def _match_anchor(pos) -> float | None:
    """Return BSP yaw if pos matches a known L00 undead template, else None."""
    if math.dist(pos, UNDEAD_ANCHOR) <= _ANCHOR_RADIUS:
        return UNDEAD_BSP_YAW
    x, y, z = pos
    for (ax, ay, az), yaw, xy_radius, z_down, z_up in UNDEAD_HALL_ANCHORS:
        if (
            math.hypot(x - ax, y - ay) <= xy_radius
            and (az - z_down) <= z <= (az + z_up)
        ):
            return yaw
    return None


class Undead:
    """Track the active L00 npc_undead by unambiguous anchor identity."""

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self._tracked = None  # (entity_id, serial)
        self._bsp_yaw = UNDEAD_BSP_YAW
        self._has_live_yaw = False
        self._impale_victim = None  # (entity_id, serial) of the first kicked npc
        self._impale_engaged = False
        self._kick = False
        self._ondeath = False
        self._relay_b = False
        self._spawn = False
        self._impale_done = False
        self.impale_state = None  # (phase, id, serial, x, y, z, yaw, kind)

    def _identify(self, objects):
        hits = []
        for key in sorted((k for k, raw in objects.items() if _kind(raw) == "npc_undead"), key=repr):
            entry = _entry(objects, key)
            if entry is None:
                continue
            entity_id, serial, _, pos, angles, _, _ = entry
            anchor_yaw = _match_anchor(pos)
            if anchor_yaw is not None:
                hits.append((entity_id, serial, pos, angles, anchor_yaw))
        if len(hits) != 1:
            return None
        entity_id, serial, pos, angles, anchor_yaw = hits[0]
        self._tracked = (entity_id, serial)
        self._bsp_yaw = anchor_yaw
        self._has_live_yaw = False
        return entity_id, serial, pos, angles

    def _yaw(self, angles) -> float:
        raw_yaw = angles[1]
        if raw_yaw != 0.0:
            self._has_live_yaw = True
            return raw_yaw
        return 0.0 if self._has_live_yaw else self._bsp_yaw

    def impale_event(self, raw) -> None:
        """Consume exact Source console evidence for kick/impale/spawn."""
        if not isinstance(raw, (bytes, bytearray)):
            return
        line = bytes(raw).removesuffix(b"\n").removesuffix(b"\r")
        if line == _ON_DEATH_LINE:
            self._ondeath = True
        elif line == _RELAY_B_LINE:
            self._relay_b = True
        elif line.startswith(b"input ") and _KICK_TOKEN in line:
            self._kick = True
        elif line.startswith(b"input ") and _SPAWN_TOKEN in line:
            self._spawn = True

    def suffix_un02(self, objects) -> bytes:
        """UN02 impale target in the UN01 slot (manual L00 only, see campaign).

        Tracks only the first kicked npc (the old UN01 identity, rebound
        to the live pit npc after a confirmed kick) plus its unique
        related prop_ragdoll body. A live npc_undead in the pit always
        wins; the body is used only with no live npc at all, and never
        swapped in randomly. Ambiguous bodies mean no suffix. Phase 3
        comes solely from canFinish/relayB Source events, never from
        aiming. After impale plus the hall spawn, hands back to UN01.
        """
        self.impale_state = None
        if self._impale_done or not isinstance(objects, dict):
            return b""
        if (self._ondeath or self._relay_b) and self._spawn:
            # Impaled and the next hall NPC spawned: hand back to UN01.
            self._impale_done = True
            self._tracked = None
            self._bsp_yaw = UNDEAD_BSP_YAW
            self._has_live_yaw = False
            return b""
        npcs = []
        rags = []
        for key in sorted((k for k, raw in objects.items()
                           if _kind(raw) == "npc_undead" or "ragdoll" in _kind(raw).lower()), key=repr):
            entry = _entry(objects, key)
            if entry is None or not _in_target_window(entry[3]):
                continue
            entity_id, serial, classname, pos, angles, _, _ = entry
            if classname == "npc_undead":
                npcs.append((entity_id, serial, pos, angles))
            elif "ragdoll" in classname.lower():
                rags.append((entity_id, serial, pos, angles, classname))
        if self._impale_victim is None:
            if self._tracked is not None:
                self._impale_victim = self._tracked
            elif self._kick and len(npcs) == 1:
                self._impale_victim = (npcs[0][0], npcs[0][1])
            else:
                return b""
        victim = next((n for n in npcs if (n[0], n[1]) == self._impale_victim),
                      None)
        if victim is None and self._kick and len(npcs) == 1:
            # Same live npc under a fresh key: rebind instead of guessing.
            victim = npcs[0]
            self._impale_victim = (victim[0], victim[1])
        if self._kick or (victim is not None and victim[2][2] < _FALL_Z):
            self._impale_engaged = True
        if not self._impale_engaged:
            return b""  # neither confirmed kick nor observed fall
        target = None
        kind = ""
        if victim is not None:
            target, kind = victim, "npc_undead"
        elif not npcs and len(rags) == 1:
            target, kind = rags[0][:4], rags[0][4]
        else:
            return b""
        if self._ondeath or self._relay_b:
            phase = 3
        elif _on_floor(target[2][2]):
            phase = 2
        else:
            phase = 1
        if phase not in (1, 2, 3):
            return b""
        entity_id, serial, pos, angles = target
        x, y, z = pos
        yaw = angles[1]
        self.impale_state = (phase, entity_id, serial, x, y, z, yaw, kind)
        return _PACK2.pack(UN02_MAGIC, entity_id, serial, x, y, z, yaw, phase)

    @property
    def impale_active(self) -> bool:
        """True while the impale window owns the UN01 slot."""
        return self._impale_engaged and not self._impale_done

    def suffix(self, objects) -> bytes:
        if not isinstance(objects, dict):
            return b""

        match = None
        if self._tracked is not None:
            key, serial = self._tracked
            if key in objects:
                entry = _entry(objects, key)
                if entry is not None and entry[1] == serial and entry[2] == "npc_undead":
                    match = (entry[0], entry[1], entry[3], entry[4])
                elif entry is not None:
                    # Serial or classname changed on this slot: drop old binding
                    # and require unambiguous re-confirmation at a known anchor.
                    self._tracked = None
                    self._bsp_yaw = UNDEAD_BSP_YAW
                    self._has_live_yaw = False
                    match = self._identify(objects)
                else:
                    return b""
            else:
                # Absent from RB01 sample: do not render on disappearance.
                # Re-bind only if a replacement is unambiguously confirmed at
                # a known anchor; otherwise keep prior identity for transient gaps.
                match = self._identify(objects)
                if match is None:
                    return b""
        else:
            match = self._identify(objects)

        if match is None:
            return b""

        entity_id, serial, pos, angles = match
        yaw = self._yaw(angles)
        return _PACK.pack(UN01_MAGIC, entity_id, serial, *pos, yaw)
