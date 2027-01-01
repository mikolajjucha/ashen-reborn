"""EN01: state of the L00 and later maps' brush and prop entities drawn generically.

Pure Python. The manifest comes from Tools/entities_export.py (L00) or
Tools/l01_entities.py (later maps). Each slot is
one BSP entity; slots without a mesh belong to other UE modules (or are
invisible) and only take part in matching, so their Source objects cannot be
mistaken for a drawn one. Objects are ``objects[id]=(serial, classname, pos,
angles, mins, maxs)``.

The plugin reports non-NPC entities only within 950 units of the player and
skips removed ones. A slot missing while its last position is within 850 units
is therefore hidden or destroyed; farther away its last state is kept.

Suffix: ``<4sHH>`` 'EN01', count, 0, then ``<HH6f>`` per drawn slot: manifest
slot index, state (bit 0 visible, bit 1 probable break), Source position
and angles. With at most FULL_MAX drawn slots (L00) the full state is sent
every sample. Larger maps (L01_A) send at most PARTIAL_CAP records: slots that
changed lately, repeated for REPEAT samples, then a rotating refresh of the
rest, so a lost packet only delays a slot. UE keeps the slots it is not told
about; the datagram stays under its 8192-byte receive buffer.

A manifest with "toggles" (L01_A) also follows Enable/Disable console inputs:
Source hides such objects but keeps reporting them.

Later maps add three kinds of slots (Tools/l01_items.py, l01_decals.py):
"far" figures are seen from beyond the plugin's range, so there the console
alone decides; a shot in the 3D skybox ("path") is flown here from its start
input; an "infodecal" shows for good after Activate.
"""
from __future__ import annotations

import json
import math
import os
import re
import struct
import time
from pathlib import Path

from levels import tag

DEFAULT_MANIFEST = Path(__file__).resolve().parents[1] / "Private/L00Entities/entities.json"
_HEADER = struct.Struct("<4sHH")
_RECORD = struct.Struct("<HH6f")
VISIBLE, GONE = 1, 2
MAX_SLOTS = 1024       # FEntities::MaxSlots
FULL_MAX = 192         # most records the UE decoder accepts in one packet
PARTIAL_CAP = 96
PARTIAL_FRESH = 64     # leaves at least 32 records per sample for the refresh
REPEAT = 20            # about a third of a second
NEAR = 850.0          # inside the plugin's 950 with a margin for one sample
MISSING_SAMPLES = 6  # about a tenth of a second of RB01
BOUNDS_TOL = 4.0      # brush collision bounds are 1 unit larger than the BSP's
EXACT_DIST = 6.0      # start-position match when the bounds disagree
LOOSE_DIST = 64.0     # similar size only, e.g. a world-aligned collision box


def manifest(name):
    """Manifest of a map from levels.py."""
    return DEFAULT_MANIFEST.parents[1] / (tag(name) + "Entities/entities.json")


def _vec(value):
    try:
        if len(value) != 3:
            return None
        result = tuple(float(v) for v in value)
    except (TypeError, ValueError):
        return None
    return result if all(math.isfinite(v) for v in result) else None


def _entry(entity):
    """(serial, classname, pos, angles, mins, maxs) or None."""
    try:
        serial, kind = entity[0], entity[1]
        pos, angles, mins, maxs = (_vec(entity[i]) for i in (2, 3, 4, 5))
    except (TypeError, ValueError, IndexError, KeyError):
        return None
    if not isinstance(kind, str) or None in (pos, angles, mins, maxs):
        return None
    return serial, kind, pos, angles, mins, maxs


def _items(private):
    """Crates and their contents (Tools/l00_items.py) follow the L00 slots."""
    path = Path(private) / "L00Items/items.json"
    if os.environ.get("RB_ITEMS") == "0" or not path.with_name("ready.json").is_file():
        return []
    return json.loads(path.read_text(encoding="utf-8"))["slots"]


def _later(rows, folder):
    """Items, far figures and late decals of a map after L00. The same order
    and conditions as in FEntities::LoadMap."""
    path = folder.with_name(folder.name.replace("Entities", "Items")) / "items.json"
    if os.environ.get("RB_ITEMS") != "0" and path.with_name("ready.json").is_file():
        extra = json.loads(path.read_text(encoding="utf-8"))
        fill = {row["entity"]: row for row in extra["fill"]}
        rows = [{**row, **fill.get(row["entity"], {})} for row in rows] + extra["slots"]
    path = folder.with_name(folder.name.replace("Entities", "Decals")) / "decals.json"
    if os.environ.get("RB_L01_DECALS") != "0" and path.with_name("ready.json").is_file():
        rows = rows + json.loads(path.read_text(encoding="utf-8")).get("slots", [])
    return rows


