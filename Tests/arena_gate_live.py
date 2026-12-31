#!/usr/bin/env python3
"""Syntetyczny test AR04 L00 bramy areny: warmup, closed, open, reclosed, hidden i closed_repeat w UE5."""
from __future__ import annotations

import argparse
import math
import os
from pathlib import Path
import shutil
import socket
import struct
import subprocess
import sys
import time

from PIL import Image, ImageChops, ImageStat

import guards_live as live
import replay as prologue

PREFIX = struct.Struct("<4sII")
EX01 = struct.Struct("<4sH")
MAP = 0
HANDS_HIDDEN = 1 << 1
GATE_VISIBLE = 1 << 4
GATE_OPEN_LIFT = 184
ROI = (650, 250, 950, 680)
TOP_ARCH = (700, 80, 900, 260)
EXIT_TOP_ARCH = (730, 90, 870, 230)
EYE = (1408.0, -155.0, -345.0)
TARGET = (1408.0, 120.0, -327.0)
EXIT_EYE = (1408.0, 1237.0, -345.0)
EXIT_TARGET = (1408.0, 1512.0, -327.0)
MASK_DIFF_THRESHOLD = 15
MIN_STATE_DELTA = 10.0
MIN_MASK_RATIO = 0.10
MIN_OPEN_MASK_MAE = 20.0
MAX_RELATIVE_MAE = 0.20
MIN_DELTA_NCC = 0.90
MIN_RESTORATION = 0.85
STAGES = (
    ("warmup", HANDS_HIDDEN | GATE_VISIBLE | (0 << 8)),
    ("closed", HANDS_HIDDEN | GATE_VISIBLE | (0 << 8)),
    ("open", HANDS_HIDDEN | GATE_VISIBLE | (GATE_OPEN_LIFT << 8)),
    ("reclosed", HANDS_HIDDEN | GATE_VISIBLE | (0 << 8)),
    ("hidden", HANDS_HIDDEN),
    ("closed_repeat", HANDS_HIDDEN | GATE_VISIBLE | (0 << 8)),
)


def camera(eye: tuple[float, float, float], target: tuple[float, float, float]) -> tuple[float, ...]:
    dx, dy = target[0] - eye[0], target[1] - eye[1]
    dz = target[2] - eye[2]
    yaw = prologue.heading(eye, target)
    pitch = -math.degrees(math.atan2(dz, (dx * dx + dy * dy) ** 0.5))
    return (*eye, pitch, yaw, 0.0)


def body(view: tuple[float, ...], flags: int) -> tuple:
    return (*view, 0.0, 0.0, 0.0, 0, 0, flags)


def packet(
    view: tuple[float, ...],
    flags: int,
    generation: int,
    q: int,
    exit_gate: bool = False,
) -> bytes:
    header_flags = HANDS_HIDDEN if exit_gate else flags
    header = live.HEADER.pack(b"AR03", time.monotonic_ns(), q, *body(view, header_flags))
    raw = PREFIX.pack(b"AR04", MAP, generation) + header + live.AR03_COUNT.pack(0)
    if exit_gate and (flags & GATE_VISIBLE):
        raw += EX01.pack(b"EX01", ((flags >> 8) & 255) * 10)
    return raw


def diff(a: Image.Image, b: Image.Image, box: tuple[int, int, int, int] = ROI) -> float:
    return sum(ImageStat.Stat(ImageChops.difference(a.crop(box), b.crop(box))).mean) / 3


def lum_bytes(image: Image.Image, box: tuple[int, int, int, int] = ROI) -> bytes:
    return image.crop(box).convert("L").tobytes()


def pearson(xs: list[int] | bytes, ys: list[int] | bytes) -> float:
    n = len(xs)
    if n == 0:
        return 0.0
    mx = sum(xs) / n
    my = sum(ys) / n
    num = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    dx = sum((x - mx) ** 2 for x in xs)
    dy = sum((y - my) ** 2 for y in ys)
    den = (dx * dy) ** 0.5
    return num / den if den > 1e-9 else 0.0


