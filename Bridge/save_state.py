"""Progress stored in a Source save, for the scene shown right after a load.

Source prints no input events for things that happened before the save, so the
bridge reads them from the .sav it has just been told about. Read only; any
surprise in the file gives None and the caller keeps its old behaviour.
RB_SAVE_STATE=0 switches this off.

Format: JSAV v115 = 20-byte header, tokens, header block, then files as
<260s name><i size><data>. "<map>.hl1" is VALV v115: symbols, headers (entity
table right after the block directory) and entity data. A field is <hH> size and symbol, then the data;
fields equal to zero are not written at all.
"""
from __future__ import annotations

import math
import os
import re
import struct
from pathlib import Path

LINE = re.compile(rb"^Loading game from SAVE[\\/]([A-Za-z0-9_]{1,63})\.sav")
ENTITY_TABLES = range(432, 464, 4)
NODRAW = 0x20


def _block(data, at, symbols):
    size = struct.unpack_from("<h", data, at)[0]
    count = struct.unpack_from("<i", data, at + 4)[0]
    if size != 4 or not 0 <= count < 4096:
        raise ValueError("block header")
    at += 8
    fields = {}
    for _ in range(count):
        size, symbol = struct.unpack_from("<HH", data, at)
        at += 4
        if at + size > len(data):
            raise ValueError("field size")
        fields[symbols[symbol]] = data[at:at + size]
        at += size
    return fields, at


def _int(fields, name):
    raw = fields.get(name, b"")
    return int.from_bytes(raw[:4], "little") if raw else 0


def _text(fields, name):
    return fields.get(name, b"").partition(b"\0")[0].decode("latin1")


def _entities(path):
    raw = Path(path).read_bytes()
    magic, version, length, _, tokens = struct.unpack_from("<4s4I", raw)
    if magic != b"JSAV" or version != 115:
        raise ValueError("save version")
    at = 20 + tokens
    level = raw[at + 20:at + 52].partition(b"\0")[0].decode("ascii").lower()
    at += length
    hl1 = None
    while at + 264 <= len(raw):
        name = raw[at:at + 260].partition(b"\0")[0].decode("latin1").lower()
        size = struct.unpack_from("<i", raw, at + 260)[0]
        if not name or size < 0:
            break
        if name == level + ".hl1":
            hl1 = raw[at + 264:at + 264 + size]
            break
        at += 264 + size
    if hl1 is None:
        raise ValueError("no map state")
    magic, version, symbol_bytes, _, header_bytes, data_bytes = struct.unpack_from("<4s5i", hl1)
    if magic != b"VALV" or version != 115:
        raise ValueError("map state version")
    symbols = [s.decode("latin1") for s in hl1[24:24 + symbol_bytes].split(b"\0")]
    at = 24 + symbol_bytes
    headers, data = hl1[at:at + header_bytes], hl1[at + header_bytes:at + header_bytes + data_bytes]
    for at in ENTITY_TABLES:
        count, size, symbol = struct.unpack_from("<ihH", headers, at)
        if 0 < count < 9000 and size == 4 and symbols[symbol:symbol + 1] == ["ETABLE"]:
            break
    else:
        raise ValueError("entity table")
    at, found = at + 4, []
    for _ in range(count):
        row, at = _block(headers, at, symbols)
        start, size = _int(row, "location"), _int(row, "size")
        if not size:
            continue
        fields = {}
        try:
            end = start + size
            while start < end:
                part, start = _block(data, start, symbols)
                fields.update(part)
        except (ValueError, IndexError, struct.error):
            pass  # a few entities carry raw blocks after the named fields
        found.append((_text(row, "classname"), _text(fields, "m_iName"), fields))
    return level, found


