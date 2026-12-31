#!/usr/bin/env python3
"""Syntetyczny test AR04 L00 CH01: pokrywa i miecz skrzyni w UE5."""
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
CHEST = struct.Struct("<4sI12f")
MAP = 0
ROI = (575, 332, 780, 560)
LID = (1412.26, -2236.16, 190.0, 0.0, 105.0, 0.0)
SWORD = (1424.0, -2223.0, 182.0, 10.0, 172.0, 300.0)


def camera_eye(eye: tuple[float, float, float], target: tuple[float, float, float]) -> tuple[float, ...]:
    dx, dy = target[0] - eye[0], target[1] - eye[1]
    dz = target[2] - eye[2]
    yaw = prologue.heading(eye, target)
    pitch = -math.degrees(math.atan2(dz, (dx * dx + dy * dy) ** .5))
    return (*eye, pitch, yaw, 0.0)


def body(view: tuple[float, ...]) -> tuple:
    return (*view, 0.0, 0.0, 0.0, 0, 0, 2)


def packet(value: tuple, generation: int, q: int, mask: int | None) -> bytes:
    header = live.HEADER.pack(b"AR03", time.monotonic_ns(), q, *value)
    suffix = b""
    if mask is not None:
        lid = LID if mask & 1 else (0.0,) * 6
        sword = SWORD if mask & 2 else (0.0,) * 6
        suffix = CHEST.pack(b"CH01", mask, *lid, *sword)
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
    lid_delta = diff(shots[0], shots[1])
    sword_appear_delta = diff(shots[0], shots[2])
    sword_reset_delta = diff(shots[2], shots[3])
    noise_delta = diff(shots[0], shots[3])
    print(
        f"Różnica RGB ROI /255 • pokrywa 1→2 {lid_delta:.2f} • miecz 1→3 {sword_appear_delta:.2f} "
        f"• miecz 3→4 {sword_reset_delta:.2f} • szum 1→4 {noise_delta:.2f}"
    )
    if lid_delta <= 1.0:
        live.fail("Pokrywa nie zmieniła pikseli ROI (1→2)")
    if sword_appear_delta <= 1.0:
        live.fail("Pojawienie się miecza nie zmieniło pikseli ROI (1→3)")
    if sword_reset_delta <= 1.0:
        live.fail("Zniknięcie miecza nie zmieniło pikseli ROI (3→4)")
    if noise_delta >= 1.0:
        live.fail(f"Szum tła przekroczył próg w ROI (1→4): {noise_delta:.2f}")


def main() -> None:
    sample = body(camera_eye((1410.0, -2192.0, 260.0), (1410.0, -2222.0, 186.0)))
    states = (None, 1, 2, None)
    run = live.RUN.replace("guards_", "chest_", 1)
    live.OUT = live.PROJECT / "Runs" / run
    live.OUT.parent.mkdir(exist_ok=True)
    env = dict(os.environ, RB_PLAY="1", RB_VERIFY="1", RB_CAMPAIGN="1", RB_RUN=run)
    command = ["gamescope", "--backend", "headless", "-w", "1600", "-h", "900",
               "-W", "1600", "-H", "900", "-r", "60", "--", "env", "-u", "WAYLAND_DISPLAY",
               "SDL_VIDEODRIVER=x11", "./ashen", "play-render"]
    print(f"AR04 • L00 skrzynia CH01 • Runs/{run}", flush=True)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock, \
            (live.OUT.parent / f"{run}-gamescope.log").open("wb") as log:
        live.process = subprocess.Popen(command, cwd=live.PROJECT, env=env, start_new_session=True,
                                        stdout=log, stderr=subprocess.STDOUT)
        try:
            live.wait_for({"READY live", "L00Chest models=2 instances=2"}, 0, timeout=90)
            time.sleep(2.65)
            expected_generations = []
            masks_seen = []
            for generation, mask in enumerate(states, 1):
                expected_generations.append(f"AR04 map=L00 generation={generation}")
                path = live.OUT / f"map-{generation}.png"
                deadline, q = time.monotonic() + live.TIMEOUT, generation
                while time.monotonic() < deadline:
                    if live.process.poll() is not None:
                        live.fail(f"UE zakończył się przed {path.name}")
                    q += 4
                    live.send(sock, packet(sample, generation, q, mask))
                    time.sleep(.05)
                    lines = live.report_lines()
                    observed = [line for line in lines if line.startswith("AR04 map=")]
                    masks_seen = [line for line in lines if line.startswith("L00Chest mask=")]
                    if observed == expected_generations and live.complete_png(path):
                        break
                    if observed != expected_generations[:len(observed)]:
                        live.fail(f"Nieoczekiwane przejście: {observed}")
                else:
                    live.fail(f"Brak generacji {generation} lub kadru; raport {live.report_lines()[-12:]}")
            if masks_seen != ["L00Chest mask=1", "L00Chest mask=0", "L00Chest mask=2", "L00Chest mask=0"]:
                live.fail(f"Nieoczekiwane maski CH01: {masks_seen}")
        finally:
            live.stop_process()
    ended = [line for line in live.report_lines() if line.startswith("SOURCE_ENDED ")]
    if len(ended) != 1:
        live.fail(f"Oczekiwano jednego SOURCE_ENDED, znaleziono {ended}")
    if live.process is None or live.process.returncode != 0:
        code = None if live.process is None else live.process.returncode
        live.fail(f"Gamescope/UE zakończył się kodem {code}")
    verify_images()
    print(f"CHEST LIVE OK {run}")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"CHEST LIVE FAIL • {exc}", file=sys.stderr)
        raise SystemExit(1)