def _campaign_breaks(folder):
    """Entity numbers known to break in the shared model catalog."""
    if any(os.getenv(flag) == "0" for flag in ("RB_CAMPAIGN_GIBS", "RB_BREAK", "RB_SHARDS")):
        return {}
    path = folder.parent / "CampaignGibs/catalog.json"
    try:
        table = json.loads(path.read_text(encoding="utf-8"))
        if table.get("version") == 1:
            return table.get("maps", {}).get(folder.name.removesuffix("Entities"), {})
    except (OSError, ValueError):
        pass
    return {}


class _Slot:
    def __init__(self, index, row):
        self.index = index
        self.name = row.get("name", "")
        self.breakable = bool(row.get("splinter"))
        self.kind = str(row["cls"])
        self.start = _vec(row["pos"])
        self.angles = _vec(row["angles"])
        self.mins = _vec(row["mins"])
        self.maxs = _vec(row["maxs"])
        self.drawn = bool(row.get("mesh"))
        self.start_hidden = bool(row.get("hidden"))
        self.start_off = bool(row.get("toggle"))  # StartDisabled in the BSP
        self.decal = self.kind == "infodecal"
        self.on = row.get("on")  # entity of the brush a decal lies on, then its slot
        self.far = bool(row.get("far"))
        self.train = row.get("train")
        self.path = [_vec(end) for end in row.get("path", ())]
        self.flight = math.dist(*self.path) / float(row["speed"]) if self.path else 0.0
        if None in (self.start, self.angles, self.mins, self.maxs, *self.path):
            raise ValueError("malformed entity slot %d" % index)
        self.size = sorted(b - a for a, b in zip(self.mins, self.maxs))
        self.reset()

    def reset(self):
        self.identity = None
        self.in_range = False
        self.confirm = 0
        self.carried = False
        self.relative = None
        self.pos = self.start
        self.rot = self.angles
        self.visible = not self.start_hidden
        self.off = self.start_off
        self.gone = False
        self.missing = 0
        self.flown = None     # seconds since the start of the path

    def fly(self, seconds):
        """A shot in the sky. Source removes it at the end of its path."""
        if self.flown is not None:
            self.flown += seconds
        self.visible = not self.off and self.flown is not None and self.flown < self.flight
        if self.visible:
            part = self.flown / self.flight
            self.pos = tuple(a + (b - a) * part for a, b in zip(*self.path))

    def cost(self, entry):
        """Matching cost (lower is better) or None if it cannot be this slot."""
        _, kind, pos, _, mins, maxs = entry
        if kind != self.kind:
            return None
        distance = math.dist(pos, self.start)
        # Beyond the loose radius only a bounds match can win. Reject on
        # the first mismatch, but keep the full error for ordering matches.
        error = 0.0
        for a, b in zip((*mins, *maxs), (*self.mins, *self.maxs)):
            delta = abs(a - b)
            if delta > BOUNDS_TOL and distance > LOOSE_DIST:
                return None
            if delta > error:
                error = delta
        if error <= BOUNDS_TOL:
            return (0, distance, error)
        if distance <= EXACT_DIST:
            return (1, distance, error)
        size = sorted(b - a for a, b in zip(mins, maxs))
        if all(abs(a - b) <= 4.0 + .2 * b for a, b in zip(size, self.size)):
            return (2, distance, error)
        return None


