"""Per-sample key and door state for the L00 AR03 header flags.

The lower 16 flag bits belong to the existing channel encoder.  This module
only produces bits 16..30; bit 31 stays clear.  Targets are matched using the
classes and initial origins from Tests/first_door.py and the L00 BSP.  Entity
identity is (id, serial) and is cleared on map spawn/load.  Missing entities
and incomplete samples encode no data instead of inferred state.

The final crystal door (door04) and its lock (socle_end) reuse bits 17..30
for shift and lock angle, exactly as the first door; campaign sets the free
low bit 6 (FINAL_SELECT) in samples where the final pair supplied the data.
RB01 reports non-NPC entities only within 950 units and the two door pairs
are far apart, so the pairs can never be observed in the same sample and
sharing the bits (and the UE Door/Inserted meshes) is unambiguous.
"""
from __future__ import annotations

import math

KEY_CLASS = "prop_physics"
DOOR_CLASS = "func_door"
LOCK_CLASS = "func_door_rotating"

KEY_POINT = (-647.0, -4100.87, 232.0)
DOOR_POINT = (-638.86, -3790.98, 352.0)
LOCK_POINT = (-647.5, -3800.0, 240.5)

# door04 (func_door, movedir -Y) and socle_end (func_door_rotating): the
# door01 layout rotated -90 degrees in Source, so the lock sits the same
# rotated offset from its door and follows the door's -Y travel.
FINAL_DOOR_POINT = (1577.02, 2758.86, 192.0)
FINAL_LOCK_POINT = (1568.0, 2767.5, 80.5)

# RB01 omits non-NPC entities farther than 950 Source units from the player.
# The BSP says socle_start.combine is parented to door01.door, so the lock's
# origin follows the door's +X translation.
RANGE = 950.0
MATCH_RADIUS = 3.0
DOOR_YZ_RADIUS = 2.0
DOOR_X_TOLERANCE = 2.0

KEY_PRESENT = 1 << 16
DOOR_SAMPLE = 1 << 17
DOOR_SHIFT_SHIFT = 18
DOOR_SHIFT_MAX = 64
LOCK_SAMPLE = 1 << 25
LOCK_ANGLE_SHIFT = 26
LOCK_ANGLE_MAX = 31

# Low-flags selector for the final pair; set by campaign, not by encode(),
# and deliberately outside ENTRANCE_MASK (bits 16..30).
FINAL_SELECT = 1 << 6

DOOR_SHIFT_MASK = 0x7F << DOOR_SHIFT_SHIFT
LOCK_ANGLE_MASK = 0x1F << LOCK_ANGLE_SHIFT
ENTRANCE_MASK = (
    KEY_PRESENT | DOOR_SAMPLE | DOOR_SHIFT_MASK | LOCK_SAMPLE | LOCK_ANGLE_MASK
)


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


def _player(objects):
    entity = objects.get(1)
    if not entity or len(entity) < 4 or entity[1] != "player":
        return None
    return _origin(entity)


def _in_range(origin, player):
    # Campaign passes complete RB01 objects, but keep the standalone helper
    # usable for synthetic samples without a player record.
    return player is None or math.dist(origin, player) <= RANGE


def _near(objects, kind, point, player, radius=MATCH_RADIUS):
    hits = []
    for entity_id, entity in objects.items():
        try:
            if entity[1] != kind:
                continue
        except (IndexError, TypeError):
            continue
        origin = _origin(entity)
        if origin is None or not _in_range(origin, player):
            continue
        if math.dist(origin, point) < radius:
            hits.append((entity_id, entity, origin))
    return hits


def _door_candidates(objects, player, point=DOOR_POINT, axis=0, direction=1):
    """Find a door anywhere along its known 0..64 unit opening travel.

    ``axis``/``direction`` give the travel coordinate: door01 opens along
    +X, door04 along -Y; the other two coordinates stay at the origin.
    """
    hits = []
    fixed = [index for index in range(3) if index != axis]
    for entity_id, entity in objects.items():
        try:
            if entity[1] != DOOR_CLASS:
                continue
        except (IndexError, TypeError):
            continue
        origin = _origin(entity)
        if origin is None or not _in_range(origin, player):
            continue
        travel = (origin[axis] - point[axis]) * direction
        if (all(abs(origin[index] - point[index]) < DOOR_YZ_RADIUS for index in fixed)
                and -DOOR_X_TOLERANCE <= travel
                <= DOOR_SHIFT_MAX + DOOR_X_TOLERANCE):
            hits.append((entity_id, entity, origin))
    return hits


def _lock_flags(entity, baseline):
    angles = _angles(entity)
    if angles is None:
        return 0
    angle = max(
        abs((a - b + 180.0) % 360.0 - 180.0)
        for a, b in zip(angles, baseline)
    )
    angle = max(0.0, min(90.0, angle))
    quantized = max(0, min(LOCK_ANGLE_MAX, int(round(angle * LOCK_ANGLE_MAX / 90.0))))
    return LOCK_SAMPLE | (quantized << LOCK_ANGLE_SHIFT)


