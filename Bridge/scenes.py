"""Cutscenes played by the hidden Source game: state for the UE renderer.

Source runs a scene itself. This module only follows the console echo of map
inputs (``input X: name.Start()``, ``.Fade()``, ``CinematicBegin()``) and turns
it into one datagram per sample, straight to UE on 127.0.0.1:28029:

  <4sIIII f 4f H> SC01, q, map id, generation, flags, field of view (degrees,
  0 = unknown), fade colour r g b a (0..1), caption length, UTF-8 caption.
  flags: 1 cinematic (no HUD, no control), 2 Source camera away from the player,
  4 this camera sees only sky in Source, so the level around it is not drawn.

Lines, fades and camera starts come from Private/Scenes/<map>.json
(Tools/scenes_export.py), so no scene is special here. The field of view is the
one client.dll really used: VW01 <4sIIf> from the plugin on 127.0.0.1:28030.
Time runs on the Source sample clock, hence it stops with the game.
RB_SCENES=0 switches everything off (record.py). RB_LANG=pl (default) reads the
captions of Private/Scenes/pl; a map missing there keeps the English ones.
"""
from __future__ import annotations

import json
import math
import os
from pathlib import Path
import re
import socket
import struct

from levels import READY

DATA = Path(__file__).resolve().parents[1] / "Private/Scenes"
MAPS = {name.lower().encode(): name.lower() for name in READY}
HEADER = struct.Struct("<4sIIIIf4fH")
VIEW = struct.Struct("<4sIIf")
UE_ADDRESS = ("127.0.0.1", 28029)
VIEW_PORT = 28030
CINEMATIC, DETACHED, SKY_ONLY = 1, 2, 4
LINGER = 1.0        # seconds a caption stays after its line
MAX_STEP = .1       # Source clamps one host frame the same way
MAX_TEXT = 900
_SPAWN = re.compile(rb"^Spawn Server\s+(\S+)", re.I)
_INPUT = re.compile(rb"^input [^:]*: ([^()]+)\.(\w+)\(")
_USED = {"start", "cancel", "stop", "kill", "pause", "resume", "fade", "cinematicbegin", "cinematicend"}


class _Running:
    def __init__(self, name, scene):
        self.name, self.scene = name, scene
        self.at, self.paused = 0.0, False


class Scenes:
    def __init__(self, data=DATA, listen=True):
        self.data = {}
        polish = Path(data) / "pl"
        for key in MAPS.values():
            try:
                path = polish / f"{key}.json"
                if os.getenv("RB_LANG") == "en" or not path.is_file():
                    path = Path(data) / f"{key}.json"
                self.data[key] = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError) as error:
                print("SCENES no data for", key, type(error).__name__, flush=True)
        self.sock = None
        if listen:
            self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            try:
                self.sock.bind(("127.0.0.1", VIEW_PORT))
                self.sock.setblocking(False)
            except OSError:  # without it UE keeps the default field of view
                self.sock.close()
                self.sock = None
        self.reset()

    def reset(self, level=None):
        self.level = self.data.get(level) or {"scenes": {}, "fades": {}, "cameras": []}
        self.running, self.waiting, self.fades = [], [], []
        self.cinematic = self.detached = False
        self.sky_only = False
        self.fov, self.ms, self.q = 0.0, None, 0

    def console(self, line):
        """One raw console line, in order."""
        if line.startswith(b"Spawn Server"):
            match = _SPAWN.match(line)
            name = match[1].removesuffix(b":").lower() if match else b""
            self.reset(MAPS.get(name))
            return
        if line.startswith(b"Loading game from SAVE"):
            self.reset()
            return
        if not line.startswith(b"input "):
            return
        match = _INPUT.match(line)
        if not match:
            return
        name, action = match[1].decode("latin1").lower(), match[2].decode("latin1").lower()
        if action not in _USED:
            return
        if action.startswith("cinematic"):
            self.cinematic = action == "cinematicbegin"
        elif action == "fade" and name in self.level["fades"]:
            self.fades.append([0.0, self.level["fades"][name]])
        elif name in self.level["scenes"]:
            self._scene(name, action)

    def _scene(self, name, action):
        if action == "start":
            if any(r.name == name for r in self.running + self.waiting):
                return
            self.waiting.append(_Running(name, self.level["scenes"][name]))
            self._admit()
        elif action in ("pause", "resume"):
            for r in self.running:
                if r.name == name:
                    r.paused = action == "pause"
        else:
            self.running = [r for r in self.running if r.name != name]
            self.waiting = [r for r in self.waiting if r.name != name]
            self._admit()

    def _admit(self):
        # busyactor: a scene waits until its actor has finished the previous one.
        for r in list(self.waiting):
            actor = r.scene["actor"]
            if r.scene["busy"] and actor and any(
                    o.scene["actor"] == actor and not o.paused for o in self.running):
                continue
            self.waiting.remove(r)
            self.running.append(r)

    def sample(self, q, ms, detached, stopped=False):
        """Advance to this Source sample."""
        step = 0.0 if self.ms is None else ((ms - self.ms) & 0xFFFFFFFF) / 1000
        self.ms, self.q, self.detached = ms, q, bool(detached)
        step = 0.0 if stopped else min(step, MAX_STEP)
        for r in self.running:
            if not r.paused:
                r.at += step
        self.running = [r for r in self.running if r.at < r.scene["length"]]
        self._admit()
        for f in self.fades:
            f[0] += step
        self.fades = [f for f in self.fades if f[1]["stay"] or f[0] <= f[1]["duration"] + f[1]["hold"]]
        while self.sock:
            try:
                packet = self.sock.recv(64)
            except OSError:
                break
            if len(packet) == VIEW.size:
                magic, _, _, fov = VIEW.unpack(packet)
                if magic == b"VW01" and math.isfinite(fov) and 2 <= fov <= 170:
                    self.fov = fov

    def at_camera(self, view):
        """True once Source draws from a scripted camera of this map.

        A getpos line can still show the previous map for a few samples.
        """
        def near(key):
            return any(math.dist(view[:3], c) < 2 for c in self.level.get(key, ()))
        self.sky_only = self.detached and near("sky_only")
        return self.detached and near("cameras")

    def fade(self):
        """Colour and opacity, as CViewEffects::FadeCalculate."""
        alpha, colours = 0.0, []
        for at, f in self.fades:
            ramp = f["duration"]
            if f["fade_in"]:
                part = 1 - (at - f["hold"]) / ramp if ramp > 0 else float(at <= f["hold"])
            else:
                part = at / ramp if ramp > 0 else 1.0
            alpha = max(alpha, min(1.0, max(0.0, part)) * f["alpha"] / 255)
            colours.append(f["rgb"])
        if not colours:
            return 0.0, 0.0, 0.0, 0.0
        return (*(sum(c[i] for c in colours) / len(colours) / 255 for i in range(3)), alpha)

    def caption(self):
        text = []
        for r in self.running:
            spoken = [line for line in r.scene["lines"] if line[0] <= r.at < line[1] + LINGER]
            if spoken:  # a new line replaces the lingering one
                text.append(spoken[-1][2])
        return "\n".join(dict.fromkeys(text))

    def packet(self, map_id, generation):
        text = self.caption().encode("utf-8")[:MAX_TEXT]
        text = text.decode("utf-8", "ignore").encode("utf-8")
        flags = (CINEMATIC if self.cinematic else 0) | (DETACHED if self.detached else 0) | (
            SKY_ONLY if self.sky_only else 0)
        return HEADER.pack(b"SC01", self.q & 0xFFFFFFFF, map_id, generation, flags,
                           self.fov, *self.fade(), len(text)) + text
