"""XP01: one-shot effects of the maps after L00, fired by console inputs.

Pure Python. Private/<tag>Bursts/bursts.json (Tools/l01_bursts.py) lists the
explosions, dust bursts and debris shooters of a map. Source echoes every
input it delivers as ``input <activator>: <targetname>.<Input>()``, once per
entity, so equal names are fired in turn.

Suffix after SM01, only while something was fired less than HOLD_NS ago:
``<4sHH>`` 'XP01', count, 0, then ``<IHH3f>`` per event: running number of
this generation (from 1), row of bursts.json, 0, Source position. Events are
repeated in every packet, so UE may drop some and plays each number once.
A row with a parent is moved along with the parent's entity slot.
"""
from __future__ import annotations

import json
import re
import struct
import time
from pathlib import Path

from levels import tag

PRIVATE = Path(__file__).resolve().parents[1] / "Private"
_HEADER = struct.Struct("<4sHH")
_RECORD = struct.Struct("<IHH3f")
_LINE = re.compile(rb"input [^:]*: ([^()]+)\.(Explode|SpawnDust|Shoot)\(\)")
MAX_EVENTS = 32
HOLD_NS = 700_000_000


def manifest(name):
    """Effect list of a map from levels.py."""
    return PRIVATE / (tag(name) + "Bursts/bursts.json")


class Bursts:
    def __init__(self, manifest, entities=None):
        self.entities = entities  # Entities of the same map, for parents
        self.rows = []
        self._by_input = {}
        path = Path(manifest)
        if path.is_file():
            try:
                for index, row in enumerate(json.loads(path.read_text(encoding="utf-8"))["bursts"]):
                    origin = tuple(float(v) for v in row["origin"])
                    if len(origin) != 3:
                        raise ValueError("bad origin")
                    self.rows.append((origin, row.get("parent")))
                    self._by_input.setdefault((row["name"].lower(), row["input"]), []).append(index)
            except (OSError, ValueError, KeyError, TypeError) as error:
                self.rows, self._by_input = [], {}
                print("BURSTS disabled:", type(error).__name__, flush=True)
        self.reset()

    def reset(self):
        self._count = 0
        self._turn = {}
        self._events = []  # (time, number, row, position)

    def _position(self, index):
        origin, parent = self.rows[index]
        slots = self.entities.slots if self.entities else []
        if parent is None or not 0 <= parent < len(slots):
            return origin
        slot = slots[parent]
        return tuple(o + p - s for o, p, s in zip(origin, slot.pos, slot.start))

    def console(self, raw, live=True, now_ns=None):
        if not self.rows or not live or not isinstance(raw, (bytes, bytearray)):
            return
        match = _LINE.fullmatch(bytes(raw).rstrip())
        if not match:
            return
        key = match[1].decode("latin1").lower(), match[2].decode()
        rows = self._by_input.get(key)
        if not rows:
            return
        turn = self._turn.get(key, 0)
        self._turn[key] = turn + 1
        index = rows[turn % len(rows)]
        self._count += 1
        now = time.monotonic_ns() if now_ns is None else now_ns
        self._events.append((now, self._count, index, self._position(index)))
        del self._events[:-MAX_EVENTS]

    def suffix(self, now_ns=None) -> bytes:
        if not self._events:
            return b""
        now = time.monotonic_ns() if now_ns is None else now_ns
        self._events = [e for e in self._events if now - e[0] < HOLD_NS]
        if not self._events:
            return b""
        return _HEADER.pack(b"XP01", len(self._events), 0) + b"".join(
            _RECORD.pack(number, index, 0, *at) for _, number, index, at in self._events)
