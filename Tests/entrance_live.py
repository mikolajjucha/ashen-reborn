#!/usr/bin/env python3
"""Syntetyczny test AR04 L00 entrance: widoczność klucza i drzwi w UE5."""
from __future__ import annotations

import math
import os
import socket
import subprocess
import struct
import sys
import time
from pathlib import Path

from PIL import Image, ImageChops, ImageStat

import guards_live as live
import replay as prologue
sys.path.insert(0, str(live.PROJECT / "Bridge"))
from entrance import DOOR_SAMPLE, DOOR_SHIFT_SHIFT, KEY_PRESENT

PREFIX = struct.Struct("<4sII")
MAP = 0
GENERATIONS = 4
EYE = prologue.EYE


def camera(feet: tuple[float, float, float], target: tuple[float, float, float]) -> tuple[float, ...]:
    dx, dy = target[0] - feet[0], target[1] - feet[1]
    dz = target[2] - (feet[2] + EYE)
    yaw = prologue.heading(feet, target)
    pitch = -math.degrees(math.atan2(dz, (dx * dx + dy * dy) ** .5))
    return (*feet[:2], feet[2] + EYE, pitch, yaw, 0.0)


def body(view: tuple[float, ...], flags: int) -> tuple:
    # Hands ukryte (bit 1), poprawne indeksy póz; flags zawiera realne bity entrance.py.
    return (*view, 0.0, 0.0, 0.0, 0, 0, flags | 2)


def packet(value: tuple, generation: int, q: int) -> bytes:
    header = live.HEADER.pack(b"AR03", time.monotonic_ns(), q, *value)
    return PREFIX.pack(b"AR04", MAP, generation) + header + live.AR03_COUNT.pack(0)


def diff(a: Image.Image, b: Image.Image, box: tuple[int, int, int, int]) -> float:
    return sum(ImageStat.Stat(ImageChops.difference(a.crop(box), b.crop(box))).mean) / 3


def verify_images() -> None:
    shots = []
    for generation in range(1, GENERATIONS + 1):
        path = live.OUT / f"map-{generation}.png"
        with Image.open(path) as image:
            if image.size != (1600, 900):
                live.fail(f"Błędny rozmiar {path.name}: {image.size}")
            shots.append(image.convert("RGB"))
    # Klucz zajmuje ok. 80×55 px w centrum; sąsiedni obszar mierzy zmianę tła.
    key_roi = (720, 370, 880, 530)
    background_roi = (900, 370, 1060, 530)
    door_roi = (240, 120, 1360, 780)
    key_delta = diff(shots[0], shots[1], key_roi)
    background_delta = diff(shots[0], shots[1], background_roi)
    door_delta = diff(shots[2], shots[3], door_roi)
    print(f"Różnica RGB /255 • klucz {key_delta:.2f} • tło obok {background_delta:.2f} • drzwi {door_delta:.2f}")
    if key_delta < 1.0:
        live.fail("Zmiana widoczności klucza nie zmieniła obszaru ołtarza")
    if key_delta <= background_delta:
        live.fail("Zmiana klucza nie wyróżnia się ponad zmianę sąsiedniego tła")
    if door_delta < 1.0:
        live.fail("Przesunięcie drzwi nie zmieniło obszaru drzwi")


def main() -> None:
    # Punkty zgodne z trasą prologu; kierunki celują w klucz i skrzydło, ręce są ukryte.
    key_feet = (*prologue.KEY_AT, prologue.TRUE_START[2])
    door_feet = (*prologue.SOCLE_AT, prologue.TRUE_START[2])
    key_view = camera(key_feet, prologue.KEY)
    door_view = camera(door_feet, (prologue.DOOR_X[0] + 32, prologue.DOOR_Y, 262))
    # entrance.py: KEY_PRESENT, DOOR_SAMPLE i 0/64 jednostek przesunięcia.
    states = (
        body(key_view, KEY_PRESENT | DOOR_SAMPLE), body(key_view, DOOR_SAMPLE),
        body(door_view, DOOR_SAMPLE), body(door_view, DOOR_SAMPLE | (64 << DOOR_SHIFT_SHIFT)),
    )
    run = live.RUN.replace("guards_", "entrance_", 1)
    live.OUT = live.PROJECT / "Runs" / run
    live.OUT.parent.mkdir(exist_ok=True)
    env = dict(os.environ, RB_PLAY="1", RB_VERIFY="1", RB_CAMPAIGN="1", RB_RUN=run)
    command = ["gamescope", "--backend", "headless", "-w", "1600", "-h", "900",
               "-W", "1600", "-H", "900", "-r", "60", "--", "env", "-u", "WAYLAND_DISPLAY",
               "SDL_VIDEODRIVER=x11", "./ashen", "play-render"]
    print(f"AR04 • L00 klucz on/off, drzwi closed/open • Runs/{run}", flush=True)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock, \
            (live.OUT.parent / f"{run}-gamescope.log").open("wb") as log:
        live.process = subprocess.Popen(
            command, cwd=live.PROJECT, env=env, start_new_session=True,
            stdout=log, stderr=subprocess.STDOUT)
        try:
            live.wait_for({"READY live"}, 0, timeout=90)
            time.sleep(2.65)
            sent, expected = {}, []
            for generation, sample in enumerate(states, 1):
                expected.append(f"AR04 map=L00 generation={generation}")
                path = live.OUT / f"map-{generation}.png"
                deadline, q = time.monotonic() + live.TIMEOUT, generation
                while time.monotonic() < deadline:
                    if live.process.poll() is not None:
                        live.fail(f"UE zakończył się przed {path.name}")
                    q += 4
                    live.send(sock, packet(sample, generation, q))
                    sent[q] = generation
                    time.sleep(.05)
                    observed = [line for line in live.report_lines() if line.startswith("AR04 map=")]
                    if observed == expected and live.complete_png(path):
                        break
                    if observed != expected[:len(observed)]:
                        live.fail(f"Nieoczekiwane przejście: {observed}")
                else:
                    live.fail(f"Brak generacji {generation} lub kadru; raport {live.report_lines()[-12:]}")
            if not any("L00Entrance models=3/3" in line for line in live.report_lines()):
                live.fail("Brak L00Entrance models=3/3")
            entrance = [line for line in live.report_lines() if line.startswith("L00Entrance key=")]
            if entrance.count("L00Entrance key=visible") != 1:
                live.fail(f"Brak potwierdzenia widocznego klucza: {entrance}")
        finally:
            live.stop_process()
    ended = [line for line in live.report_lines() if line.startswith("SOURCE_ENDED ")]
    if len(ended) != 1:
        live.fail(f"Oczekiwano jednego SOURCE_ENDED, znaleziono {ended}")
    if live.process is None or live.process.returncode != 0:
        code = None if live.process is None else live.process.returncode
        live.fail(f"Gamescope/UE zakończył się kodem {code}")
    verify_images()
    print(f"ENTRANCE LIVE OK {run}")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"ENTRANCE LIVE FAIL • {exc}", file=sys.stderr)
        raise SystemExit(1)
