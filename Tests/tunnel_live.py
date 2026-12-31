#!/usr/bin/env python3
"""Syntetyczny test AR04 L00 TN01: deski tunelu i śledzone skrzynki w UE5."""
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
TN01 = struct.Struct("<4sI18f")
MAP = 0
GENERATIONS = 4
CENTER = (650, 310, 950, 590)
BOARDS = (
    (825.604, -2278.0, 354.696, 0.0, 0.0, 0.0),
    (825.604, -2278.0, 369.696, 0.0, 0.0, 0.0),
    (825.604, -2278.0, 385.696, 0.0, 0.0, 0.0),
)


def camera(feet: tuple[float, float, float], target: tuple[float, float, float]) -> tuple[float, ...]:
    dx, dy = target[0] - feet[0], target[1] - feet[1]
    dz = target[2] - (feet[2] + prologue.EYE)
    yaw = prologue.heading(feet, target)
    pitch = -math.degrees(math.atan2(dz, (dx * dx + dy * dy) ** .5))
    return (*feet[:2], feet[2] + prologue.EYE, pitch, yaw, 0.0)


def body(view: tuple[float, ...]) -> tuple:
    return (*view, 0.0, 0.0, 0.0, 0, 0, 2)


def tunnel(mask: int, crates: tuple[tuple[float, ...], ...]) -> bytes:
    poses = [0.0] * 18
    for slot, pose in enumerate(crates):
        poses[slot * 6:slot * 6 + 6] = pose
    return TN01.pack(b"TN01", mask, *poses)


def packet(value: tuple, generation: int, q: int, suffix: bytes | None) -> bytes:
    header = live.HEADER.pack(b"AR03", time.monotonic_ns(), q, *value)
    gate = struct.pack("<4sHH", b"GT01", 0, 0)
    planks = struct.pack("<4sI6f", b"PL01", 0, *((0.0,) * 6))
    return PREFIX.pack(b"AR04", MAP, generation) + header + live.AR03_COUNT.pack(0) + gate + planks + (suffix or b"")


def diff(a: Image.Image, b: Image.Image) -> float:
    return sum(ImageStat.Stat(ImageChops.difference(a.crop(CENTER), b.crop(CENTER))).mean) / 3


def verify_images() -> None:
    shots = []
    for generation in range(1, GENERATIONS + 1):
        path = live.OUT / f"map-{generation}.png"
        with Image.open(path) as image:
            if image.size != (1600, 900):
                live.fail(f"Błędny rozmiar {path.name}: {image.size}")
            shots.append(image.convert("RGB"))
    deltas = [diff(shots[a], shots[b]) for a, b in ((0, 1), (1, 2), (2, 3))]
    print("Różnica RGB środka /255 • " + " • ".join(f"kadr {i + 1}/{i + 2}: {d:.2f}" for i, d in enumerate(deltas)))
    if any(value <= 1.0 for value in deltas):
        live.fail("Zmiana TN01 nie zmieniła syntetycznych kadrów tunelu")


def main() -> None:
    view = camera((832, -2375, 313), (835, -2288, 367))
    sample = body(view)
    states = (
        (0x07, ((0.0,) * 6, (0.0,) * 6, (0.0,) * 6)),
        (None, ((0.0,) * 6, (0.0,) * 6, (0.0,) * 6)),
        (0x08, ((858.0, -2302.0, 355.0, 0.0, 0.0, 0.0), (0.0,) * 6, (0.0,) * 6)),
        (0x08, ((830.0, -2250.0, 400.0, 0.0, 35.0, 0.0), (0.0,) * 6, (0.0,) * 6)),
    )
    run = live.RUN.replace("guards_", "tunnel_", 1)
    live.OUT = live.PROJECT / "Runs" / run
    live.OUT.parent.mkdir(exist_ok=True)
    env = dict(os.environ, RB_PLAY="1", RB_VERIFY="1", RB_CAMPAIGN="1", RB_RUN=run)
    command = ["gamescope", "--backend", "headless", "-w", "1600", "-h", "900",
               "-W", "1600", "-H", "900", "-r", "60", "--", "env", "-u", "WAYLAND_DISPLAY",
               "SDL_VIDEODRIVER=x11", "./ashen", "play-render"]
    print(f"AR04 • L00 tunel TN01 • Runs/{run}", flush=True)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock, \
            (live.OUT.parent / f"{run}-gamescope.log").open("wb") as log:
        live.process = subprocess.Popen(command, cwd=live.PROJECT, env=env, start_new_session=True,
                                        stdout=log, stderr=subprocess.STDOUT)
        try:
            live.wait_for({"READY live"}, 0, timeout=90)
            time.sleep(2.65)
            expected = []
            for generation, (mask, crates) in enumerate(states, 1):
                expected.append(f"AR04 map=L00 generation={generation}")
                expected_mask = f"L00Tunnel mask={0 if mask is None else mask}"
                path = live.OUT / f"map-{generation}.png"
                deadline, q = time.monotonic() + live.TIMEOUT, generation
                while time.monotonic() < deadline:
                    if live.process.poll() is not None:
                        live.fail(f"UE zakończył się przed {path.name}")
                    q += 4
                    suffix = None if mask is None else tunnel(mask, crates)
                    live.send(sock, packet(sample, generation, q, suffix))
                    time.sleep(.05)
                    report = live.report_lines()
                    observed = [line for line in report if line.startswith("AR04 map=")]
                    if observed == expected and expected_mask in report and live.complete_png(path):
                        break
                    if observed != expected[:len(observed)]:
                        live.fail(f"Nieoczekiwane przejście: {observed}")
                else:
                    live.fail(f"Brak generacji {generation}, maski lub kadru; raport {live.report_lines()[-12:]}")
        finally:
            live.stop_process()
    ended = [line for line in live.report_lines() if line.startswith("SOURCE_ENDED ")]
    if len(ended) != 1:
        live.fail(f"Oczekiwano jednego SOURCE_ENDED, znaleziono {ended}")
    if live.process is None or live.process.returncode != 0:
        code = None if live.process is None else live.process.returncode
        live.fail(f"Gamescope/UE zakończył się kodem {code}")
    verify_images()
    print(f"TUNNEL LIVE OK {run}")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"TUNNEL LIVE FAIL • {exc}", file=sys.stderr)
        raise SystemExit(1)