class Entities:
    def __init__(self, manifest=DEFAULT_MANIFEST):
        self.slots = []
        self.toggles = False
        self._drawn, self._entrance = [], {}
        self.reset()  # also for a map without its data
        try:
            path = Path(manifest)
            # Without the UE import the meshes do not exist: stay silent.
            if not (path.parent / "ready.json").is_file():
                return
            document = json.loads(path.read_text(encoding="utf-8"))
            rows = (document["slots"] + _items(path.parent.parent) if path.parent.name == "L00Entities"
                    else _later(document["slots"], path.parent))
            breaks = _campaign_breaks(path.parent)
            for row in rows:
                key = breaks.get(str(row.get("entity")))
                if not key:
                    continue
                model = re.sub(r"/+", "/", (row.get("model") or "").replace("\\", "/").lower())
                model = model.removeprefix("./").strip("/")
                if model and (model == key or key.endswith("/" + model)):
                    row["splinter"] = True
            self.toggles = bool(document.get("toggles"))
            if len(rows) > MAX_SLOTS:
                raise ValueError("too many entity slots")
            self.slots = [_Slot(index, row) for index, row in enumerate(rows)]
            place = {row["entity"]: slot for slot, row in zip(self.slots, rows)}
            for slot in self.slots:
                slot.on = place.get(slot.on) if slot.on is not None else None
        except (OSError, ValueError, KeyError, TypeError) as error:
            self.slots = []
            print("ENTITIES disabled:", type(error).__name__, flush=True)
        # Forward precise entrance transforms through their existing manifest slots.
        self._f7 = os.getenv("RB_UE_PROPS") == "1"
        self._drawn = [slot for slot in self.slots if slot.drawn]
        self._entrance = {slot.name: slot.index for slot in self.slots if not slot.drawn
                          and slot.name in ("Key", "door01.door", "door04.door",
                                            "socle_start.combine", "socle_end.combine")
                          and os.getenv("RB_MOVERS") != "0"}
        self.reset()

    def reset(self):
        for slot in self.slots:
            slot.reset()
        # Objects that fit no slot; only new or changed ones are tried again.
        self._rejected = {}
        drawn = len(self._drawn)
        self._sent = [None] * drawn
        self._repeat = [0] * drawn
        self._cursor = 0
        self._clock = None

    def _bind(self, objects):
        """Give unbound slots their objects, cheapest pairs first."""
        claimed = set()
        unbound = {}
        for slot in self.slots:
            if slot.identity is not None:
                claimed.add(slot.identity)
            else:
                unbound.setdefault(slot.kind, []).append(slot)
        if not unbound:
            return
        rejected = self._rejected
        pairs = []
        for key, entity in objects.items():
            # Cheap rejects first: this runs for every object at 60 Hz.
            try:
                serial, kind = entity[0], entity[1]
                if kind not in unbound or (key, serial) in claimed:
                    continue
                prev = rejected.get(key)
                if prev is not None and prev[0] == serial and prev[1] == kind:
                    pos, mins, maxs = entity[2], entity[4], entity[5]
                    if (prev[2][0] == pos[0] and prev[2][1] == pos[1] and prev[2][2] == pos[2]
                            and prev[3][0] == mins[0] and prev[3][1] == mins[1] and prev[3][2] == mins[2]
                            and prev[4][0] == maxs[0] and prev[4][1] == maxs[1] and prev[4][2] == maxs[2]):
                        continue
            except (TypeError, IndexError, KeyError):
                continue
            entry = _entry(entity)
            if entry is None:
                continue
            seen = (entry[0], entry[1], entry[2], entry[4], entry[5])
            if rejected.get(key) == seen:
                continue
            fits = False
            for slot in unbound[entry[1]]:
                cost = slot.cost(entry)
                if cost is not None:
                    pairs.append((cost, slot.index, key, entry[0]))
                    fits = True
            if not fits:
                rejected[key] = seen
        used = set()
        for _, index, key, serial in sorted(pairs):
            slot = self.slots[index]
            if slot.identity is None and key not in used:
                slot.identity = (key, serial)
                slot.gone = False
                used.add(key)

    def console(self, raw):
        """Short-lived hints only. Target names may be shared by several slots."""
        if self.toggles:
            shown = re.fullmatch(rb"input [^:]*: ([^()]+)\.(Activate|StartForward)\(\)", raw.rstrip())
            if shown:
                name = shown[1].decode("latin1")
                for slot in self.slots:
                    if shown[2] == b"Activate":
                        if slot.decal and slot.name == name:
                            slot.off = False
                    elif slot.train == name:
                        slot.flown = 0.0
                return
            toggle = re.fullmatch(
                rb"input [^:]*: ([^()]+)\.(Enable|Disable|TurnOn|TurnOff|Toggle)\(\)", raw.rstrip())
            if toggle:
                name = toggle[1].decode("latin1")
                for slot in self.slots:
                    if slot.name == name:
                        slot.off = (not slot.off if toggle[2] == b"Toggle"
                                    else toggle[2] in (b"Disable", b"TurnOff"))
                return
        match = re.fullmatch(rb"input [^:]*: ([^()]+)\.(Break|Kill)\(\)", raw.rstrip())
        if match:
            name = match[1].decode("latin1")
            for slot in self.slots:
                if slot.name == name and slot.far:
                    slot.off = True
                if slot.name == name and slot.identity is not None:
                    slot.confirm = 45 if match[2] == b"Break" else -45

    def update(self, objects):
        if not self.slots or not isinstance(objects, dict):
            return
        player = _entry(objects.get(1))
        if player is None or player[1] != "player":
            return
        feet = player[2]
        self._bind(objects)
        now = time.monotonic()
        step = min(now - self._clock, .25) if self._clock is not None else 0.0
        self._clock = now
        for slot in self.slots:
            if slot.decal:
                slot.visible = not slot.off and (slot.on is None or (
                    slot.on.visible and not slot.on.off and math.dist(slot.on.pos, slot.on.start) < 1))
                continue
            if slot.path:
                slot.fly(step)
                continue
            slot.confirm -= (slot.confirm > 0) - (slot.confirm < 0)
            entry = None
            if slot.identity is not None:
                key, serial = slot.identity
                found = objects.get(key)
                if found is not None and found[0] == serial and found[1] == slot.kind:
                    pos, angles = _vec(found[2]), _vec(found[3])
                    if pos is not None and angles is not None:
                        entry = pos, angles
            if entry is not None:
                pos, angles = entry
                # A non-solid or world-aligned collideable reports no angles.
                if any(angles) or not any(slot.angles):
                    slot.rot = angles
                slot.in_range = math.dist(pos, feet) < NEAR
                # A prop travelling with the player at hand height can be held.
                rel = tuple(x-y for x, y in zip(pos, feet))
                if slot.kind == "prop_physics":
                    if not (30 < rel[2] < 95 and math.hypot(*rel[:2]) < 95):
                        slot.carried = False
                    elif slot.relative and math.dist(rel, slot.relative) < 1 and math.dist(slot.pos, pos) > 1:
                        slot.carried = True
                slot.relative = rel
                slot.pos = pos
                slot.visible, slot.gone, slot.missing = not slot.off, False, 0
            elif math.dist(slot.pos, feet) < NEAR:
                slot.missing += 1
                if slot.missing >= MISSING_SAMPLES and slot.visible:
                    slot.visible = False
                    slot.gone = (slot.breakable and slot.in_range and slot.identity is not None
                                 and (slot.confirm > 0 or (not slot.carried and slot.confirm == 0)))
            else:
                slot.in_range = False  # returning to a culled slot is not a break
                slot.missing = 0
                if slot.far:
                    slot.visible = not slot.off

    def suffix(self, objects, entrance=None) -> bytes:
        self.update(objects)
        drawn = self._drawn
        if not drawn:
            return b""
        records = [
            _RECORD.pack(slot.index, (VISIBLE if slot.visible else 0) | (GONE if slot.gone else 0)
                         # F7 visual binding only. Writes still require both full serials on RPC2.
                         | (((slot.identity[0] & 2047) << 2) | ((slot.identity[1] & 7) << 13)
                            if self._f7 and slot.identity and slot.kind in
                            ("prop_physics", "prop_physics_override", "physics_prop") else 0),
                         *slot.pos, *slot.rot)
            for slot in drawn]
        if len(records) > FULL_MAX:
            records = self._select(records)
        if entrance and len(records) + 3 <= FULL_MAX:
            bindings = (("Key", entrance.key),
                        ("door04.door", entrance.final_door) if entrance.final else ("door01.door", entrance.door),
                        ("socle_end.combine", entrance.final_lock) if entrance.final else ("socle_start.combine", entrance.lock))
            for name, binding in bindings:
                if not binding or name not in self._entrance:
                    continue
                entry = _entry(objects.get(binding[0]))
                if entry and entry[0] == binding[1]:
                    records.append(_RECORD.pack(self._entrance[name], VISIBLE, *entry[2], *entry[3]))
        return _HEADER.pack(b"EN01", len(records), 0) + b"".join(records)

    def _select(self, records):
        """Changed slots first, then the next ones of the rotating refresh."""
        for i, record in enumerate(records):
            if record != self._sent[i]:
                if self._sent[i] is not None:
                    self._repeat[i] = REPEAT
                self._sent[i] = record
        changed = [i for i, left in enumerate(self._repeat) if left]
        changed.sort(key=lambda i: -self._repeat[i])
        chosen = dict.fromkeys(changed[:PARTIAL_FRESH])
        for i in chosen:
            self._repeat[i] -= 1
        for _ in records:
            if len(chosen) >= PARTIAL_CAP:
                break
            chosen.setdefault(self._cursor)
            self._cursor = (self._cursor + 1) % len(records)
        return [records[i] for i in chosen]
