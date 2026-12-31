#!/usr/bin/env python3
"""Integracyjny test odbiornika NPC AR03 przez localhost UDP (bez Source)."""
from __future__ import annotations

import os
import signal
import socket
import struct
import subprocess
import sys
import time
import uuid
import zlib
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
RUN = f"guards_{time.strftime('%Y%m%d_%H%M%S')}_{os.getpid()}_{uuid.uuid4().hex[:8]}"
OUT = PROJECT / "Runs" / RUN
HEADER = struct.Struct("<4sQI9f3i")
RECORD = struct.Struct("<ii3fi")
AR03_COUNT = struct.Struct("<I")
UDP = ("127.0.0.1", 28019)
TIMEOUT = 35.0
PNG_TIMEOUT = 20.0


def fail(message: str) -> None:
    raise RuntimeError(message)


def report_lines() -> list[str]:
    try:
        return (OUT / "report").read_text(errors="replace").splitlines()
    except FileNotFoundError:
        return []


def wait_for(expected: set[str], start: int, timeout: float = TIMEOUT) -> tuple[list[str], int]:
    """Wait for exact full lines emitted after this stage began."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        lines = report_lines()
        current = lines[start:]
        if expected.issubset(set(current)):
            return current, len(lines)
        if process is not None and process.poll() is not None:
            fail(f"UE zakończył się ({process.returncode}) przed zdarzeniami: {sorted(expected)}")
        time.sleep(0.05)
    fail(f"Timeout oczekując na {sorted(expected)}; ostatni raport:\n" + "\n".join(report_lines()[-40:]))


def wait_for_serial_change(start: int, npc_id: int, old_serial: int,
                           new_serial: int, timeout: float = TIMEOUT) -> tuple[list[str], int]:
    """Wait for the removal and allocation identity lines, in either order."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        lines = report_lines()
        stage = lines[start:]
        changes = parse_stage_identities(stage)
        old = [x for x in changes if x[1:] == (npc_id, old_serial, True)]
        new = [x for x in changes if x[1:] == (npc_id, new_serial, False)]
        if len(old) == 1 and len(new) == 1:
            return stage, len(lines)
        if process is not None and process.poll() is not None:
            fail(f"UE zakończył się ({process.returncode}) przed wymianą serialu NPC {npc_id}")
        time.sleep(0.05)
    fail(f"Timeout oczekując na wymianę serialu NPC {npc_id}; ostatni raport:\n" +
         "\n".join(report_lines()[-40:]))


def identity(slot: int, npc_id: int, serial: int, removed: bool = False) -> str:
    suffix = " removed" if removed else ""
    return f"AR03 identity slot={slot} id={npc_id} serial={serial}{suffix}"


def parse_identity(line: str) -> tuple[int, int, int, bool] | None:
    parts = line.split()
    if len(parts) not in (5, 6) or parts[:2] != ["AR03", "identity"]:
        return None
    try:
        slot = int(parts[2].removeprefix("slot="))
        npc_id = int(parts[3].removeprefix("id="))
        serial = int(parts[4].removeprefix("serial="))
    except ValueError:
        return None
    if not (parts[2].startswith("slot=") and parts[3].startswith("id=") and
            parts[4].startswith("serial=") and (len(parts) == 5 or parts[5] == "removed")):
        return None
    return slot, npc_id, serial, len(parts) == 6


def parse_stage_identities(lines: list[str]) -> list[tuple[int, int, int, bool]]:
    return [parsed for line in lines if (parsed := parse_identity(line)) is not None]


def records(items: list[tuple[int, int]], pose: int) -> list[bytes]:
    # Pozycje skupione przy strażniku z q=388, przesunięte wzdłuż X.
    return [RECORD.pack(npc_id, serial, 1409.0 + i * 44.0, 407.74, -406.89, pose)
            for i, (npc_id, serial) in enumerate(items)]


def ar03(header: bytes, items: list[tuple[int, int]], pose: int) -> bytes:
    h = bytearray(header)
    h[:4] = b"AR03"
    payload = records(items, pose)
    return bytes(h) + AR03_COUNT.pack(len(payload)) + b"".join(payload)


def send(sock: socket.socket, packet: bytes) -> None:
    sock.sendto(packet, UDP)


def assert_quiet(sock: socket.socket, packet: bytes, label: str) -> None:
    before = report_lines()
    send(sock, packet)
    time.sleep(0.7)
    after = report_lines()
    if after != before:
        fail(f"Niepoprawny pakiet ({label}) zmienił report:\n" + "\n".join(after[len(before):]))