class Entrance:
    """Track key, door01 and its rotating lock without timers or stale data."""

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.inserted = None
        self.key = None
        self.door = None
        self.lock = None
        self.final_door = None
        self.final_lock = None
        # True only for a sample whose bits 17..30 came from the final pair.
        self.final = False

    def _bound(self, objects, binding, kind, player):
        entity_id, serial = binding[:2]
        try:
            entity = objects.get(entity_id)
        except (AttributeError, TypeError):
            return None, None, True
        if entity is None:
            # Outside RB01's 950-unit window (or missing): keep the binding so
            # a later in-range sample can resume, but emit no data now.
            return None, None, False
        try:
            if entity[0] != serial or entity[1] != kind:
                return None, None, True
        except (IndexError, TypeError):
            return None, None, True
        origin = _origin(entity)
        if origin is None or not _in_range(origin, player):
            return None, None, False
        return entity, origin, False

    def encode(self, objects) -> int:
        """Return bits 16..30 for one accepted L00 RB01 sample."""
        if not isinstance(objects, dict):
            return 0
        player = _player(objects)
        flags = self._key(objects, player)
        door_flags, door_shift = self._door(objects, player)
        final_flags, final_shift = self._final_door(objects, player)
        final_lock_flags = self._final_lock(objects, player, final_shift)
        # A clock is never proof of opening: only an observed final door or
        # lock sample selects the final pair for the shared bits 17..30.
        self.final = bool(final_flags or final_lock_flags)
        if self.final:
            flags |= final_flags | final_lock_flags
        else:
            flags |= door_flags
            flags |= self._lock(objects, player, door_shift)
        return flags & ENTRANCE_MASK

    def _key(self, objects, player):
        entity = None
        if self.key is not None:
            entity, _, clear = self._bound(objects, self.key, KEY_CLASS, player)
            if clear:
                self.key = None
        if entity is None and self.key is None:
            hits = _near(objects, KEY_CLASS, KEY_POINT, player)
            if len(hits) == 1:
                entity_id, entity, _ = hits[0]
                self.key = (entity_id, entity[0])
        return KEY_PRESENT if entity is not None else 0

    def _door(self, objects, player):
        entity = origin = None
        if self.door is not None:
            entity, origin, clear = self._bound(objects, self.door, DOOR_CLASS, player)
            if clear:
                self.door = None
        if entity is None and self.door is None:
            hits = _door_candidates(objects, player)
            if len(hits) == 1:
                entity_id, entity, origin = hits[0]
                self.door = (entity_id, entity[0])
        if entity is None or origin is None:
            return 0, None
        x, y, z = origin
        if math.dist((y, z), DOOR_POINT[1:]) >= DOOR_YZ_RADIUS:
            return 0, None
        shift = x - DOOR_POINT[0]
        units = max(0, min(DOOR_SHIFT_MAX, round(shift)))
        return DOOR_SAMPLE | (int(units) << DOOR_SHIFT_SHIFT), shift

    def _lock(self, objects, player, door_shift):
        entity = None
        if self.lock is not None:
            entity, _, clear = self._bound(objects, self.lock, LOCK_CLASS, player)
            if clear:
                self.lock = None
        if entity is None and self.lock is None:
            expected = (
                LOCK_POINT[0] + (door_shift if door_shift is not None else 0.0),
                LOCK_POINT[1],
                LOCK_POINT[2],
            )
            hits = _near(objects, LOCK_CLASS, expected, player)
            if len(hits) == 1:
                entity_id, candidate, _ = hits[0]
                # socle_start.combine has a confirmed BSP base angle of
                # (0, 0, 0). A save can expose it already rotated by 45/90
                # (even before the door moves), so never use the first
                # sample as the baseline.
                self.lock = (entity_id, candidate[0], (0.0, 0.0, 0.0))
                entity = candidate
        if entity is None or self.lock is None:
            return 0
        return _lock_flags(entity, self.lock[2])

    def _final_door(self, objects, player):
        entity = origin = None
        if self.final_door is not None:
            entity, origin, clear = self._bound(objects, self.final_door, DOOR_CLASS, player)
            if clear:
                self.final_door = None
        if entity is None and self.final_door is None:
            hits = _door_candidates(objects, player, FINAL_DOOR_POINT, axis=1, direction=-1)
            if len(hits) == 1:
                entity_id, entity, origin = hits[0]
                self.final_door = (entity_id, entity[0])
        if entity is None or origin is None:
            return 0, None
        x, y, z = origin
        if math.dist((x, z), (FINAL_DOOR_POINT[0], FINAL_DOOR_POINT[2])) >= DOOR_YZ_RADIUS:
            return 0, None
        shift = FINAL_DOOR_POINT[1] - y
        units = max(0, min(DOOR_SHIFT_MAX, round(shift)))
        return DOOR_SAMPLE | (int(units) << DOOR_SHIFT_SHIFT), shift

    def _final_lock(self, objects, player, door_shift):
        entity = None
        if self.final_lock is not None:
            entity, _, clear = self._bound(objects, self.final_lock, LOCK_CLASS, player)
            if clear:
                self.final_lock = None
        if entity is None and self.final_lock is None:
            # Like socle_start on door01, socle_end follows its door's travel.
            expected = (
                FINAL_LOCK_POINT[0],
                FINAL_LOCK_POINT[1] - (door_shift if door_shift is not None else 0.0),
                FINAL_LOCK_POINT[2],
            )
            hits = _near(objects, LOCK_CLASS, expected, player)
            if len(hits) == 1:
                entity_id, candidate, _ = hits[0]
                self.final_lock = (entity_id, candidate[0], (0.0, 0.0, 0.0))
                entity = candidate
        if entity is None or self.final_lock is None:
            return 0
        return _lock_flags(entity, self.final_lock[2])