def gate_delta_ncc(
    ref_closed: Image.Image,
    ref_open: Image.Image,
    candidate: Image.Image,
    box: tuple[int, int, int, int] = ROI,
) -> float:
    lc = lum_bytes(ref_closed, box)
    lo = lum_bytes(ref_open, box)
    lx = lum_bytes(candidate, box)
    d_ref = [c - o for c, o in zip(lc, lo)]
    d_cand = [x - o for x, o in zip(lx, lo)]
    return pearson(d_ref, d_cand)


def masked_gate_stats(
    ref_closed: Image.Image,
    ref_open: Image.Image,
    candidate: Image.Image,
    box: tuple[int, int, int, int] = ROI,
    threshold: int = MASK_DIFF_THRESHOLD,
) -> tuple[int, float, float]:
    ac = ref_closed.crop(box).tobytes()
    ao = ref_open.crop(box).tobytes()
    ax = candidate.crop(box).tobytes()
    min_sum = threshold * 3
    pixels = 0
    open_err = 0.0
    cand_err = 0.0
    for i in range(0, len(ac), 3):
        dr = abs(ac[i] - ao[i]) + abs(ac[i + 1] - ao[i + 1]) + abs(ac[i + 2] - ao[i + 2])
        if dr >= min_sum:
            pixels += 1
            open_err += dr
            cand_err += abs(ac[i] - ax[i]) + abs(ac[i + 1] - ax[i + 1]) + abs(ac[i + 2] - ax[i + 2])
    if pixels == 0:
        return 0, 0.0, 255.0
    denom = pixels * 3
    return pixels, open_err / denom, cand_err / denom


def verify_closed_state(
    name: str,
    closed: Image.Image,
    opened: Image.Image,
    candidate: Image.Image,
    open_delta: float,
    open_mask_mae: float,
    control_mae: float | None = None,
    control_mask_mae: float | None = None,
) -> tuple[float, float, float, float]:
    mae_c = diff(closed, candidate)
    mae_o = diff(opened, candidate)
    _, _, mask_mae = masked_gate_stats(closed, opened, candidate)
    delta_ncc = gate_delta_ncc(closed, opened, candidate)
    restoration = 1.0 - (mask_mae / open_mask_mae)
    rel_limit = open_delta * MAX_RELATIVE_MAE
    print(
        f"  {name}: closed_mae={mae_c:.2f} (limit<={rel_limit:.2f}) • open_mae={mae_o:.2f} "
        f"• mask_mae={mask_mae:.2f} • restoration={restoration:.3f} • delta_ncc={delta_ncc:.3f}"
    )
    if mae_c > rel_limit:
        live.fail(f"{name}: błąd względem closed przekroczył {MAX_RELATIVE_MAE:.0%} open_delta ({mae_c:.2f} > {rel_limit:.2f})")
    if mae_c >= mae_o * 0.35:
        live.fail(f"{name}: kadr nie jest wyraźnie bliżej closed niż open (closed={mae_c:.2f}, open={mae_o:.2f})")
    if delta_ncc < MIN_DELTA_NCC:
        live.fail(f"{name}: nieodtworzone cechy przestrzenne bramy (delta_ncc={delta_ncc:.3f} < {MIN_DELTA_NCC:.2f})")
    if restoration < MIN_RESTORATION:
        live.fail(f"{name}: niepełne przywrócenie bramy na masce cech (restoration={restoration:.3f} < {MIN_RESTORATION:.2f})")
    if control_mae is not None and control_mask_mae is not None:
        mae_noise_limit = max(1.0, control_mae * 2.0 + 0.5)
        mask_noise_limit = max(2.5, control_mask_mae * 2.0 + 1.0)
        if mae_c > mae_noise_limit:
            live.fail(
                f"{name}: błąd przekroczył poziom szumu kontroli closed_repeat "
                f"({mae_c:.2f} > {mae_noise_limit:.2f}, control={control_mae:.2f})"
            )
        if mask_mae > mask_noise_limit:
            live.fail(
                f"{name}: błąd na masce bramy przekroczył poziom szumu kontroli "
                f"({mask_mae:.2f} > {mask_noise_limit:.2f}, control_mask={control_mask_mae:.2f})"
            )
    return mae_c, mask_mae, restoration, delta_ncc


