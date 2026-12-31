#!/usr/bin/env python3
"""Synthetic AR04 L00 check for board masks and a moved physics beam."""
from __future__ import annotations

import math
import os
import socket
import struct
import subprocess
import sys
import time
from pathlib import Path

from PIL import Image, ImageChops, ImageStat

import guards_live as live
import replay as prologue

PREFIX = struct.Struct("<4sII")
PLANKS = struct.Struct("<4sI6f")
EYE = prologue.EYE
CENTER = (690, 330, 910, 570)
BOARD_TARGET = (246.99, -2445.0, 27.0)
BEAM_START = (347.0, -2341.0, 201.5, 89.5, -144.6, 252.0)
BEAM_END = (669.0, -2375.0, -113.0, 42.0, 136.0, 193.0)
BEAM_MINS = (-6.91, -7.89, -0.74)
BEAM_MAXS = (10.01, 9.0, 51.38)
CHAIN_EYE = (492.0, -2351.0, 40.0)
CHAIN_TARGET = (549.0, -2351.0, 40.0)


def camera(feet: tuple[float, float, float], target: tuple[float, float, float]) -> tuple[float, ...]:
    return camera_eye((feet[0], feet[1], feet[2] + EYE), target)


def camera_eye(eye: tuple[float, float, float], target: tuple[float, float, float]) -> tuple[float, ...]:
    dx, dy = target[0] - eye[0], target[1] - eye[1]
    dz = target[2] - eye[2]
    yaw = prologue.heading(eye, target)
    pitch = -math.degrees(math.atan2(dz, (dx * dx + dy * dy) ** .5))
    return (*eye, pitch, yaw, 0.0)


def source_beam_center() -> tuple[float, float, float]:
    local = tuple((low + high) * .5 for low, high in zip(BEAM_MINS, BEAM_MAXS))
    pitch, yaw, roll = (math.radians(angle) for angle in BEAM_START[3:])
    sp, cp = math.sin(pitch), math.cos(pitch)
    sy, cy = math.sin(yaw), math.cos(yaw)
    sr, cr = math.sin(roll), math.cos(roll)
    forward = (cp * cy, cp * sy, -sp)
    right = (-sr * sp * cy + cr * sy, -sr * sp * sy - cr * cy, -sr * cp)
    up = (cr * sp * cy + sr * sy, cr * sp * sy - sr * cy, cr * cp)
    return tuple(BEAM_START[i] + forward[i] * local[0] + right[i] * local[1] + up[i] * local[2]
                 for i in range(3))


def body(view: tuple[float, ...]) -> tuple:
    return (*view, 0.0, 0.0, 0.0, 0, 0, 2)


def packet(value: tuple, generation: int, q: int, mask: int,
           beam: tuple[float, ...] = (0.0,) * 6) -> bytes:
    header = live.HEADER.pack(b"AR03", time.monotonic_ns(), q, *value)
    return (PREFIX.pack(b"AR04", 0, generation) + header + live.AR03_COUNT.pack(0)
            + PLANKS.pack(b"PL01", mask, *beam))


def diff(a: Image.Image, b: Image.Image, box: tuple[int, int, int, int]) -> float:
    return sum(ImageStat.Stat(ImageChops.difference(a.crop(box), b.crop(box))).mean) / 3


def verify_images() -> None:
    shots = []
    for generation in range(1, 7):
        path = live.OUT / f"map-{generation}.png"
        with Image.open(path) as image:
            if image.size != (1600, 900):
                live.fail(f"Błędny rozmiar {path.name}: {image.size}")
            shots.append(image.convert("RGB"))
    board_delta = diff(shots[0], shots[1], CENTER)
    beam_delta = diff(shots[2], shots[3], CENTER)
    chain_delta = diff(shots[4], shots[5], CENTER)
    print(f"Różnica RGB środka /255 • deski {board_delta:.2f} • belka {beam_delta:.2f} • łańcuch {chain_delta:.2f}")
    if board_delta <= 1.0:
        live.fail("Próbki desek nie zmieniły środka kadru")
    if beam_delta <= 1.0:
        live.fail("Próbki belki nie zmieniły środka kadru")
    if chain_delta <= 1.0:
        live.fail("Próbki bitu 32 łańcucha nie zmieniły środka kadru")


