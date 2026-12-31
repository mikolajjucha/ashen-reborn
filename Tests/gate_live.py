#!/usr/bin/env python3
"""Syntetyczny test AR04 L00 gate: dźwignia i krata w UE5."""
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

PREFIX = struct.Struct("<4sII")
MAP = 0
GENERATIONS = 4
EYE = prologue.EYE
CENTER = (720, 370, 880, 530)


def camera(feet: tuple[float, float, float], target: tuple[float, float, float]) -> tuple[float, ...]:
    dx, dy = target[0] - feet[0], target[1] - feet[1]
    dz = target[2] - (feet[2] + EYE)
    yaw = prologue.heading(feet, target)
    pitch = -math.degrees(math.atan2(dz, (dx * dx + dy * dy) ** .5))
    return (*feet[:2], feet[2] + EYE, pitch, yaw, 0.0)


def body(view: tuple[float, ...], flags: int) -> tuple:
    return (*view, 0.0, 0.0, 0.0, 0, 0, flags | 2)


def packet(value: tuple, generation: int, q: int, lift: int, pitch: int) -> bytes:
    header = live.HEADER.pack(b"AR03", time.monotonic_ns(), q, *value)
    return PREFIX.pack(b"AR04", MAP, generation) + header + live.AR03_COUNT.pack(0) + struct.pack(
        "<4sHH", b"GT01", lift, pitch
    )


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
    lever_delta = diff(shots[0], shots[1], CENTER)
    gate_delta = diff(shots[2], shots[3], CENTER)
    print(f"Różnica RGB środka /255 • dźwignia {lever_delta:.2f} • krata {gate_delta:.2f}")
    if lever_delta <= 1.0:
        live.fail("Próbki dźwigni nie zmieniły środka kadru")
    if gate_delta <= 1.0:
        live.fail("Próbki kraty nie zmieniły środka kadru")


def main() -> None:
    lever_view = camera((-700, -3493, 203), (-774, -3493, 276))
    gate_view = camera((-648, -2860, 192), (-648, -2693, 300))
    states = (
        (body(lever_view, 0), 65535, 1350),
        (body(lever_view, 0), 65535, 2250),
        (body(gate_view, 0), 0, 65535),
        (body(gate_view, 0), 3200, 65535),
    )
    run = live.RUN.replace("guards_", "gate_", 1)
    live.OUT = live.PROJECT / "Runs" / run
    live.OUT.parent.mkdir(exist_ok=True)
    env = dict(os.environ, RB_PLAY="1", RB_VERIFY="1", RB_CAMPAIGN="1", RB_RUN=run)
    command = ["gamescope", "--backend", "headless", "-w", "1600", "-h", "900",
               "-W", "1600", "-H", "900", "-r", "60", "--", "env", "-u", "WAYLAND_DISPLAY",
               "SDL_VIDEODRIVER=x11", "./ashen", "play-render"]
    print(f"AR04 • L00 dźwignia i krata • Runs/{run}", flush=True)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock, \
            (live.OUT.parent / f"{run}-gamescope.log").open("wb") as log:
        live.process = subprocess.Popen(
            command, cwd=live.PROJECT, env=env, start_new_session=True,
            stdout=log, stderr=subprocess.STDOUT)
        try:
            live.wait_for({"READY live"}, 0, timeout=90)
            time.sleep(2.65)
            expected = []
            for generation, (sample, lift, pitch) in enumerate(states, 1):
                expected.append(f"AR04 map=L00 generation={generation}")
                path = live.OUT / f"map-{generation}.png"
                deadline, q = time.monotonic() + live.TIMEOUT, generation
                while time.monotonic() < deadline:
                    if live.process.poll() is not None:
                        live.fail(f"UE zakończył się przed {path.name}")
                    q += 4
                    live.send(sock, packet(sample, generation, q, lift, pitch))
                    time.sleep(.05)
                    observed = [line for line in live.report_lines() if line.startswith("AR04 map=")]
                    if observed == expected and live.complete_png(path):
                        break
                    if observed != expected[:len(observed)]:
                        live.fail(f"Nieoczekiwane przejście: {observed}")
                else:
                    live.fail(f"Brak generacji {generation} lub kadru; raport {live.report_lines()[-12:]}")
        finally:
            live.stop_process()
    ended = [line for line in live.report_lines() if line.startswith("SOURCE_ENDED ")]
    if len(ended) != 1:
        live.fail(f"Oczekiwano jednego SOURCE_ENDED, znaleziono {ended}")
    if live.process is None or live.process.returncode != 0:
        code = None if live.process is None else live.process.returncode
        live.fail(f"Gamescope/UE zakończył się kodem {code}")
    verify_images()
    print(f"GATE LIVE OK {run}")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"GATE LIVE FAIL • {exc}", file=sys.stderr)
        raise SystemExit(1)
