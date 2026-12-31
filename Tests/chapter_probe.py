"""Capture a short, isolated r96chapter session and check W movement."""
import argparse
import csv
import socket
import statistics
import struct
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'Bridge'))
from channel import rb

IN = struct.Struct('<4sIii')
HEADER = struct.Struct('<4sI9fI')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('run', type=Path)
    ap.add_argument('--seconds', type=float, default=65)
    args = ap.parse_args()
    run = args.run.resolve()
    commands = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    commands.bind(('127.0.0.1', 28019))
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind(('127.0.0.1', 28021))
    sock.settimeout(.12)
    started = time.monotonic()
    phase = 'wait'
    phase_at = started
    rows = []
    last_q = None
    try:
        with (run / 'movement.csv').open('w', newline='') as f:
            out = csv.writer(f)
            out.writerow(('time_s', 'q', 'phase', 'x', 'y', 'z', 'pitch', 'yaw', 'roll'))
            while time.monotonic() - started < args.seconds:
                now = time.monotonic()
                elapsed = now - started
                bits = 1 if phase == 'W' else 0
                commands.sendto(IN.pack(b'IN01', bits, 0, 0), ('127.0.0.1', 28020))
                try:
                    packet, _ = sock.recvfrom(1024)
                except TimeoutError:
                    continue
                if len(packet) != HEADER.size or packet[:4] != b'CP01':
                    continue
                values = HEADER.unpack_from(packet)
                q = values[1]
                if q == last_q:
                    continue
                last_q = q
                if phase == 'wait':
                    phase, phase_at = 'start', now
                elif phase == 'start' and now - phase_at >= 2.0:
                    phase, phase_at = 'W', now
                elif phase == 'W' and now - phase_at >= 2.2:
                    phase, phase_at = 'release', now
                elif phase == 'release' and now - phase_at >= 1.0:
                    phase, phase_at = 'done', now
                player = values[2:5]
                camera = values[5:8]
                angle = values[8:11]
                has_camera = values[11]
                pose = (*player, *angle)
                rows.append((elapsed, q, phase, *pose))
                out.writerow((f'{elapsed:.4f}', q, phase, *(f'{x:.4f}' for x in pose)))
                if len(rows) == 1:
                    print(f'RB01 first q={q} player={tuple(round(x, 2) for x in player)} camera_getpos={bool(has_camera)}', flush=True)
        if not rows:
            raise RuntimeError('brak próbek Source/getpos z L01_A')
        startup = [r for r in rows if r[2] == 'start']
        moving = [r for r in rows if r[2] == 'W']
        released = [r for r in rows if r[2] == 'release']
        if not startup or not moving:
            raise RuntimeError(f'za mało próbek do oceny startu/W: start={len(startup)}, W={len(moving)}')
        center = tuple(statistics.median(r[i] for r in startup) for i in (3, 4, 5))
        spread = max((sum((r[i] - center[i - 3]) ** 2 for i in (3, 4, 5)) ** .5 for r in startup), default=0)
        w_start = tuple(statistics.median(r[i] for r in moving[:3]) for i in (3, 4, 5))
        w_end = tuple(statistics.median(r[i] for r in moving[-3:]) for i in (3, 4, 5))
        delta = tuple(w_end[i] - w_start[i] for i in range(3))
        distance = sum(x*x for x in delta) ** .5
        stability = 'ocena wstępna' if len(startup) < 6 else 'stabilność zmierzona'
        print(f'START samples={len(startup)} median={tuple(round(x, 2) for x in center)} spread={spread:.2f} Source units ({stability})')
        print(f'W samples={len(moving)} delta={tuple(round(x, 2) for x in delta)} distance={distance:.2f} Source units')
        if released:
            print(f'RELEASE samples={len(released)}')
        maps_path = run / 'map.csv'
        map_rows = list(csv.reader(maps_path.open())) if maps_path.exists() else []
        counts = {}
        for row in map_rows:
            if len(row) == 2:
                counts[row[1]] = counts.get(row[1], 0) + 1
        print('MAP samples=' + ', '.join(f'{name}:{count}' for name, count in sorted(counts.items())))
        if not counts.get('L01_A'):
            raise RuntimeError('brak potwierdzenia L01_A w śladzie mapy')
        if distance < 1:
            raise RuntimeError(f'W bez reakcji mierzalnej: {distance:.2f} Source unit, próg 1')
        if len(startup) < 6:
            raise RuntimeError(f'za mało próbek początkowych do potwierdzenia stabilności: {len(startup)}')
        if spread > 4:
            print('UWAGA: pozycja startowa miała zauważalny dryf')
    finally:
        sock.close()
        commands.close()
        (run / 'stop-input').touch()


if __name__ == '__main__':
    main()