def complete_png(path: Path) -> bool:
    try:
        data = path.read_bytes()
    except (FileNotFoundError, OSError):
        return False
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        return False
    pos = 8
    while pos + 12 <= len(data):
        size = struct.unpack_from(">I", data, pos)[0]
        end = pos + 12 + size
        if end > len(data):
            return False
        kind = data[pos + 4:pos + 8]
        payload = data[pos + 8:pos + 8 + size]
        crc = struct.unpack_from(">I", data, pos + 8 + size)[0]
        if zlib.crc32(kind + payload) & 0xFFFFFFFF != crc:
            return False
        pos = end
        if kind == b"IEND":
            return size == 0 and pos == len(data)
    return False


def wait_for_png(path: Path) -> None:
    deadline = time.monotonic() + PNG_TIMEOUT
    while time.monotonic() < deadline:
        if complete_png(path):
            return
        if process is not None and process.poll() is not None:
            fail(f"UE zakończył się ({process.returncode}) przed kompletnym {path.name}")
        time.sleep(0.1)
    fail(f"Timeout oczekując na kompletny PNG (IEND i CRC): {path}")


def stop_process() -> None:
    if process is None:
        return
    try:
        (OUT / "source-ended").touch(exist_ok=True)
    except OSError:
        pass
    if process.poll() is None:
        try:
            process.wait(timeout=8)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(process.pid, signal.SIGTERM)
                process.wait(timeout=4)
            except (ProcessLookupError, subprocess.TimeoutExpired):
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                process.wait(timeout=2)


