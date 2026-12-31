#!/usr/bin/env python3
"""Syntetyczny test AR04 w jednej sesji UE5 bez Source. F9 symuluje nowa generacja."""
from __future__ import annotations

import csv
import json
import os
import socket
import struct
import subprocess
import sys
import time
from pathlib import Path

from PIL import Image, ImageChops, ImageStat

import guards_live as live

PRIVATE = live.PROJECT / "Private"
PREFIX = struct.Struct("<4sII")
MAPS = ("L00", "L01_A")
ROUTE = (0, 1, 1, 0)
EYE_HEIGHT = 64.0


def frames(path: Path):
    for frame in live.HEADER.iter_unpack(path.read_bytes()):
        if frame[0] != b"AR02":
            live.fail(f"Błędny nagłówek AR02 w {path}")
        yield frame


def samples() -> tuple[tuple, tuple]:
    arena = next(f for f in frames(PRIVATE / "loop.bin") if f[2] == 388)
    chapter = PRIVATE / "L01_A"
    shots = chapter / "shots.bin"
    if shots.is_file():
        # Pierwsza kamera po załadowaniu może patrzeć prosto pod nogi.
        shot = min(frames(shots), key=lambda f: abs(f[6]))
        camera = shot[3:9]
        print(f"L01_A • kamera z shots.bin q={shot[2]}")
    else:
        manifest = json.loads((chapter / "manifest.json").read_text())
        start = manifest["entities"]["player_starts"][0]
        x, y, z = start["source"]
        pitch, yaw, roll = map(float, start["angles_source"].split())
        camera = (x, y, z + EYE_HEIGHT, pitch, yaw, roll)
        print(f"L01_A • syntetyczna kamera info_player_start[0] + {EYE_HEIGHT:g}")
    # Wspólne indeksy póz pozostają poprawne, bit 1 ukrywa ręce.
    chapter_body = (*camera, 0, 0, 0, *arena[-3:-1], 2)
    return arena[3:], chapter_body


def packet(body: tuple, level: int, generation: int, q: int) -> bytes:
    header = live.HEADER.pack(b"AR03", time.monotonic_ns(), q, *body)
    return PREFIX.pack(b"AR04", level, generation) + header + live.AR03_COUNT.pack(0)


def transitions() -> list[str]:
    return [line for line in live.report_lines() if line.startswith("AR04 map=")]


def exercise(sock: socket.socket, bodies: tuple) -> dict[int, int]:
    sent = {}
    expected = []
    q = 387
    for generation, level in enumerate(ROUTE, 1):
        state = live.OUT / "source-state"
        if generation == 3:
            state.write_text("loading\n")
            time.sleep(0.35)
            q += 1
            live.send(sock, packet(bodies[level], level, generation - 1, q))
            time.sleep(0.25)
            state.write_text("playing\n")
        expected.append(f"AR04 map={MAPS[level]} generation={generation}")
        path = live.OUT / f"map-{generation}.png"
        deadline = time.monotonic() + live.TIMEOUT
        while time.monotonic() < deadline:
            if live.process.poll() is not None:
                live.fail(f"UE zakończył się przed {path.name}")
            q += 1
            live.send(sock, packet(bodies[level], level, generation, q))
            sent[q] = generation
            time.sleep(0.05)
            observed = transitions()
            if observed == expected and live.complete_png(path):
                break
            if observed != expected[:len(observed)]:
                live.fail(f"Nieoczekiwane przejście {observed}")
        else:
            live.fail(f"Brak {expected[-1]} lub pełnego {path.name}, raport {live.report_lines()[-10:]}")

        if generation in (2, 3):
            # Próby dostają osobne q. Ich obecność w timing.csv to błąd nawet
            # wtedy, gdy odbiornik podmienił tylko kamerę bez wpisu o mapie.
            for bad_generation in (generation, generation - 1, generation + 10):
                q += 1
                bad = packet(bodies[0], 0, bad_generation, q)
                if bad_generation > generation:
                    bad = bad[:-4] + live.AR03_COUNT.pack(1)  # brakuje rekordu NPC
                live.send(sock, bad)
                time.sleep(0.25)
                if transitions() != expected:
                    live.fail(f"Odbiornik zmienił mapę po błędnej próbce q={q}")
    return sent


