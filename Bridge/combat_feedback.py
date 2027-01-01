"""FX01 hit feedback for manual L00 (kind + victim + hit point).

Pure Python, no I/O. Contract (both manual-L00 sides): after the optional
EX01 suffix, FX01 ``struct.pack("<4sIIII6f", b"FX01", counter, kind,
victim_id, flags, hx, hy, hz, fx, fy, fz)`` (44 bytes, little endian):
counter (starts 0), last kind (0 none, 1 confirmed enemy hit, 2 enemy
death, 3 player damage), victim entity id (0 unknown), flags (bit0 chest
open, bit1 detached camera, bit2 valid hit point; all other bits zero),
raw Source hit xyz (torso, not feet) and the CURRENT raw Source
player-feet xyz on every sample. Counter, kind, victim and hit point
are held until the next event and reset on generation change.

Hits and kills come ONLY from reliable Source console events mirrored
from Tests/slash_route.py, Tests/arena_waves_route.py and the manual
tokens: canBigSlash TEST->ADD chains and case InValue (ordered 1..4),
arena DeadCounterBis InValue (increasing 1..5), first-blood death, impale
OnDeath/relayB (deduped pair), and the arena hit relays observed by
Glimmer (playerHitWithSlash / playerHitWithBigSlash: the player lands a
slash on an enemy). Each slash TEST->ADD->InValue chain is ONE hit:
a completed chain only arms a hit, emitted after 20 ms unless a death
arrives first; a death within 0.3 s for the same victim upgrades the
hit in place (no double splash, no counter bump); firstblood and arena
Case01 describe the same death. Repeated TEST
lines never emit (never from input or attempt alone). Kind 3 has no
reliable Source token in the available code and is never fabricated.

Each emitted event is attributed to a reliable nearby enemy NPC on the
same floor in the fresh-camera field of view from recent samples
(including a disappearing one); without one the event still counts
but carries no position (victim 0, bit2 clear, zeros). For the
same-victim upgrade, crosshair confirmation (an enemy near the aim
within 12 degrees) suffices when no certain position exists.
All timestamps share time.monotonic_ns: packet times for samples,
processing time for console lines.
"""
from __future__ import annotations

import math
import re
import struct
import time

_PACK = struct.Struct("<4sIIII6f")
FX01_MAGIC = b"FX01"

KIND_NONE = 0
KIND_HIT = 1
KIND_DEATH = 2
KIND_PLAYER_DAMAGE = 3  # defined by contract; no reliable Source token

FLAG_CHEST_OPEN = 1 << 0
FLAG_DETACHED_CAM = 1 << 1
FLAG_HIT_POS = 1 << 2

ENEMY_CLASSES = {"npc_undead", "npc_necro_guard", "npc_necro_guard_bow"}
# Enemies of the later maps; L00 keeps its own list.
LATER_ENEMIES = ENEMY_CLASSES | {"npc_ghoul", "npc_cyclope_undead"}
TORSO_DZ = 42.0  # arena_waves TORSO_Z: torso point, not feet
NEAR_DIST = 150.0
FOV_HALF_DEG = 45.0
FLOOR_DZ = 120.0
SEEN_WINDOW_NS = 1_000_000_000
# Source reports some deaths about a second after the NPC entity is gone (kicked
# into spikes, ragdolled first) and by then it may lie well beyond sword reach.
GONE_DIST = 600.0
GONE_FLOOR_DZ = 300.0
PRUNE_AFTER_NS = 2_000_000_000
CAM_WINDOW_NS = 500_000_000
HIT_CONFIRM_DELAY_NS = 20_000_000  # hold hits for instant hit+death merge
HIT_DEATH_MERGE_NS = 300_000_000  # upgrade a hit to death in place
CROSSHAIR_HALF_DEG = 12.0
PENDING_STALE_NS = 1_000_000_000
DETACHED_DIST = 110.0  # channel detached-camera threshold

