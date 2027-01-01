"""Stateful AR04 campaign packet encoder for the local live bridge.

Contract for record.py: call ``event(line, now_ns)`` for console lines, pass
the original magic (levels.py) to ``encode_live(t, q, ms, objects, magic,
getpos, getpos_ns)`` after decoding with rb_wire, and call
``action(event, now_ns)``. ``getpos`` is the latest six finite Source values
(position then angles), or None without a fresh camera line. Its monotonic
timestamp must be at or after the latest Spawn Server event. The return value
is a UDP packet or None while loading, awaiting a camera, or outside a map.
Only L00 may carry an optional ``<4sHH>`` GT01 suffix after the AR03 payload,
followed by optional ``<4sI6f>`` PL01, ``<4sI18f>`` TN01, ``<4sI12f>`` CH01,
``<4sI6f>`` CF01, ``<4sii4f>`` UN01, and ``<4sH>`` EX01 suffixes on L00.
In manual L00 (RB_MANUAL_L00=1 with controls, campaign and no verify),
the UN01 slot alternatively carries ``<4sii4fI>`` UN02 with the impale
target (id, serial, RAW xyz, yaw, phase 1..3); EX01 still follows it.
On manual new L00 (and F9 there), each generation holds its first
packets and the 'playing' status until the player stands in the start
corridor near TRUE_START/START with a fresh matching camera on two
consecutive samples; the UE curtain holds until the first packet.
Manual L00 also appends FX01 hit feedback after the optional EX01, and then
the EN01 state of the brush and prop entities (entities.py) and SM01.
Later maps carry FX01, EN01 and SM01 in the same order, then XP01 one-shot
effects (bursts.py); RB_LATER_FX=0 leaves them with EN01 only.
record.py ends manual packets with HP01, FG01 (``fog_suffix``, the current fog
of the game; RB_FOG_STATE=0 leaves it out) and LK01.
"""
from __future__ import annotations

import math
import os
import re
import struct
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from channel import Stream, select  # noqa: E402
from entrance import Entrance, ENTRANCE_MASK, FINAL_SELECT  # noqa: E402
from gate import encode_gate  # noqa: E402
from planks import Planks  # noqa: E402
from tunnel_props import TunnelProps  # noqa: E402
from chest import ChestProps  # noqa: E402
from coffin import Coffin  # noqa: E402
from undead import Undead  # noqa: E402
from arena_gate import identify_arena_gate  # noqa: E402
from exit_gate import encode_exit_gate  # noqa: E402
from combat_feedback import CombatFeedback, ENEMY_CLASSES, LATER_ENEMIES  # noqa: E402
from entities import Entities, manifest  # noqa: E402
from levels import LEVELS as LEVEL_TABLE  # noqa: E402
from bursts import Bursts, manifest as burst_manifest  # noqa: E402
import smoke_events  # noqa: E402
from smoke_events import SmokeEvents  # noqa: E402
import save_state

PREFIX = struct.Struct("<4sII")
# FG01 of the plugin (bridge.cpp): magic, map mark, sample, then 32 bytes of state.
FOG_SIZE = 44
# The host's maps start with height fog already on (h1 t2), so UE cannot tell
# these inputs from "not changed"; bit 7 of the height byte says "as sent".
FOG_HEIGHT_INPUT = re.compile(rb"input [^:]*: [^()]+\.TurnO(?:n|ff)Height\(")
# Maps that are not ready stay out: the campaign treats them as outside its range.
MAPS = {level.mark: index for index, level in enumerate(LEVEL_TABLE) if level.ready}
LEVELS = {level.name.lower().encode(): index for index, level in enumerate(LEVEL_TABLE) if level.ready}
LATER = {index: level for index, level in enumerate(LEVEL_TABLE) if index and level.ready}
SPAWN = re.compile(rb"^Spawn Server(?:\s+(\S*))?(?=\s|$)", re.IGNORECASE)
UINT32_MASK = 0xFFFFFFFF
UINT32_HALF = 0x80000000
GETPOS_MAX_AGE_NS = 180_000_000
FIRST_VIEW_RADIUS = 96.0  # Source units, allowing for eye height and sampling delay
# Manual new-L00 spawn gate (F7 #1): start corridor around TRUE_START
# (-2071, -4584, 192.3) and START (-1940, -4584, 192) from prologue_play.
MANUAL_SPAWN_BOX = ((-2120.0, -1850.0), (-4630.0, -4540.0), (140.0, 245.0))
MANUAL_SPAWN_CAM_DIST = 110.0  # channel detached-camera threshold
MANUAL_SPAWN_SAMPLES = 2


