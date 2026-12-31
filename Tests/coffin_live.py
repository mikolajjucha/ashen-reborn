#!/usr/bin/env python3
"""Syntetyczne kadry CF01 L00: wisząca trumna, lina, opuszczenie i reset UE5."""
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
COFFIN = struct.Struct("<4sI6f")
MAP = 0
ROPE_ROI = (500, 300, 1200, 700)
COFFIN_ROI = (550, 600, 850, 870)
HANGING = (1410.0, -1745.0, 372.0, 0.0, 0.0, 0.0)
DROPPED = (1410.0, -1745.0, 170.0, 0.0, 0.0, 0.0)


def camera(eye: tuple[float, float, float], target: tuple[float, float, float]) -> tuple[float, ...]:
    dx, dy = target[0] - eye[0], target[1] - eye[1]
    dz = target[2] - eye[2]
    yaw = prologue.heading(eye, target)
    pitch = -math.degrees(math.atan2(dz, (dx * dx + dy * dy) ** .5))
    return (*eye, pitch, yaw, 0.0)


def body(view: tuple[float, ...]) -> tuple:
    return (*view, 0.0, 0.0, 0.0, 0, 0, 2)


def packet(value: tuple, generation: int, q: int, state: tuple[int, tuple[float, ...]] | None) -> bytes:
    header = live.HEADER.pack(b"AR03", time.monotonic_ns(), q, *value)
    suffix = b"" if state is None else COFFIN.pack(b"CF01", state[0], *state[1])
    return PREFIX.pack(b"AR04", MAP, generation) + header + live.AR03_COUNT.pack(0) + suffix


def diff(a: Image.Image, b: Image.Image, box: tuple[int, int, int, int]) -> float:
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
    deltas = (diff(shots[0], shots[1], ROPE_ROI), diff(shots[1], shots[2], COFFIN_ROI),
              diff(shots[2], shots[3], COFFIN_ROI))
    print("Różnica RGB ROI /255 • lina zdjęta {:.2f} • trumna opuszczona {:.2f} • reset {:.2f}".format(*deltas))
    labels = ("Zdjęcie liny", "Opuszczenie trumny", "Reset trumny")
    for label, value in zip(labels, deltas):
        if value <= 1.0:
            live.fail(f"{label} nie zmieniło pikseli ROI (delta {value:.2f})")


def main() -> None:
    sample = body(camera((1410.0, -2192.0, 260.0), (1410.0, -1745.0, 372.0)))
    states = ((3, HANGING), (1, HANGING), (1, DROPPED), None)
    run = live.RUN.replace("guards_", "coffin_", 1)
    live.OUT = live.PROJECT / "Runs" / run
    live.OUT.parent.mkdir(exist_ok=True)
    env = dict(os.environ, RB_PLAY="1", RB_VERIFY="1", RB_CAMPAIGN="1", RB_RUN=run)
    command = ["gamescope", "--backend", "headless", "-w", "1600", "-h", "900",
               "-W", "1600", "-H", "900", "-r", "60", "--", "env", "-u", "WAYLAND_DISPLAY",
               "SDL_VIDEODRIVER=x11", "./ashen", "play-render"]
    print(f"AR04 • L00 trumna CF01 • Runs/{run}", flush=True)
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
            masks = [line for line in live.report_lines() if line.startswith("L00Coffin mask=")]
            expected_masks = ["L00Coffin mask=3", "L00Coffin mask=0", "L00Coffin mask=1",
                              "L00Coffin mask=0", "L00Coffin mask=1", "L00Coffin mask=0"]
            if masks != expected_masks:
                live.fail(f"Nieoczekiwane maski CF01: {masks}; oczekiwano {expected_masks}")
        finally:
            live.stop_process()
    ended = [line for line in live.report_lines() if line.startswith("SOURCE_ENDED ")]
    if len(ended) != 1:
        live.fail(f"Oczekiwano jednego SOURCE_ENDED, znaleziono {ended}")
    if live.process is None or live.process.returncode != 0:
        code = None if live.process is None else live.process.returncode
        live.fail(f"Gamescope/UE zakończył się kodem {code}")
    verify_images()
    print(f"COFFIN LIVE OK {run}")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"COFFIN LIVE FAIL • {exc}", file=sys.stderr)
        raise SystemExit(1)