def main() -> int:
    global process
    process = None
    env = os.environ.copy()
    env.update(RB_PLAY="1", RB_VERIFY="1", RB_RUN=RUN)
    command = ["gamescope", "--backend", "headless", "-w", "1600", "-h", "900",
               "-W", "1600", "-H", "900", "-r", "60", "--",
               "env", "-u", "WAYLAND_DISPLAY", "SDL_VIDEODRIVER=x11",
               "./ashen", "play-render"]
    (PROJECT / "Runs").mkdir(exist_ok=True)
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.settimeout(1)
    log = None
    try:
        log = (PROJECT / "Runs" / f"{RUN}-gamescope.log").open("wb")
        process = subprocess.Popen(command, cwd=PROJECT, env=env,
                                   start_new_session=True, stdout=log, stderr=subprocess.STDOUT)
        _, cursor = wait_for({"READY live"}, 0)

        data = (PROJECT / "Private" / "loop.bin").read_bytes()
        if len(data) % HEADER.size:
            fail("Private/loop.bin ma niepoprawny rozmiar")
        base = next((data[i:i + HEADER.size] for i in range(0, len(data), HEADER.size)
                     if HEADER.unpack_from(data, i)[2] == 388), None)
        if base is None:
            fail("Brak próbki q=388 w Private/loop.bin")
        values = HEADER.unpack(base)
        pose = values[-2]
        if pose < 0:
            fail(f"Nieprawidłowa poza strażnika w q=388: {pose}")
        # C++ ustawia Start=Now()+2,5 s; obraz powstaje dopiero 0,5 s później.
        time.sleep(2.65)
        send(sock, ar03(base, [(10, 1), (11, 1)], pose))
        stage, cursor = wait_for({"AR03 count=2"}, cursor)
        allocated = [x for x in parse_stage_identities(stage) if not x[3]]
        slots = {(npc_id, serial): slot for slot, npc_id, serial, _ in allocated}
        if set(slots) != {(10, 1), (11, 1)} or len(set(slots.values())) != 2:
            fail(f"Niepoprawne przydziały pierwszej sceny AR03: {allocated}")
        wait_for_png(OUT / "playing.png")

        # Permutacja wejścia nie może przestawiać zachowanych tożsamości.
        before = report_lines()
        send(sock, ar03(base, [(11, 1), (10, 1)], pose))
        time.sleep(0.7)
        if report_lines() != before:
            fail("Permutacja AR03 zmieniła sloty lub wygenerowała zdarzenia")

        # Usunięcie jednego ID pozostawia drugie w jego slocie.
        start = len(report_lines())
        send(sock, ar03(base, [(11, 1)], pose))
        stage, cursor = wait_for({identity(slots[(10, 1)], 10, 1, True), "AR03 count=1"}, start)
        if parse_stage_identities(stage) != [(slots[(10, 1)], 10, 1, True)]:
            fail(f"Nieoczekiwane zmiany przy usuwaniu NPC: {stage}")

        # Zmiana serialu może użyć tego samego slotu albo innego wolnego.
        start = len(report_lines())
        send(sock, ar03(base, [(11, 2)], pose))
        # Count jest emitowany wyłącznie po zmianie liczebności puli.
        # Nowy slot jest nieznany z góry, więc czekamy na obie identity niezależnie od kolejności.
        stage, cursor = wait_for_serial_change(start, 11, 1, 2)
        changes = parse_stage_identities(stage)
        old = [x for x in changes if x[1:] == (11, 1, True)]
        new = [x for x in changes if x[1:] == (11, 2, False)]
        if len(old) != 1 or len(new) != 1 or len(changes) != 2:
            fail(f"Niepoprawna wymiana serialu NPC: {changes}")
        if any(line.startswith("AR03 count=") for line in stage):
            fail(f"Nieoczekiwane count podczas zmiany serialu: {stage}")

        start = len(report_lines())
        send(sock, ar03(base, [], pose))
        stage, cursor = wait_for({identity(new[0][0], 11, 2, True), "AR03 count=0"}, start)
        if parse_stage_identities(stage) != [(new[0][0], 11, 2, True)]:
            fail(f"Nieoczekiwane zmiany przy opróżnianiu puli: {stage}")

        full = [(i, 1) for i in range(10, 18)]
        start = len(report_lines())
        send(sock, ar03(base, full, pose))
        stage, cursor = wait_for({"AR03 count=8"}, start)
        full_allocs = [x for x in parse_stage_identities(stage) if not x[3]]
        full_slots = {npc_id: slot for slot, npc_id, serial, _ in full_allocs if serial == 1}
        if set(full_slots) != set(range(10, 18)) or len(set(full_slots.values())) != 8:
            fail(f"Tożsamości pełnej puli nie mają osobnych slotów: {full_allocs}")
        if len(full_allocs) != 8:
            fail(f"Nieoczekiwane zdarzenia przy napełnianiu puli: {stage}")

        # Przy pełnej puli wymienia się wyłącznie 17 na 18 w tym samym slocie.
        updated = [(18, 1), *[(i, 1) for i in range(10, 17)]]
        start = len(report_lines())
        send(sock, ar03(base, updated, pose))
        stage, cursor = wait_for({identity(full_slots[17], 17, 1, True),
                                 identity(full_slots[17], 18, 1)}, start)
        changes = parse_stage_identities(stage)
        required = [(full_slots[17], 17, 1, True), (full_slots[17], 18, 1, False)]
        if changes != required:
            fail(f"Wymiana pełnej puli zmieniła inne sloty/tożsamości: {changes}; oczekiwano {required}")
        if any(line.startswith("AR03 count=") for line in stage):
            fail(f"count zmienił się mimo niezmienionej liczby NPC: {stage}")
        current = {npc_id: slot for slot, npc_id, serial, removed in full_allocs
                   if not removed and npc_id != 17}
        current[18] = full_slots[17]
        if set(current) != set(range(10, 17)) | {18} or any(
                current[npc_id] != full_slots[npc_id] for npc_id in range(10, 17)):
            fail(f"Zachowane sloty zmieniły przypisania: {current}")

        # Zbyt krótki/długi payload i powtórzone ID muszą zostać odrzucone.
        assert_quiet(sock, ar03(base, [(18, 1)], pose)[:-1], "zła długość -1")
        assert_quiet(sock, ar03(base, [(18, 1)], pose) + b"\0", "zła długość +1")
        assert_quiet(sock, ar03(base, [(20, 1), (20, 2)], pose), "powtórzone ID")

        # Prawidłowy AR02 z q=388 przywraca strażnika nagłówka i flagę widoczności.
        start = len(report_lines())
        send(sock, base)
        wait_for({"AR02 count=1"}, start)
    finally:
        stop_process()
        if log is not None:
            log.close()
        sock.close()

    final_lines = report_lines()
    ended = [line for line in final_lines if line.startswith("SOURCE_ENDED ")]
    if len(ended) != 1:
        fail(f"Oczekiwano jednego SOURCE_ENDED, znaleziono {ended}; gamescope log: Runs/{RUN}-gamescope.log")
    fields = dict(part.split("=", 1) for part in ended[0].split()[1:] if "=" in part)
    try:
        received, applied, backbuffers = (int(fields[name]) for name in ("received", "applied", "backbuffers"))
    except (KeyError, ValueError):
        fail(f"Niepoprawne podsumowanie SOURCE_ENDED: {ended[0]}")
    if received <= 0 or applied <= 0 or backbuffers <= 0:
        fail(f"SOURCE_ENDED ma niepoprawne liczniki: {ended[0]}")
    if process is None or process.returncode != 0:
        code = None if process is None else process.returncode
        fail(f"Gamescope/UE zakończył się kodem {code}; log: Runs/{RUN}-gamescope.log")
    print(f"GUARDS LIVE OK {RUN}")
    return 0


process: subprocess.Popen | None = None
if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"GUARDS LIVE FAIL: {exc}", file=sys.stderr)
        raise SystemExit(1)