def verify_images(
    run_dir: Path | None = None,
    top_arch: tuple[int, int, int, int] = TOP_ARCH,
    copy_labels: bool = True,
) -> None:
    target_dir = live.OUT if run_dir is None else run_dir
    shots: dict[str, Image.Image] = {}
    for generation, (label, _) in enumerate(STAGES, 1):
        src = target_dir / f"map-{generation}.png"
        if not live.complete_png(src):
            live.fail(f"Niekompletny PNG: {src.name}")
        if copy_labels:
            dst = target_dir / f"{label}.png"
            shutil.copy2(src, dst)
            img_path = dst
        else:
            img_path = src
        if label == "warmup":
            continue
        with Image.open(img_path) as image:
            if image.size != (1600, 900):
                live.fail(f"Błędny rozmiar {img_path.name}: {image.size}")
            shots[label] = image.convert("RGB")

    closed = shots["closed"]
    opened = shots["open"]
    reclosed = shots["reclosed"]
    hidden = shots["hidden"]
    closed_repeat = shots["closed_repeat"]

    open_delta = diff(closed, opened)
    reclose_delta = diff(opened, reclosed)
    hide_delta = diff(closed, hidden)
    lift_delta = diff(opened, hidden, top_arch)
    print(
        f"Różnica RGB ROI {ROI} /255 • closed→open {open_delta:.2f} • open→reclosed {reclose_delta:.2f} "
        f"• closed→hidden {hide_delta:.2f} • TOP_ARCH {top_arch} open→hidden {lift_delta:.2f}"
    )
    if open_delta < MIN_STATE_DELTA:
        live.fail(f"Otwarcie bramy zbyt słabo zmieniło ROI (closed→open): {open_delta:.2f} < {MIN_STATE_DELTA:.2f}")
    if reclose_delta < MIN_STATE_DELTA or reclose_delta < open_delta * 0.70:
        live.fail(
            f"Ponowne zamknięcie bramy zbyt słabo zmieniło ROI (open→reclosed): "
            f"{reclose_delta:.2f} (open_delta={open_delta:.2f})"
        )
    if hide_delta < MIN_STATE_DELTA:
        live.fail(f"Ukrycie bramy zbyt słabo zmieniło ROI (closed→hidden): {hide_delta:.2f} < {MIN_STATE_DELTA:.2f}")
    if lift_delta < MIN_STATE_DELTA:
        live.fail(f"Brak podniesionej bramy w górnym łuku (open→hidden TOP_ARCH): {lift_delta:.2f} < {MIN_STATE_DELTA:.2f}")

    roi_pixels = (ROI[2] - ROI[0]) * (ROI[3] - ROI[1])
    mask_pixels, open_mask_mae, _ = masked_gate_stats(closed, opened, opened)
    mask_ratio = mask_pixels / roi_pixels
    print(f"Maska cech bramy (diff>={MASK_DIFF_THRESHOLD}): {mask_pixels} px ({mask_ratio:.1%} ROI) • open_mask_mae={open_mask_mae:.2f}")
    if mask_ratio < MIN_MASK_RATIO:
        live.fail(f"Maska cech bramy zbyt mała: {mask_ratio:.1%} < {MIN_MASK_RATIO:.1%}")
    if open_mask_mae < MIN_OPEN_MASK_MAE:
        live.fail(f"Kontrast otwarcia na masce cech bramy zbyt mały: {open_mask_mae:.2f} < {MIN_OPEN_MASK_MAE:.2f}")

    control_mae, control_mask_mae, _, _ = verify_closed_state(
        "closed_repeat", closed, opened, closed_repeat, open_delta, open_mask_mae
    )
    verify_closed_state(
        "reclosed", closed, opened, reclosed, open_delta, open_mask_mae,
        control_mae=control_mae, control_mask_mae=control_mask_mae,
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Syntetyczny test AR04/EX01 L00 bramy areny/wyjścia.")
    parser.add_argument("--exit-gate", action="store_true", help="Użyj kamery, TOP_ARCH i rozszerzenia EX01 dla bramy wyjścia.")
    parser.add_argument(
        "--verify-existing",
        type=Path,
        default=None,
        help="Zweryfikuj istniejący katalog run na CPU z map-1..6.png bez modyfikowania plików.",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    exit_gate = args.exit_gate
    eye = EXIT_EYE if exit_gate else EYE
    target = EXIT_TARGET if exit_gate else TARGET
    top_arch = EXIT_TOP_ARCH if exit_gate else TOP_ARCH
    ok_label = "EXIT GATE" if exit_gate else "ARENA GATE"

    if args.verify_existing is not None:
        run_dir = args.verify_existing.resolve()
        if not run_dir.is_dir():
            live.fail(f"Brak katalogu run: {args.verify_existing}")
        verify_images(run_dir, top_arch=top_arch, copy_labels=False)
        print(f"{ok_label} VERIFY OK {run_dir.name}")
        return

    view = camera(eye, target)
    prefix = "exit_gate_" if exit_gate else "arena_gate_"
    run = live.RUN.replace("guards_", prefix, 1)
    live.OUT = live.PROJECT / "Runs" / run
    live.OUT.parent.mkdir(exist_ok=True)
    env = dict(os.environ, RB_PLAY="1", RB_VERIFY="1", RB_CAMPAIGN="1", RB_RUN=run)
    command = [
        "gamescope", "--backend", "headless", "-w", "1600", "-h", "900",
        "-W", "1600", "-H", "900", "-r", "60", "--", "env", "-u", "WAYLAND_DISPLAY",
        "SDL_VIDEODRIVER=x11", "./ashen", "play-render",
    ]
    desc = "AR04/EX01 • L00 brama wyjścia" if exit_gate else "AR04 • L00 brama areny"
    print(f"{desc} • Runs/{run}", flush=True)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock, \
            (live.OUT.parent / f"{run}-gamescope.log").open("wb") as log:
        live.process = subprocess.Popen(
            command, cwd=live.PROJECT, env=env, start_new_session=True,
            stdout=log, stderr=subprocess.STDOUT,
        )
        try:
            live.wait_for({"READY live"}, 0, timeout=90)
            time.sleep(2.65)
            expected_maps: list[str] = []
            for generation, (label, flags) in enumerate(STAGES, 1):
                expected_maps.append(f"AR04 map=L00 generation={generation}")
                path = live.OUT / f"map-{generation}.png"
                deadline, q = time.monotonic() + live.TIMEOUT, generation
                while time.monotonic() < deadline:
                    if live.process.poll() is not None:
                        live.fail(f"UE zakończył się przed {path.name} ({label})")
                    q += 4
                    live.send(sock, packet(view, flags, generation, q, exit_gate=exit_gate))
                    time.sleep(0.05)
                    lines = live.report_lines()
                    observed = [line for line in lines if line.startswith("AR04 map=")]
                    if observed == expected_maps and live.complete_png(path):
                        break
                    if observed != expected_maps[:len(observed)]:
                        live.fail(f"Nieoczekiwane przejście ({label}): {observed}")
                else:
                    live.fail(f"Brak generacji {generation} ({label}) lub kadru; raport {live.report_lines()[-12:]}")
        finally:
            live.stop_process()
    ended = [line for line in live.report_lines() if line.startswith("SOURCE_ENDED ")]
    if len(ended) != 1:
        live.fail(f"Oczekiwano jednego SOURCE_ENDED, znaleziono {ended}")
    if live.process is None or live.process.returncode != 0:
        code = None if live.process is None else live.process.returncode
        live.fail(f"Gamescope/UE zakończył się kodem {code}")
    verify_images(live.OUT, top_arch=top_arch, copy_labels=True)
    print(f"{ok_label} LIVE OK {run}")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"ARENA GATE LIVE FAIL • {exc}", file=sys.stderr)
        raise SystemExit(1)
