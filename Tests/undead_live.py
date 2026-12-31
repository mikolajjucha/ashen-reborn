#!/usr/bin/env python3
"""Syntetyczny test AR04 L00 UN01: pojawienie, przesunięcie, wymiana ID i reset npc_undead w UE5."""
from __future__ import annotations

import math
import os
import socket
import struct
import subprocess
import sys
import time

from PIL import Image, ImageChops, ImageStat

import guards_live as live
import replay as prologue

PREFIX = struct.Struct("<4sII")
UNDEAD = struct.Struct("<4sii4f")
MAP = 0
ROI = (710, 320, 890, 665)
EYE = (1408.0, -1280.0, 85.0)
TARGET = (1408.0, -1050.0, 36.0)
FIRST = (2, 448, 1408.0, -1050.0, 0.0, 90.0)
SECOND = (3, 449, 1408.0, -1120.0, 0.0, 90.0)


def camera(eye: tuple[float, float, float], target: tuple[float, float, float]) -> tuple[float, ...]:
    dx, dy = target[0] - eye[0], target[1] - eye[1]
    dz = target[2] - eye[2]
    yaw = prologue.heading(eye, target)
    pitch = -math.degrees(math.atan2(dz, (dx * dx + dy * dy) ** .5))
    return (*eye, pitch, yaw, 0.0)


def body(view: tuple[float, ...]) -> tuple:
    # Bit 1 (2) ukrywa ręce.
    return (*view, 0.0, 0.0, 0.0, 0, 0, 2)


def packet(value: tuple, generation: int, q: int, state: tuple[int, int, float, float, float, float] | None) -> bytes:
    header = live.HEADER.pack(b"AR03", time.monotonic_ns(), q, *value)
    suffix = b"" if state is None else UNDEAD.pack(b"UN01", *state)
    return PREFIX.pack(b"AR04", MAP, generation) + header + live.AR03_COUNT.pack(0) + suffix


def diff(a: Image.Image, b: Image.Image, box: tuple[int, int, int, int] = ROI) -> float:
    return sum(ImageStat.Stat(ImageChops.difference(a.crop(box), b.crop(box))).mean) / 3


def verify_images() -> None:
    shots = []
    for generation in range(1, 5):
        path = live.OUT / f"map-{generation}.png"
        if not live.complete_png(path):
            live.fail(f"Niekompletny PNG: {path.name}")
        with Image.open(path) as image:
            if image.size != (1600, 900):
                live.fail(f"Błędny rozmiar {path.name}: {image.size}")
            shots.append(image.convert("RGB"))
    appear = diff(shots[0], shots[1])
    move = diff(shots[1], shots[2])
    reset = diff(shots[2], shots[3])
    noise = diff(shots[0], shots[3])
    print(
        f"Różnica RGB ROI /255 • pojawienie 1→2 {appear:.2f} • przesunięcie 2→3 {move:.2f} "
        f"• reset 3→4 {reset:.2f} • szum tła 1→4 {noise:.2f}"
    )
    if appear <= 1.0:
        live.fail(f"Pojawienie się UN01 nie zmieniło pikseli ROI (1→2): {appear:.2f}")
    if move <= 1.0:
        live.fail(f"Przesunięcie UN01 bliżej nie zmieniło pikseli ROI (2→3): {move:.2f}")
    if reset <= 1.0:
        live.fail(f"Reset UN01 nie zmienił pikseli ROI (3→4): {reset:.2f}")
    if noise >= 1.0:
        live.fail(f"Szum tła przekroczył próg w ROI (1→4): {noise:.2f}")


def main() -> None:
    sample = body(camera(EYE, TARGET))
    states = (None, FIRST, SECOND, None)
    expected_events = [
        f"L00Undead id={FIRST[0]} serial={FIRST[1]}",
        f"L00Undead id={FIRST[0]} serial={FIRST[1]} removed",
        f"L00Undead id={SECOND[0]} serial={SECOND[1]}",
        f"L00Undead id={SECOND[0]} serial={SECOND[1]} removed",
    ]
    run = live.RUN.replace("guards_", "undead_", 1)
    live.OUT = live.PROJECT / "Runs" / run
    live.OUT.parent.mkdir(exist_ok=True)
    env = dict(os.environ, RB_PLAY="1", RB_VERIFY="1", RB_CAMPAIGN="1", RB_RUN=run)
    command = ["gamescope", "--backend", "headless", "-w", "1600", "-h", "900",
               "-W", "1600", "-H", "900", "-r", "60", "--", "env", "-u", "WAYLAND_DISPLAY",
               "SDL_VIDEODRIVER=x11", "./ashen", "play-render"]
    print(f"AR04 • L00 npc_undead UN01 • Runs/{run}", flush=True)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock, \
            (live.OUT.parent / f"{run}-gamescope.log").open("wb") as log:
        live.process = subprocess.Popen(command, cwd=live.PROJECT, env=env, start_new_session=True,
                                        stdout=log, stderr=subprocess.STDOUT)
        try:
            live.wait_for({"READY live"}, 0, timeout=90)
            time.sleep(2.65)
            expected_maps = []
            for generation, state in enumerate(states, 1):
                expected_maps.append(f"AR04 map=L00 generation={generation}")
                path = live.OUT / f"map-{generation}.png"
                deadline, q = time.monotonic() + live.TIMEOUT, generation
                while time.monotonic() < deadline:
                    if live.process.poll() is not None:
                        live.fail(f"UE zakończył się przed {path.name}")
                    q += 4
                    live.send(sock, packet(sample, generation, q, state))
                    time.sleep(.05)
                    lines = live.report_lines()
                    observed = [line for line in lines if line.startswith("AR04 map=")]
                    if observed == expected_maps and live.complete_png(path):
                        break
                    if observed != expected_maps[:len(observed)]:
                        live.fail(f"Nieoczekiwane przejście: {observed}")
                else:
                    live.fail(f"Brak generacji {generation} lub kadru; raport {live.report_lines()[-12:]}")
            events = [line for line in live.report_lines() if line.startswith("L00Undead ")]
            if events != expected_events:
                live.fail(f"Nieoczekiwane zdarzenia UN01: {events}; oczekiwano {expected_events}")
        finally:
            live.stop_process()
    ended = [line for line in live.report_lines() if line.startswith("SOURCE_ENDED ")]
    if len(ended) != 1:
        live.fail(f"Oczekiwano jednego SOURCE_ENDED, znaleziono {ended}")
    if live.process is None or live.process.returncode != 0:
        code = None if live.process is None else live.process.returncode
        live.fail(f"Gamescope/UE zakończył się kodem {code}")
    verify_images()
    print(f"UNDEAD LIVE OK {run}")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"UNDEAD LIVE FAIL • {exc}", file=sys.stderr)
        raise SystemExit(1)