_SLASH_TEST = b"input mm_player_inputs: canBigSlash.Test()"
_SLASH_ADD = b"input canBigSlash: canBigSlash.counter.Add(1)"
_SLASH_CASE_PREFIX = b"input canBigSlash.counter: canBigSlash.case.InValue("
_ARENA_CASE_RE = re.compile(
    rb"^input\s+[^:\r\n]*:\s+tuto_fight\.npc_guard\.DeadCounterBis\.Cases"
    rb"\.InValue\(([1-5])\)$")
_FIRSTBLOOD_RE = re.compile(
    rb"^input\s+[^:]*:\s+tuto_fight\.npc_guard_first_blood\.01\.IsDead"
    rb"\.SetValue\(1\)$")
_ON_DEATH_LINE = b"input tuto_kick_undead.npc_undead: canFinish.SetValueTest(1)"
_RELAY_B_LINE = b"input canFinish: tuto_GroundImpale.game_textb.relay.Trigger()"
_HIT_SLASH_TOKEN = b"playerHitWithSlash.Trigger()"
_HIT_BIGSLASH_TOKEN = b"playerHitWithBigSlash.Trigger()"

_INT32_MIN = -(1 << 31)
_INT32_MAX = (1 << 31) - 1
_UINT32_MASK = 0xFFFFFFFF


def _int32(value):
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value if _INT32_MIN <= value <= _INT32_MAX else None


