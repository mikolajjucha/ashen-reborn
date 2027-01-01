"""Stateful PL01 suffix for the four L00 breakable boards and loose beam."""
from __future__ import annotations

import math
import struct

_BOARDS = (
    (249.073, -2453.0, 25.806),
    (256.782, -2445.0, 23.668),
    (250.277, -2437.25, 25.472),
    (242.568, -2445.25, 27.61),
)
_BEAM_START = (347.0, -2341.0, 202.0)
_BEAM_MINS = (-6.9064345, -7.8923612, -0.7377480)
_BEAM_MAXS = (10.0104036, 9.0037165, 51.3863335)
_BEAM_ROOM = ((100.0, 950.0), (-2850.0, -2150.0), (-250.0, 400.0))
_BOUNDS_TOLERANCE = 0.01
_PACK = struct.Struct("<4sI6f")
_BOARD_BITS = (1 << 4) - 1


def _kind(entity):
    try:
        return entity[1] if len(entity) >= 4 else None
    except (TypeError, IndexError):
        return None


def _vector(entity, index):
    try:
        values = entity[index]
        if len(values) != 3:
            return None
        result = tuple(float(value) for value in values)
    except (TypeError, ValueError, IndexError):
        return None
    return result if all(math.isfinite(value) for value in result) else None


def _near(a, b, radius):
    return math.dist(a, b) <= radius


def _beam_bounds_match(entity):
    mins, maxs = _vector(entity, 4), _vector(entity, 5)
    return (mins is not None and maxs is not None
            and all(abs(a - b) <= _BOUNDS_TOLERANCE for a, b in zip(mins, _BEAM_MINS))
            and all(abs(a - b) <= _BOUNDS_TOLERANCE for a, b in zip(maxs, _BEAM_MAXS)))


def _in_beam_room(pos):
    return pos is not None and all(low <= value <= high
                                   for value, (low, high) in zip(pos, _BEAM_ROOM))


class Planks:
    """Event-state board bits plus the beam's latched Source identity.

    A board is visible once it has been positively matched and stays
    visible until the generation ends or the boards are destroyed by the
    explicit ``tuto_physics.break.clip.Kill()`` console event (handled in
    Campaign.console_input).  Mere absence of samples never hides or
    breaks anything, and after an F9 reset the initial visibility is
    rebuilt from positive matches alone.
    """

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.beam_identity = None
        self.ever_matched = 0
        self.broken = False
        self.seen = False

    def break_boards(self) -> bool:
        """Latch the four boards destroyed until the next reset.

        Only the boards are affected; the loose beam keeps its own
        tracking.  Returns True when this call changed the state.
        """
        if self.broken:
            return False
        self.broken = True
        self.seen = True
        return True

    def encode(self, objects) -> bytes:
        if not isinstance(objects, dict):
            return b""

        mask = 0
        # After break_boards() the boards are gone for this generation:
        # skip board matching entirely so an ambiguous or contradicted
        # physics prop can never hold back the destroyed mask.
        boards = () if self.broken else _BOARDS
        props = [entity for entity in objects.values()
                 if _kind(entity) in ("prop_dynamic", "prop_physics")] if boards else []
        for bit, point in enumerate(boards):
            matches = []
            contradicted = False
            for entity in props:
                pos = _vector(entity, 2)
                if pos is None or not _near(pos, point, 1.0):
                    continue
                if _kind(entity) == "prop_dynamic":
                    matches.append(entity)
                elif _kind(entity) == "prop_physics":
                    contradicted = True
            # An ambiguous or contradicted board sample emits nothing at
            # all, so UE keeps the last confirmed visibility instead of
            # acting on a guess.
            if len(matches) > 1 or (contradicted and not matches):
                return b""
            if len(matches) == 1:
                mask |= 1 << bit
                self.ever_matched |= 1 << bit
        # Once positively matched, a board stays in the mask until the
        # break event or a reset; short sample dropouts change nothing.
        mask |= self.ever_matched
        if self.broken:
            mask &= ~_BOARD_BITS

        beam = None
        if self.beam_identity is None:
            matches = []
            for entity_id, entity in objects.items():
                pos = _vector(entity, 2)
                if _kind(entity) == "prop_physics" and pos is not None and _near(pos, _BEAM_START, 3.0):
                    angles = _vector(entity, 3)
                    if angles is not None:
                        matches.append((entity_id, entity))
            if len(matches) == 1:
                entity_id, entity = matches[0]
                self.beam_identity = (entity_id, entity[0])
                beam = entity
            else:
                # After a save reload Source may assign a new ID and the beam
                # may already have moved. Bounds uniquely identify Beam10 here.
                matches = []
                for entity_id, entity in objects.items():
                    pos = _vector(entity, 2)
                    angles = _vector(entity, 3)
                    if (_kind(entity) == "prop_physics" and _in_beam_room(pos)
                            and angles is not None and _beam_bounds_match(entity)):
                        matches.append((entity_id, entity))
                if len(matches) == 1:
                    entity_id, entity = matches[0]
                    self.beam_identity = (entity_id, entity[0])
                    beam = entity
        else:
            entity_id, serial = self.beam_identity
            entity = objects.get(entity_id)
            if entity is not None and len(entity) >= 4 and entity[0] == serial and _kind(entity) == "prop_physics":
                beam = entity

        beam_values = (0.0,) * 6
        if beam is not None:
            pos, angles = _vector(beam, 2), _vector(beam, 3)
            if pos is not None and angles is not None:
                mask |= 1 << 4
                beam_values = (*pos, *angles)

        # After the first detection (or the break event), keep emitting
        # PL01 so the current event state reaches UE every sample.
        if mask:
            self.seen = True
        if not self.seen:
            return b""
        return _PACK.pack(b"PL01", mask, *beam_values)
