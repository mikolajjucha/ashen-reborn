"""SM01: enabled state of a map's env_smokestack emitters UE draws.

Pure Python. The emitter list comes from Private/<tag>Smoke/smoke.json
(index, targetname, initial enabled flag). Most emitters run constantly,
but the event-driven ones (door dust, cut rope, shaft rays) start off and
Source switches them with TurnOn/TurnOff/Toggle inputs, echoed on the
console as ``input <activator>: <targetname>.<Input>()`` — the same shape
Entities.console and Campaign.console_input already read.

Suffix: ``<4sHH>`` 'SM01', emitter count, 0, then a bit mask with bit *i*
(LSB first) set when emitter *i* is enabled. The full state is sent in
every sample, so UE may drop any packet. reset() restores the map's
initial state, which is also the state after loading a save with no
evidence yet. Later maps (``later=True``) also follow Kill, which removes the
emitter for good, and stay silent without a manifest.
"""
from __future__ import annotations

import json
import re
import struct
from pathlib import Path

from levels import tag

DEFAULT_MANIFEST = Path(__file__).resolve().parents[1] / "Private/L00Smoke/smoke.json"
_HEADER = struct.Struct("<4sHH")
_LINE = re.compile(rb"input [^:]*: ([^()]+)\.(TurnOn|TurnOff|Toggle)\(\)")
_KILL = re.compile(rb"input [^:]*: ([^()]+)\.Kill\(\)")
MAX_EMITTERS = 256  # DecodeAR03 takes a 32-byte mask


def manifest(name):
    """Emitter list of a map from levels.py."""
    return DEFAULT_MANIFEST.parents[1] / (tag(name) + "Smoke/smoke.json")


class SmokeEvents:
    def __init__(self, manifest=DEFAULT_MANIFEST, later=False):
        self.later = later
        self.killed: set[int] = set()
        self.names: list[str] = []
        self.initial: list[bool] = []
        self.enabled: list[bool] = []
        self._by_name: dict[str, list[int]] = {}
        if later and not Path(manifest).is_file():
            return
        try:
            rows = json.loads(Path(manifest).read_text(encoding="utf-8"))["emitters"]
            if not rows or len(rows) > MAX_EMITTERS:
                raise ValueError("bad emitter count")
            for position, row in enumerate(rows):
                name = row["name"]
                if not isinstance(name, str) or not (name or later):
                    raise ValueError("malformed emitter %d" % position)
                # Index order is the manifest order; smoke.json also stores
                # an explicit "index" which must agree with it.
                if int(row.get("index", position)) != position:
                    raise ValueError("emitter index gap at %d" % position)
                self.names.append(name)
                self.initial.append(bool(row.get("enabled", False)))
                if name:
                    self._by_name.setdefault(name.lower(), []).append(position)
            self.enabled = list(self.initial)
        except (OSError, ValueError, KeyError, TypeError) as error:
            self.names = []
            self.initial = []
            self.enabled = []
            self._by_name = {}
            print("SMOKE disabled:", type(error).__name__, flush=True)

    def reset(self):
        self.killed.clear()
        self.enabled = list(self.initial)

    def console(self, raw):
        """Apply a TurnOn/TurnOff/Toggle console echo to every same-named emitter."""
        if not self.names or not isinstance(raw, (bytes, bytearray)):
            return
        line = bytes(raw).rstrip()
        gone = _KILL.fullmatch(line) if self.later else None
        if gone:
            for index in self._by_name.get(gone[1].decode("latin1").lower(), ()):
                self.enabled[index] = False
                self.killed.add(index)
            return
        match = _LINE.fullmatch(line)
        if not match:
            return
        indexes = self._by_name.get(match[1].decode("latin1").lower())
        if not indexes:
            return
        action = match[2]
        for index in indexes:
            if index in self.killed:
                continue
            if action == b"Toggle":
                self.enabled[index] = not self.enabled[index]
            else:
                self.enabled[index] = action == b"TurnOn"

    def suffix(self) -> bytes:
        if not self.names:
            return b""
        mask = bytearray((len(self.names) + 7) // 8)
        for index, on in enumerate(self.enabled):
            if on:
                mask[index // 8] |= 1 << (index % 8)
        return _HEADER.pack(b"SM01", len(self.names), 0) + bytes(mask)