def _num(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _vec3(value):
    try:
        items = list(value)
    except TypeError:
        return None
    if len(items) != 3:
        return None
    nums = [_num(v) for v in items]
    return nums if all(v is not None for v in nums) else None


def _wrap_degrees(value):
    return (value + 180.0) % 360.0 - 180.0


class CombatFeedback:
    """Latch manual-L00 hit/death feedback from console + recent samples."""

    def __init__(self) -> None:
        self.enemies = ENEMY_CLASSES
        self.reset()

    def reset(self) -> None:
        self._counter = 0
        self._kind = KIND_NONE
        self._victim = 0
        self._hit_xyz = [0.0, 0.0, 0.0]
        self._has_pos = False
        self._pending_hit_at = None
        self._last_hit_at = 0
        self._last_hit_victim = 0
        self._chest_open = False
        self._detached = False
        self._saw_test = False
        self._saw_add = False
        self._slash_expected = 1
        self._arena_expected = 1
        self._firstblood = False
        self._impale_latched = False
        self._seen = {}  # entity_id -> [x, y, z, seen_ns]
        self._sample_at = 0
        self._last_feet = None
        self._last_cam = None  # (x, y, z, yaw, seen_ns)

    # --- per-packet tracking ---

    def update(self, t_ns, objects, feet, getpos, chest_open) -> None:
        """Record enemy NPCs, feet, camera and chest state from a sample."""
        if not isinstance(t_ns, int) or t_ns <= 0:
            return
        self._chest_open = bool(chest_open)
        player = _vec3(feet)
        if player is not None:
            self._last_feet = player
        cam = None
        try:
            vals = [float(v) for v in getpos]
        except (TypeError, ValueError):
            vals = []
        if len(vals) == 6 and all(math.isfinite(v) for v in vals):
            cam = [vals[0], vals[1], vals[2], vals[4]]
        if cam is not None:
            self._last_cam = [cam[0], cam[1], cam[2], cam[3], t_ns]
        if player is not None and cam is not None:
            self._detached = math.dist(cam[:3], player) > DETACHED_DIST
        if not isinstance(objects, dict):
            return
        self._sample_at = t_ns
        for key in sorted(objects, key=repr):
            entity_id = _int32(key)
            if entity_id is None:
                continue
            try:
                raw = objects[key]
                if (not isinstance(raw, (tuple, list)) or len(raw) != 6
                        or raw[1] not in self.enemies):
                    continue
                pos = _vec3(raw[2])
            except (TypeError, IndexError):
                continue
            if pos is None:
                continue
            self._seen[entity_id] = [pos[0], pos[1], pos[2], t_ns]
        for entity_id in [k for k, v in self._seen.items()
                          if t_ns - v[3] > PRUNE_AFTER_NS]:
            del self._seen[entity_id]
        if (self._pending_hit_at is not None
                and t_ns >= self._pending_hit_at):
            stale = t_ns - self._pending_hit_at > PENDING_STALE_NS
            self._pending_hit_at = None
            if not stale:
                self._emit(KIND_HIT, t_ns)

    # --- console events (state always, emission only when live) ---

    def _attribute(self, now_ns):
        """(victim_id, hit_xyz) or None without a reliable NPC.

        Requires same monotonic clock (packet vs console time), a fresh
        camera, the same floor and the camera field of view.
        """
        if self._last_feet is None:
            return None
        if (self._last_cam is None
                or now_ns - self._last_cam[4] > CAM_WINDOW_NS):
            return None
        cam = self._last_cam
        best = None
        for entity_id, (x, y, z, seen_ns) in self._seen.items():
            if now_ns - seen_ns > SEEN_WINDOW_NS:
                continue
            if abs(z - self._last_feet[2]) > FLOOR_DZ:
                continue
            dist = math.hypot(x - self._last_feet[0], y - self._last_feet[1])
            if not math.isfinite(dist) or dist > NEAR_DIST:
                continue
            yaw_tgt = math.degrees(math.atan2(y - self._last_feet[1],
                                              x - self._last_feet[0]))
            if abs(_wrap_degrees(yaw_tgt - cam[3])) > FOV_HALF_DEG:
                continue
            if best is None or dist < best[0]:
                best = (dist, entity_id, x, y, z)
        if best is None:
            return None
        _, entity_id, x, y, z = best
        return (entity_id, [x, y, z + TORSO_DZ])

    def _attribute_gone(self, now_ns):
        """Death without a visible victim: the enemy that vanished last."""
        if self._last_feet is None:
            return None
        best = None
        for entity_id, (x, y, z, seen_ns) in self._seen.items():
            if (seen_ns >= self._sample_at or now_ns - seen_ns > PRUNE_AFTER_NS
                    or abs(z - self._last_feet[2]) > GONE_FLOOR_DZ
                    or math.hypot(x - self._last_feet[0],
                                  y - self._last_feet[1]) > GONE_DIST):
                continue
            if best is None or seen_ns > best[0]:
                best = (seen_ns, entity_id, x, y, z)
        if best is None:
            return None
        _, entity_id, x, y, z = best
        return (entity_id, [x, y, z + TORSO_DZ])

    def _latch(self, kind, attributed):
        self._kind = kind
        if attributed is None:
            self._victim = 0
            self._hit_xyz = [0.0, 0.0, 0.0]
            self._has_pos = False
        else:
            victim_id, hit_xyz = attributed
            self._victim = victim_id
            self._hit_xyz = hit_xyz
            self._has_pos = True

    def _emit(self, kind, now_ns):
        self._counter = (self._counter + 1) & _UINT32_MASK
        self._latch(kind, self._attribute(now_ns))
        if kind == KIND_HIT:
            self._last_hit_at = now_ns
            self._last_hit_victim = self._victim

    def _arm_hit(self, now_ns):
        self._pending_hit_at = now_ns + HIT_CONFIRM_DELAY_NS

    def _crosshair_enemy(self, now_ns):
        """True when an enemy is near the crosshair (upgrade fallback)."""
        if self._last_feet is None:
            return False
        if (self._last_cam is None
                or now_ns - self._last_cam[4] > CAM_WINDOW_NS):
            return False
        for (x, y, z, seen_ns) in self._seen.values():
            if now_ns - seen_ns > SEEN_WINDOW_NS:
                continue
            if abs(z - self._last_feet[2]) > FLOOR_DZ:
                continue
            dist = math.hypot(x - self._last_feet[0], y - self._last_feet[1])
            if not math.isfinite(dist) or dist > NEAR_DIST:
                continue
            yaw_tgt = math.degrees(math.atan2(y - self._last_feet[1],
                                              x - self._last_feet[0]))
            if abs(_wrap_degrees(yaw_tgt - self._last_cam[3])) <= CROSSHAIR_HALF_DEG:
                return True
        return False

    def _emit_death(self, now_ns):
        self._pending_hit_at = None  # a death subsumes its hit
        attributed = self._attribute(now_ns)
        death_victim = attributed[0] if attributed is not None else 0
        same = death_victim != 0 and death_victim == self._last_hit_victim
        uncertain = death_victim == 0 or self._last_hit_victim == 0
        if (self._kind == KIND_HIT and self._counter > 0
                and now_ns - self._last_hit_at < HIT_DEATH_MERGE_NS
                and (same or (uncertain
                              and self._crosshair_enemy(now_ns)))):
            # Same strike finished the victim: upgrade in place, no bump.
            self._kind = KIND_DEATH
            if attributed is not None:
                self._victim, self._hit_xyz = attributed
                self._has_pos = True
            return
        self._counter = (self._counter + 1) & _UINT32_MASK
        self._latch(KIND_DEATH, attributed or self._attribute_gone(now_ns))

    def console(self, raw, live) -> None:
        """Consume one console line; backlog lines only advance chain state."""
        if not isinstance(raw, (bytes, bytearray)):
            return
        line = bytes(raw).removesuffix(b"\n").removesuffix(b"\r").strip()
        now_ns = time.monotonic_ns()
        if line == _SLASH_TEST:
            self._saw_test = True
            return
        if line == _SLASH_ADD:
            if self._saw_test:
                self._saw_add = True
            return
        if line.startswith(_SLASH_CASE_PREFIX) and line.endswith(b")"):
            try:
                val = int(line[len(_SLASH_CASE_PREFIX):-1].strip())
            except ValueError:
                val = None
            if (self._saw_test and self._saw_add
                    and val is not None and val <= 4
                    and val == self._slash_expected):
                self._slash_expected += 1
                self._saw_test = False
                self._saw_add = False
                if live:
                    self._arm_hit(now_ns)  # scored strong slash: one hit
            else:
                self._saw_test = False
                self._saw_add = False
            return
        match = _ARENA_CASE_RE.fullmatch(line)
        if match:
            # A restored arena can start at any observed counter value.
            value = int(match.group(1))
            if value >= self._arena_expected:
                self._arena_expected = value + 1
                if value == 1 and self._firstblood:
                    return
                self._firstblood = True
                if live:
                    self._emit_death(now_ns)
            return
        if _FIRSTBLOOD_RE.fullmatch(line):
            if not self._firstblood:
                self._firstblood = True
                if live:
                    self._emit_death(now_ns)
            return
        if line == _ON_DEATH_LINE or line == _RELAY_B_LINE:
            if not self._impale_latched:
                self._impale_latched = True
                if live:
                    self._emit_death(now_ns)
            return
        if line.startswith(b"input ") and (
                _HIT_BIGSLASH_TOKEN in line or _HIT_SLASH_TOKEN in line):
            if live:
                self._arm_hit(now_ns)

    def detach(self) -> None:
        """The scripted camera of a scene can stand close to the player."""
        self._detached = True

    # --- FX01 output ---

    def suffix(self) -> bytes:
        """44-byte FX01: held counter/kind/victim/hit plus live feet."""
        flags = 0
        if self._chest_open:
            flags |= FLAG_CHEST_OPEN
        if self._detached:
            flags |= FLAG_DETACHED_CAM
        if self._has_pos:
            flags |= FLAG_HIT_POS
        feet = self._last_feet if self._last_feet is not None else [0.0] * 3
        return _PACK.pack(FX01_MAGIC, self._counter & _UINT32_MASK,
                          self._kind, self._victim, flags,
                          *self._hit_xyz, *feet)