def spawn_level(line: bytes) -> bytes | None:
    """A landmark follows a trailing colon. Preserve all other name characters."""
    match = SPAWN.match(line.strip())
    if not match:
        return None
    return (match[1] or b"").removesuffix(b":").lower()


class Campaign:
    def __init__(self, new_save: bool = False, shelf_start: bool = False, undead_start: bool = False) -> None:
        if sum(bool(flag) for flag in (new_save, shelf_start, undead_start)) > 1:
            raise ValueError("Cannot combine new_save, shelf_start, and undead_start")
        # RB_SAVE=new starts L00 with weapon and objective state gated on
        # exact Source input confirmations for each map generation.
        self.new_save = bool(new_save)
        # This is enabled only by record.py for the explicitly verified
        # ashen_shelf / arch diagnostic runs. The saved physical props can lag
        # the logical objectives, so restore those objectives on each L00 spawn.
        self.shelf_start = bool(shelf_start)
        # Enabled only by record.py for the verified RB_TEST_FROM_UNDEAD
        # autosave probe: prior L00 objectives and sword pickup/equip already
        # happened before the save, while the chest sword entity can still
        # linger in RB01.
        self.undead_start = bool(undead_start)
        self.unarmed_start = False
        self.manual_spawn_released = False
        self._manual_spawn_count = 0
        # Set by record.py from scenes.py: Source looks through a scripted
        # camera, and that camera is confirmed for this map.
        self.scene_view = self.scene_start = False
        # ./ashen play-game: one recorder serves new games and loads, and a
        # restarted Source must continue above the generations UE already saw.
        self.launcher = os.getenv("RB_LAUNCHER") == "1"
        self.loading_save = False
        self.saved = None      # save_state.SaveState of the running generation
        self._new_campaign = self.new_save
        # Same gate as record.py manual telemetry: UN02 only in manual L00.
        self.manual_l00 = (os.getenv("RB_MANUAL_L00") == "1"
                           and os.getenv("RB_PLAY") == "1"
                           and os.getenv("RB_CAMPAIGN") == "1"
                           and os.getenv("RB_VERIFY") != "1")
        self.key_collected = False
        self.weapon_equipped = False
        self.chain_broken = False
        self.generation = int(os.getenv("RB_GENERATION_BASE") or 0)
        self.map_id: int | None = None
        self.ready = False
        self.last_q: int | None = None
        self.spawn_ns: int | None = None
        self.awaiting_chapter_view = False
        self.entrance = Entrance()
        self.planks = Planks()
        self.tunnel = TunnelProps()
        self.chest = ChestProps()
        self.coffin = Coffin()
        self.undead = Undead()
        self.stream = Stream()
        self.combat = CombatFeedback()
        self.log_live = True
        self.chest.manual = self.manual_l00
        self.entities = Entities() if self.manual_l00 else None
        # Every later map by its number; L00 keeps its own state above.
        self.entities_later = {index: Entities(manifest(level.name)) for index, level
                               in LATER.items()} if self.manual_l00 else {}
        self.smoke = SmokeEvents() if self.manual_l00 else None
        self.movers = os.getenv("RB_MOVERS") != "0"
        self.fog_on = self.manual_l00 and os.getenv("RB_FOG_STATE") != "0"
        self.fog_height_sent = False
        self._fog: tuple[int, int, bytes] | None = None
        self._fog_shown = False
        self.later_fx = self.manual_l00 and os.getenv("RB_LATER_FX") != "0"
        self.smoke_later = {index: SmokeEvents(smoke_events.manifest(level.name), later=True)
                            for index, level in LATER.items()} if self.later_fx else {}
        self.bursts_later = {index: Bursts(burst_manifest(level.name), self.entities_later[index])
                             for index, level in LATER.items()} if self.later_fx else {}

    def event(self, line: bytes | str, now_ns: int | None = None) -> None:
        """Consume explicit load/spawn console events; unrelated lines do nothing."""
        raw = line.encode() if isinstance(line, str) else line
        raw = raw.removesuffix(b"\n").removesuffix(b"\r")
        event_ns = time.monotonic_ns() if now_ns is None else now_ns
        if raw.startswith(b"Loading game from SAVE"):
            self.loading_save = True
            self.saved = save_state.loaded(raw) if self.manual_l00 else None
            self.ready = False
            self.map_id = None
            self.spawn_ns = None
            self.entrance.reset()
            self.planks.reset()
            self.tunnel.reset()
            self.chest.reset()
            self.coffin.reset()
            self.undead.reset()
            self.combat.reset()
            if self.entities:
                self.entities.reset()
                for later in (*self.entities_later.values(), *self.smoke_later.values(),
                              *self.bursts_later.values()):
                    later.reset()
                self.smoke.reset()
            self.stream = Stream()
            self.fog_reset()
            self.unarmed_start = False
            self.manual_spawn_released = False
            self._manual_spawn_count = 0
            self.key_collected = False
            self.weapon_equipped = False
            self.chain_broken = False
            return
        level = spawn_level(raw)
        if level is not None:
            self.generation += 1
            if self.launcher:
                # A loaded save is mid-level: no start-corridor hold, no hidden weapon.
                self.new_save = not self.loading_save
            if not self.loading_save or (self.saved and self.saved.level.encode() != level):
                self.saved = None
            if self.manual_l00 and not self.launcher:
                # ./ashen l00: Source's own load after death is not a new start.
                self.new_save = self._new_campaign and not self.saved
            self.loading_save = False
            self.map_id = LEVELS.get(level)
            # A new campaign's F9 reload is another unarmed L00 spawn.
            is_l00 = self.map_id == 0
            self.unarmed_start = is_l00 and (self.new_save or self.shelf_start)
            self.key_collected = is_l00 and (self.shelf_start or self.undead_start)
            self.weapon_equipped = is_l00 and self.undead_start
            self.chain_broken = is_l00 and (self.shelf_start or self.undead_start)
            self.awaiting_chapter_view = bool(self.map_id)
            self.ready = self.map_id is not None
            self.spawn_ns = event_ns
            self.entrance.reset()
            self.planks.reset()
            self.tunnel.reset()
            self.chest.reset()
            if is_l00 and self.undead_start:
                self.chest.sword_picked_up()
            self.coffin.reset()
            self.undead.reset()
            self.combat.reset()
            self.combat.enemies = ENEMY_CLASSES if is_l00 else LATER_ENEMIES
            if self.entities:
                self.entities.reset()
                for later in (*self.entities_later.values(), *self.smoke_later.values(),
                              *self.bursts_later.values()):
                    later.reset()
                self.smoke.reset()
            self.stream = Stream()
            self.fog_reset()
            self.manual_spawn_released = False
            self._manual_spawn_count = 0
            if self.saved:
                self.saved.apply(self)

    def fog_reset(self) -> None:
        self.fog_height_sent = False
        self._fog = None
        self._fog_shown = False

    def fog_sample(self, data: bytes) -> None:
        """Keep the FG01 datagram which the plugin sends just before its sample."""
        if self.fog_on and len(data) == FOG_SIZE and data[4:8] in MAPS:
            self._fog = (MAPS[data[4:8]], struct.unpack_from("<I", data, 8)[0], data[12:])

    def fog_suffix(self, q: int) -> bytes:
        """FG01 for UE, straight before LK01; empty without a state of this sample."""
        if not self.fog_on or not self._fog or self._fog[:2] != (self.map_id, q):
            return b""
        state = bytearray(self._fog[2])
        if not self._fog_shown:
            on, blend, kind, height, start, end, top, bottom = struct.unpack_from("<4B4f", state)
            print(f"FOG map={LEVEL_TABLE[self.map_id].name} on={on} blend={blend} start={start:g} end={end:g} "
                  f"color={tuple(state[20:23])} type={kind} height={height} top={top:g} bottom={bottom:g}", flush=True)
            self._fog_shown = True
        if self.fog_height_sent:
            state[3] |= 128
        return b"FG01" + bytes(state)

    def manual_hold_active(self) -> bool:
        """True while manual new-L00 start packets/status stay held."""
        return bool(self.manual_l00 and self.new_save and self.ready
                    and self.map_id == 0 and not self.manual_spawn_released)

    def _manual_spawn_pass(self, objects, getpos) -> bool:
        # Release once the feet stand in the start corridor box with a
        # fresh attached camera on two consecutive samples. Fail closed.
        if self.manual_spawn_released:
            return True
        if self.scene_start:  # the opening scene plays before the corridor
            self.manual_spawn_released = True
            return True
        try:
            feet = objects[1][2]
            ok = (len(feet) == 3 and len(getpos) == 6
                  and all(math.isfinite(float(v)) for v in (*feet, *getpos))
                  and all(lo <= v <= hi for v, (lo, hi)
                          in zip(feet, MANUAL_SPAWN_BOX))
                  and math.dist(getpos[:3], feet) <= MANUAL_SPAWN_CAM_DIST)
        except (TypeError, ValueError, KeyError, IndexError):
            ok = False
        self._manual_spawn_count = self._manual_spawn_count + 1 if ok else 0
        if self._manual_spawn_count >= MANUAL_SPAWN_SAMPLES:
            self.manual_spawn_released = True
        return self.manual_spawn_released

    def console_input(self, line: bytes | str) -> str | None:
        """Apply exact new-campaign L00 input confirmations once."""
        raw = line.encode() if isinstance(line, str) else line
        raw = raw.removesuffix(b"\n").removesuffix(b"\r")
        if self.fog_on and self.ready and FOG_HEIGHT_INPUT.match(raw):
            self.fog_height_sent = True
        if self.ready and self.map_id in self.entities_later:
            self.entities_later[self.map_id].console(raw)
            if self.later_fx:
                self.combat.console(raw, self.log_live)
                self.smoke_later[self.map_id].console(raw)
                self.bursts_later[self.map_id].console(raw, self.log_live)
        if self.ready and self.map_id == 0:
            self.undead.impale_event(raw)
            self.combat.console(raw, self.log_live)
            if raw == b"input socle_start.combine.relay: Key_start.Enable()":
                self.entrance.inserted = False
            elif raw == b"input socle_end.combine.relay: Key_end.template.ForceSpawn()":
                self.entrance.inserted = True
            elif raw in (b"input socle_start.combine: Key_start.Kill()", b"input socle_end.combine: Key_end.Kill()"):
                self.entrance.inserted = None
            if self.entities:
                self.entities.console(raw)
                self.smoke.console(raw)
            self.chest.event(raw)
            # The one unambiguous break signal for the four boards (not
            # the beam): an exact clip.Kill on the tuto_physics group.
            if raw == b"input : tuto_physics.break.clip.Kill()" and self.planks.break_boards():
                return "planks-broken"
        if self.ready and self.map_id == 0 and raw.startswith(b"input ") and b"tuto_inventory.game_text2b.relay.Trigger()" in raw:
            if not self.chest.sword_enabled:
                return None
            self.chest.sword_picked_up()
            return "chest-sword-picked-up"
        if self.ready and self.map_id == 0 and self.coffin.event(raw):
            return "coffin-rope-cut"
        if not (self.new_save or self.shelf_start or self.undead_start or self.saved) or not self.ready or self.map_id != 0:
            return None
        if raw == b"input : mm_player_inputs.ObjectiveDone(l00_obj_orb)":
            if self.key_collected:
                return None
            self.key_collected = True
            return "key-collected"
        if raw == b"input mm_player_inputs: SwordEquiped.SetValue(1)":
            if self.weapon_equipped:
                return None
            self.weapon_equipped = True
            return "weapon-equipped"
        if raw == b"input mm_player_inputs: SwordEquiped.SetValue(0)":
            if not self.weapon_equipped:
                return None
            self.weapon_equipped = False
            return "weapon-sheathed"
        if raw == b"input : r3.ropeA.2.Break()":
            if self.chain_broken:
                return None
            self.chain_broken = True
            return "chain-broken"
        return None

    def action(self, event: bytes | str, now_ns: int) -> None:
        value = event.encode() if isinstance(event, str) else event
        if self.ready and self.map_id == 0:
            self.stream.action(value, now_ns)

    def encode_live(
        self,
        t: int,
        q: int,
        ms: int,
        objects: dict,
        raw_magic: bytes,
        getpos: tuple | list | None,
        getpos_ns: int | None,
        now_ns: int | None = None,
    ) -> bytes | None:
        """Wrap an AR03 sample in AR04 after map, generation and camera checks."""
        sample_map = MAPS.get(raw_magic)
        if not self.ready:
            return None
        if sample_map is None or sample_map != self.map_id:
            return None
        if not isinstance(q, int) or not 0 <= q <= UINT32_MASK:
            return None
        if self.last_q is not None:
            delta = (q - self.last_q) & UINT32_MASK
            if delta == 0 or delta >= UINT32_HALF:
                return None
        if getpos is None or len(getpos) != 6 or not all(math.isfinite(float(x)) for x in getpos):
            return None
        if self.spawn_ns is None or getpos_ns is None or getpos_ns < self.spawn_ns:
            return None
        current_ns = time.monotonic_ns() if now_ns is None else now_ns
        age_ns = current_ns - getpos_ns
        if age_ns < 0 or age_ns > GETPOS_MAX_AGE_NS:
            return None
        if 1 not in objects or objects[1][1] != "player":
            return None
        if self.manual_l00 and (self.map_id == 0 or self.later_fx):
            self.combat.update(t, objects, objects[1][2], getpos,
                               self.chest.opened)
            if self.scene_view:
                self.combat.detach()
        # A fresh console timestamp can still refer to L00 for several seconds.
        # Once the first view of a later map is established, allow detached cinematics.
        if self.awaiting_chapter_view:
            distance = math.dist(getpos[:3], objects[1][2])
            if not math.isfinite(distance) or distance > FIRST_VIEW_RADIUS:
                return None
        if self.manual_l00 and self.new_save and self.map_id == 0:
            if not self._manual_spawn_pass(objects, getpos):
                return None

        state_objects = dict(objects)
        position, angles = list(getpos[:3]), list(getpos[3:])
        state_objects[0] = (0, "camera", position, angles, [0.0] * 3, [0.0] * 3)
        if self.map_id != 0:
            # chapter_scene.py keeps chapter output free of L00 props, weapons,
            # and necro-guard substitutions. The common encoder supplies AR03.
            state_objects = {
                entity_id: entity for entity_id, entity in state_objects.items()
                if entity_id in (0, 1) or entity[1] not in {"npc_necro_guard", "npc_necro_guard_bow"}
            }
        payload = self.stream.encode_live(t, (q, ms, state_objects))
        if payload is None:
            return None
        if self.map_id == 0:
            # AR03 offset 60: keep the channel's lower 16 bits and add the
            # entrance key/door flags in bits 16..30. Bit 31 remains zero.
            high = self.entrance.encode(state_objects)
            # Bit 6 selects door04/socle_end for the shared entrance bits
            # 17..30; it is set only by an observed final-pair sample.
            final_select = FINAL_SELECT if self.entrance.final else 0
            tracked_progress = self.new_save or self.shelf_start or self.undead_start or bool(self.saved)
            if tracked_progress and self.key_collected:
                # The physical Key prop can remain in RB01 after objective completion.
                high &= ~(1 << 16)
            flags = struct.unpack_from("<I", payload, 60)[0]
            packed = ((flags & 0xFFFF) & ~FINAL_SELECT) | (high & ENTRANCE_MASK) | final_select
            # AR04 bit 7: confirmed inserted key, including both stationary endpoints.
            if self.entrance.inserted is self.entrance.final and self.movers:
                packed |= 128
            if tracked_progress and not self.weapon_equipped:
                # Keep the new-campaign weapon hidden until Source confirms draw.
                # The independent detached-camera hide bit remains in ``flags``.
                packed |= 1 << 1
            if tracked_progress and self.chain_broken:
                packed |= 1 << 5
            if packed != flags:
                payload = bytearray(payload)
                struct.pack_into("<I", payload, 60, packed)
                payload = bytes(payload)
            gate = identify_arena_gate(state_objects, map_name="L00")
            flags = struct.unpack_from("<I", payload, 60)[0]
            packed = flags & ~((1 << 4) | 0xFF00)
            if gate.visible:
                packed |= (1 << 4) | (int(round(gate.displacement_z)) << 8)
            if packed != flags:
                payload = bytearray(payload)
                struct.pack_into("<I", payload, 60, packed)
                payload = bytes(payload)
        else:
            # Later maps have no confirmed first-person weapon or arena state.
            payload = bytearray(payload)
            struct.pack_into("<i", payload, 52, select("Idle", 0))
            struct.pack_into("<i", payload, 60, 2)
            payload = bytes(payload)
        if self.scene_view:  # hands stay hidden however close the camera is
            payload = bytearray(payload)
            payload[60] |= 2
            payload = bytes(payload)
        self.awaiting_chapter_view = False
        self.last_q = q
        if self.map_id == 0:
            payload += encode_gate(state_objects)
            payload += self.planks.encode(state_objects)
            payload += self.tunnel.encode(state_objects)
            payload += self.chest.encode(state_objects)
            payload += self.coffin.suffix(state_objects)
            un = self.undead.suffix_un02(state_objects) if self.manual_l00 else b""
            if un:
                payload += un
            elif not (self.manual_l00 and self.undead.impale_active):
                payload += self.undead.suffix(state_objects)
            # Else: engaged impale window without a confirmed position:
            # emit neither UN02 nor UN01 for the same character.
            payload += encode_exit_gate(state_objects)
            if self.manual_l00:
                payload += self.combat.suffix()
                payload += self.entities.suffix(state_objects, self.entrance)
                payload += self.smoke.suffix()
        elif self.manual_l00:
            if self.later_fx:
                payload += self.combat.suffix()
            payload += self.entities_later[self.map_id].suffix(state_objects)
            if self.later_fx:
                payload += self.smoke_later[self.map_id].suffix()
                payload += self.bursts_later[self.map_id].suffix()
        return PREFIX.pack(b"AR04", self.map_id, self.generation) + payload