class SaveState:
    """What campaign.py needs to know about one loaded save."""

    def __init__(self, path):
        self.level, rows = _entities(path)
        self.key = self.weapon = self.chain = self.chest = self.sword = self.rope = self.coffin = False
        self.smoke = {}   # targetname -> emitting
        self.off = {}     # (class, targetname) -> hidden by Source
        self.decals = set()  # infodecal still waiting for its Activate; it removes itself then
        self.items = []   # (class, position) of what still lies on a later map
        by_name = {}
        for kind, name, fields in rows:
            by_name.setdefault(name, []).append((kind, fields))
            if kind == "env_smokestack":
                self.smoke[name.lower()] = bool(_int(fields, "m_bEmit"))
            elif kind == "infodecal":
                self.decals.add(name)
            elif kind.startswith("item_"):
                raw = fields.get("m_vecAbsOrigin", b"")
                self.items.append((kind, struct.unpack("<3f", raw) if len(raw) == 12 else None))
            elif name and kind in ("func_brush", "prop_dynamic"):
                hidden = bool(_int(fields, "m_iDisabled") if kind == "func_brush"
                              else _int(fields, "m_fEffects") & NODRAW)
                key = (kind, name)
                # Entities that share a name but not a state are left alone.
                self.off[key] = hidden if self.off.get(key, hidden) == hidden else None
        if self.level != "l00":
            return
        first = lambda name: by_name[name][0][1]  # noqa: E731  KeyError: not our L00
        self.weapon = bool(_int(first("SwordEquiped"), "m_bInValue"))
        self.key = bool(_int(first("Key"), "m_fEffects") & NODRAW)
        self.chain = not _int(first("r3.ropeA.1"), "m_fLockedPoints") & 2
        self.rope = _int(first("tuto_cut_rope.ropeC1"), "m_fLockedPoints") != 3
        self.coffin = "tuto_cut_rope.func_breakable" not in by_name
        # The weapon in the chest belongs to the player once it has an owner.
        self.sword = "weapon_sword" not in by_name or bool(_int(first("weapon_sword"), "m_hInInventory"))
        self.chest = self.sword or any(
            kind == "prop_door_free_rotating" and _int(fields, "m_eDoorState")
            and self._near(fields, (1412.26, -2236.16, 190.0)) for kind, _, fields in rows)

    @staticmethod
    def _near(fields, anchor):
        raw = fields.get("m_vecAbsOrigin", b"")
        return len(raw) == 12 and all(abs(a - b) < 4 for a, b in zip(struct.unpack("<3f", raw), anchor))

    def apply(self, campaign):
        """After the resets of ``Spawn Server``."""
        smoke = campaign.smoke if campaign.map_id == 0 else campaign.smoke_later.get(campaign.map_id)
        if smoke:
            for index, name in enumerate(smoke.names):
                smoke.enabled[index] = self.smoke.get(name.lower(), smoke.enabled[index])
        if campaign.map_id in campaign.entities_later:
            for slot in campaign.entities_later[campaign.map_id].slots:
                hidden = self.off.get((slot.kind, slot.name))
                if hidden is not None:
                    slot.off = hidden
                if slot.kind == "infodecal":
                    slot.off = slot.name in self.decals
                elif slot.kind.startswith("item_"):
                    self._item(slot)
        if campaign.map_id != 0:
            return
        for slot in campaign.entities.slots if campaign.entities else ():
            if slot.kind.startswith("item_"):
                self._item(slot)
        campaign.key_collected = self.key
        campaign.weapon_equipped = self.weapon
        campaign.chain_broken = self.chain
        campaign.chest.opened = self.chest
        campaign.chest.sword_enabled = not self.sword

    def _item(self, slot):
        """Taken or broken before: do not show it until the player comes near."""
        if slot.visible:
            slot.visible = any(kind == slot.kind and (at is None or math.dist(at, slot.start) < 64)
                               for kind, at in self.items)

    def seen(self):
        """Hints of manual_l00.py that no longer apply."""
        return {key for key, done in (("key", self.key), ("chain", self.chain), ("chest", self.chest),
                                      ("sword", self.sword), ("rope", self.rope),
                                      ("coffin", self.coffin)) if done}


def loaded(line):
    """State of the save named by a console line, or None."""
    match = LINE.match(line)
    if not match or os.getenv("RB_SAVE_STATE") == "0":
        return None
    # record.py runs in the game folder of the sandbox.
    path = Path(os.getenv("RB_SAVE_DIR") or "mm/SAVE") / (match[1].decode("ascii") + ".sav")
    try:
        return SaveState(path)
    except (OSError, ValueError, IndexError, KeyError, struct.error) as error:
        print("SAVE STATE unavailable:", type(error).__name__, flush=True)
        return None