def main() -> None:
    board_view = camera((210.0, -2520.0, 25.0), BOARD_TARGET)
    beam_view = camera_eye((330.0, -2403.0, 185.0), source_beam_center())
    chain_view = camera_eye(CHAIN_EYE, CHAIN_TARGET)
    states = (
        (body(board_view), 0, (0.0,) * 6),
        (body(board_view), 15, (0.0,) * 6),
        (body(beam_view), 31, BEAM_START),
        (body(beam_view), 31, BEAM_END),
        (body(chain_view), 0, (0.0,) * 6),
        ((*chain_view, 0.0, 0.0, 0.0, 0, 0, 2 | (1 << 5)), 0, (0.0,) * 6),
    )
    run = live.RUN.replace("guards_", "planks_", 1)
    live.OUT = live.PROJECT / "Runs" / run
    live.OUT.parent.mkdir(exist_ok=True)
    env = dict(os.environ, RB_PLAY="1", RB_VERIFY="1", RB_CAMPAIGN="1", RB_RUN=run)
    command = ["gamescope", "--backend", "headless", "-w", "1600", "-h", "900",
               "-W", "1600", "-H", "900", "-r", "60", "--", "env", "-u", "WAYLAND_DISPLAY",
               "SDL_VIDEODRIVER=x11", "./ashen", "play-render"]
    print(f"AR04 • L00 deski i belka • Runs/{run}", flush=True)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock, \
            (live.OUT.parent / f"{run}-gamescope.log").open("wb") as log:
        live.process = subprocess.Popen(command, cwd=live.PROJECT, env=env,
                                        start_new_session=True, stdout=log, stderr=subprocess.STDOUT)
        try:
            live.wait_for({"READY live"}, 0, timeout=90)
            time.sleep(2.65)
            masks_seen = []
            expected_generations = []
            for generation, (sample, mask, beam) in enumerate(states, 1):
                expected_generations.append(f"AR04 map=L00 generation={generation}")
                path = live.OUT / f"map-{generation}.png"
                deadline, q = time.monotonic() + live.TIMEOUT, generation
                while time.monotonic() < deadline:
                    if live.process.poll() is not None:
                        live.fail(f"UE zakończył się przed {path.name}")
                    q += 4
                    live.send(sock, packet(sample, generation, q, mask, beam))
                    time.sleep(.05)
                    lines = live.report_lines()
                    observed = [line for line in lines if line.startswith("AR04 map=")]
                    masks_seen = [line for line in lines if line.startswith("L00Planks mask=")]
                    if observed == expected_generations and live.complete_png(path):
                        break
                    if observed != expected_generations[:len(observed)]:
                        live.fail(f"Nieoczekiwane przejście: {observed}")
                else:
                    live.fail(f"Brak generacji {generation} lub kadru; raport {live.report_lines()[-12:]}")
            # Each generation resets Planks before applying its first sample.
            wanted = ["L00Planks mask=0", "L00Planks mask=15", "L00Planks mask=0",
                      "L00Planks mask=31", "L00Planks mask=0", "L00Planks mask=31",
                      "L00Planks mask=0", "L00Planks mask=0", "L00Planks mask=0"]
            if masks_seen != wanted:
                live.fail(f"Nieoczekiwane maski PL01: {masks_seen}, oczekiwano {wanted}")
        finally:
            live.stop_process()
    ended = [line for line in live.report_lines() if line.startswith("SOURCE_ENDED ")]
    if len(ended) != 1:
        live.fail(f"Oczekiwano jednego SOURCE_ENDED, znaleziono {ended}")
    if live.process is None or live.process.returncode != 0:
        code = None if live.process is None else live.process.returncode
        live.fail(f"Gamescope/UE zakończył się kodem {code}")
    verify_images()
    print(f"PLANKS LIVE OK {run}")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"PLANKS LIVE FAIL • {exc}", file=sys.stderr)
        raise SystemExit(1)