def verify_report(sent: dict[int, int]) -> None:
    expected = [f"AR04 map={MAPS[level]} generation={g}" for g, level in enumerate(ROUTE, 1)]
    if transitions() != expected:
        live.fail(f"Niepoprawna kolejność map {transitions()}")
    ended = [line for line in live.report_lines() if line.startswith("SOURCE_ENDED ")]
    if len(ended) != 1:
        live.fail(f"Niepoprawne zakończenie sesji {ended}")
    counts = dict(field.split("=", 1) for field in ended[0].split()[1:] if "=" in field)
    received, applied, buffers = (int(counts[k]) for k in ("received", "applied", "backbuffers"))
    if not len(ROUTE) <= buffers <= applied <= received <= len(sent):
        live.fail(f"Błędne liczniki dla {len(sent)} poprawnych próbek • {ended[0]}")
    with (live.OUT / "timing.csv").open(newline="") as stream:
        rows = list(csv.DictReader(stream))
    seen = set()
    previous = 0
    for row in rows:
        q, relay, apply, ready = (int(row[k]) for k in ("q", "relay_ns", "apply_ns", "backbuffer_ns"))
        if q not in sent or q <= previous or not 0 < relay <= apply <= ready:
            live.fail(f"Błędny bufor lub niedozwolona próbka {row}")
        previous = q
        seen.add(sent[q])
    if len(rows) != buffers or seen != set(sent.values()):
        live.fail(f"Brak buforów dla wszystkich generacji • {seen} • {ended[0]}")
    print(ended[0])


def verify_images() -> None:
    images = []
    for generation in range(1, len(ROUTE) + 1):
        path = live.OUT / f"map-{generation}.png"
        with Image.open(path) as image:
            if image.size != (1600, 900):
                live.fail(f"Błędny rozmiar {path.name} {image.size}")
            small = image.convert("RGB").resize((160, 90), Image.Resampling.BOX)
        stats = ImageStat.Stat(small.convert("L"))
        if stats.mean[0] < 4 or stats.stddev[0] < 3:
            live.fail(f"Czarny lub jednolity kadr {path.name}")
        images.append(small)

    def difference(a, b):
        return sum(ImageStat.Stat(ImageChops.difference(a, b)).mean) / 3

    arena, chapter, reload, back = images
    drift = difference(arena, back)
    gap = min(difference(a, b) for a in (arena, back) for b in (chapter, reload))
    print(f"Średnia różnica RGB /255 • powrót L00 {drift:.2f} • między mapami min. {gap:.2f}")
    if drift > 12 or gap < 8 or gap <= 2 * drift:
        live.fail("Niespójny powrót do L00 lub za mała różnica między mapami")


def main() -> None:
    bodies = samples()
    run = live.RUN.replace("guards_", "campaign_", 1)
    live.OUT = live.PROJECT / "Runs" / run
    live.OUT.parent.mkdir(exist_ok=True)
    env = dict(os.environ, RB_PLAY="1", RB_VERIFY="1", RB_CAMPAIGN="1", RB_RUN=run)
    command = ["gamescope", "--backend", "headless", "-w", "1600", "-h", "900",
               "-W", "1600", "-H", "900", "-r", "60", "--",
               "env", "-u", "WAYLAND_DISPLAY", "SDL_VIDEODRIVER=x11", "./ashen", "play-render"]
    print(f"AR04 • syntetyczna sesja L00 → L01_A → F9 → L00 • Runs/{run}", flush=True)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock, \
            (live.OUT.parent / f"{run}-gamescope.log").open("wb") as log:
        sock.settimeout(1)
        live.process = subprocess.Popen(command, cwd=live.PROJECT, env=env, start_new_session=True,
                                        stdout=log, stderr=subprocess.STDOUT)
        try:
            live.wait_for({"READY live"}, 0, timeout=90)
            time.sleep(2.65)
            sent = exercise(sock, bodies)
        finally:
            live.stop_process()  # source-ended, następnie awaryjne zamknięcie po timeout
    if live.process.returncode != 0:
        live.fail(f"Gamescope/UE zakończył się kodem {live.process.returncode}")
    verify_report(sent)
    verify_images()
    print(f"CAMPAIGN LIVE OK {run}")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"CAMPAIGN LIVE FAIL • {exc}", file=sys.stderr)
        raise SystemExit(1)
