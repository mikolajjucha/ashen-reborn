#!/usr/bin/env python3
"""move.bin (Bridge/move_wire.h, MVS1) -> short report and CSV.

  python3 Tools/move_log.py <move.bin or session directory> [--csv out.csv]
  python3 Tools/move_log.py --selftest

One row is one sample: the commands Source ran in one server tick (normally a pair
every other tick), the state before the first and after the last of them.
"""
import argparse
import collections
import csv
import math
import os
from pathlib import Path
import struct
import sys

HEADER = struct.Struct("<4s3I")
BODY = struct.Struct("<12f5f5I")
INPUT = struct.Struct("<3I6f")
HEAD = struct.Struct("<4s11I2f2I2f2ff2i4I6f")  # up to `before`
TAIL = struct.Struct("<2I")
MAX_INPUTS = 4
SIZE = HEAD.size + 2 * BODY.size + MAX_INPUTS * INPUT.size + TAIL.size
assert (HEAD.size, BODY.size, INPUT.size, SIZE) == (132, 88, 36, 460)

HEAD_NAMES = """tag size run generation map seq ms count command tick serial flags time dt old_buttons
inputs limit client_limit gravity lagged step_size move parallel reason mode jumps ack
result_x result_y result_z result_vx result_vy result_vz""".split()
BODY_NAMES = """x y z vx vy vz base_x base_y base_z eye_x eye_y eye_z friction fall duck_ms duck_jump_ms jump_ms
flags duck ground move_type water""".split()
INPUT_NAMES = "command tick buttons forward side up pitch yaw roll".split()
REASONS = ("NotAlive UnknownState BadMoveType InWater Held FrozenPlayer MovingGround Pushed Teleported Gap "
           "Paused NoData Disabled Lost Refused Mismatch").split()
EXACT, RESULT, DISPLACED = 1, 2, 0x40
ON_GROUND = 1

Step = collections.namedtuple("Step", HEAD_NAMES + ["before", "after", "input", "cycles", "clock"])
Body = collections.namedtuple("Body", BODY_NAMES)
Input = collections.namedtuple("Input", INPUT_NAMES)


def read(path):
    """All complete samples. A torn last record (killed session) is dropped."""
    data = Path(path).read_bytes()
    if len(data) < HEADER.size:
        raise ValueError(f"{path}: plik pusty")
    tag, size, step, run = HEADER.unpack_from(data)
    if tag != b"MVL1" or size != HEADER.size or step != SIZE:
        raise ValueError(f"{path}: to nie jest move.bin w tym układzie ({tag!r}, {step} B)")
    steps = []
    for offset in range(size, len(data) - step + 1, step):
        head = HEAD.unpack_from(data, offset)
        if head[0] != b"MVS1" or head[1] != step:
            raise ValueError(f"{path}: uszkodzony rekord, bajt {offset}")
        at = offset + HEAD.size
        before = Body._make(BODY.unpack_from(data, at))
        after = Body._make(BODY.unpack_from(data, at + BODY.size))
        at += 2 * BODY.size
        count = min(head[HEAD_NAMES.index("inputs")], MAX_INPUTS)
        rows = tuple(Input._make(INPUT.unpack_from(data, at + i * INPUT.size)) for i in range(count))
        steps.append(Step(*head, before, after, rows, *TAIL.unpack_from(data, at + MAX_INPUTS * INPUT.size)))
    return steps


def reasons(mask):
    names = [name for i, name in enumerate(REASONS) if mask >> i & 1]
    rest = mask >> len(REASONS)
    return "+".join(names + ([f"0x{rest << len(REASONS):x}"] if rest else [])) or "ok"


def comparable(s):
    """A sample that the shadow step may be judged by."""
    return bool(s.count and s.inputs == s.count and not s.reason and s.flags & RESULT and not s.flags & DISPLACED)


def write_csv(steps, path):
    skip = {"tag", "size"}
    names = [n for n in HEAD_NAMES if n not in skip]
    with open(path, "w", newline="", encoding="utf-8") as out:
        w = csv.writer(out)
        w.writerow(names + ["why", "comparable"] + [f"before_{n}" for n in BODY_NAMES] + [f"after_{n}" for n in BODY_NAMES]
                   + [f"in{i}_{n}" for i in range(MAX_INPUTS) for n in INPUT_NAMES])
        for s in steps:
            row = [getattr(s, n) for n in names] + [reasons(s.reason), int(comparable(s)), *s.before, *s.after]
            for i in s.input:
                row += i
            w.writerow(row)


def quantile(values, q):
    values = sorted(values)
    return values[min(len(values) - 1, int(q * len(values)))] if values else math.nan


def cost(steps):
    """Milliseconds per sample; the cycle counter is calibrated against `ms`."""
    a, b = steps[0], steps[-1]
    ms = (b.ms - a.ms) & 0xffffffff
    ticks = sum((y.clock - x.clock) & 0xffffffff for x, y in zip(steps, steps[1:]))
    if ms < 1000 or not ticks:
        return []
    per_ms = ticks * 1024 / ms
    return [s.cycles / per_ms for s in steps[1:]]


OBJECT_HEAD = struct.Struct("<4s7I4f")
OBJECT = struct.Struct("<5I12f")


def read_objects(path):
    """MVO1 sidecar. Link to move.bin by sequence, never by file offset."""
    with open(path, "rb") as f:
        while True:
            data = f.read(OBJECT_HEAD.size)
            if len(data) < OBJECT_HEAD.size:
                return
            tag, seq, n, flags, count, send, sample, observer, *accel = OBJECT_HEAD.unpack(data)
            if tag != b"MVO1" or n > 96 or count > MAX_INPUTS or flags & ~15:
                raise ValueError(f"{path}: błędny MVO1, seq {seq}")
            rows = f.read(n * OBJECT.size)
            if len(rows) < n * OBJECT.size:
                return
            yield seq, flags, accel[:count], send, sample, observer, list(OBJECT.iter_unpack(rows))


def object_report(path, steps):
    data = {s.seq: s for s in steps}
    observed = exact = measured = scans = partial = npcs = matched = 0
    send, sample, callback = [], [], []
    for seq, flags, accel, tx, read_cycles, observer, rows in read_objects(path):
        step = data.get(seq)
        if not step:
            continue
        matched += 1
        observed += bool(flags & 1)
        scans += bool(flags & 2)
        partial += bool(flags & 4)
        npcs += sum(bool(r[4] & 2) for r in rows)
        if comparable(step):
            exact += bool(step.flags & EXACT)
            measured += bool(flags & 8 and len(accel) == step.count)
        if observer and step.count:
            callback.append(observer)
        if tx and read_cycles:
            send.append(tx)
            sample.append(read_cycles)
    eligible = sum(comparable(s) for s in steps)
    yield (f"MVO1 rekordy={matched} obserwator={observed} skany={scans} niepełne={partial} "
           f"bryły_npc={npcs} ExactBefore={exact}/{eligible} accel={measured}/{eligible}")
    ms = (steps[-1].ms - steps[0].ms) & 0xffffffff if steps else 0
    ticks = sum((y.clock - x.clock) & 0xffffffff for x, y in zip(steps, steps[1:]))
    if ms >= 1000 and ticks and send:
        scale = ms / (ticks * 1024)
        for label, series in (("odczyt wysłanej próbki", sample), ("wysyłka UDP", send),
                              ("obserwacja przed ruchem", callback)):
            if not series:
                continue
            yield f"MVO1 {label} p50={quantile(series,.5)*scale:.4f} p99={quantile(series,.99)*scale:.4f} max={max(series)*scale:.4f} ms"


def report(steps):
    out = []
    if not steps:
        return ["brak próbek"]
    ms = (steps[-1].ms - steps[0].ms) & 0xffffffff
    runs = [s for s in steps if s.count]
    lost = sum(max(0, ((b.seq - a.seq) & 0xffffffff) - 1) for a, b in zip(steps, steps[1:]) if a.run == b.run)
    out.append(f"próbek {len(steps)}, czas {ms / 1000:.1f} s, zgubionych w drodze {lost}")
    out.append("mapy (wiersz maps.h/generacja): " + ", ".join(
        f"{m}/{g}: {n}" for (m, g), n in sorted(collections.Counter((s.map, s.generation) for s in steps).items())))
    out.append("poleceń w próbce: " + ", ".join(f"{k}: {n}" for k, n in sorted(collections.Counter(s.count for s in steps).items())))
    good = [s for s in runs if comparable(s)]
    out.append(f"nadaje się do porównania z UE: {len(good)} z {len(runs)} ({100 * len(good) / max(1, len(runs)):.1f}%)")
    out.append("powody: " + ", ".join(f"{reasons(k)}: {n}" for k, n in collections.Counter(s.reason for s in runs).most_common(12)))
    unknown = collections.Counter((s.move, s.parallel) for s in runs if s.reason & 2)
    if unknown:
        out.append("stany spoza listy (główny/równoległy): " + ", ".join(f"{a}/{b}: {n}" for (a, b), n in unknown.most_common(12)))
    led = sum(s.mode == 1 for s in runs)
    if led or any(s.reason & 0xe000 for s in steps):
        out.append(f"prowadziło UE: {led} próbek")
    # Two checks that the numbers mean what they say: gravity in free flight, speed limit on the ground.
    fall = [(s.after.vz - s.before.vz) / (s.dt * s.count * (s.lagged or 1)) for s in good
            if not (s.before.flags | s.after.flags) & ON_GROUND and s.before.ground == s.after.ground == 0xffffffff
            and all(not i.buttons & 2 for i in s.input)]
    if fall:
        out.append(f"przyspieszenie w locie: mediana {quantile(fall, .5):.1f} j./s² (oczekiwane -600), próbek {len(fall)}")
    speed = [math.hypot(s.after.vx, s.after.vy) for s in good if s.after.flags & ON_GROUND]
    if speed:
        out.append(f"prędkość na ziemi: mediana {quantile(speed, .5):.1f}, p99 {quantile(speed, .99):.1f}, limit do {max(s.limit for s in good):.0f} j./s")
    values = cost(steps)
    if values:
        out.append(f"koszt odczytu: mediana {quantile(values, .5):.4f} ms, p99 {quantile(values, .99):.4f} ms, najgorszy {max(values):.3f} ms (cel < 0,05)")
    moved = [s for s in steps if s.reason & 0x100]
    for s in moved[:8]:
        out.append(f"przeskok: seq {s.seq}, mapa {s.map}, z ({s.before.x:.0f}, {s.before.y:.0f}, {s.before.z:.0f}) "
                   f"do ({s.after.x:.0f}, {s.after.y:.0f}, {s.after.z:.0f}), stan {s.move}/{s.parallel}")
    if len(moved) > 8:
        out.append(f"… i {len(moved) - 8} dalszych przeskoków")
    return out


def synthetic(count=200):
    """A jump and a walk: pairs of commands, 600 units/s² in the air."""
    rows = [HEADER.pack(b"MVL1", 16, SIZE, 9)]
    x = z = 0.0
    vz = 160.0
    for i in range(count):
        flying = i < 15
        def body(px, pz, v):
            return BODY.pack(px, 0, pz, 100, 0, v, 0, 0, 0, 0, 0, 61.065, 1, 0, 0, 0, 0,
                             0 if flying else ON_GROUND, 0, 0xffffffff if flying else 0, 2, 0)
        before = body(x, z, vz)
        for _ in range(2):
            x += 1.5
            if flying:
                z += (vz - 4.5) * .015
                vz -= 9
            else:
                z = vz = 0.0
        command = 10 + 2 * i
        rows.append(HEAD.pack(b"MVS1", SIZE, 9, 1, 0, i + 1, 1000 + 30 * i, 2, command, command, 3, RESULT | 0x20,
                              i * .03, .015, 8, 2, 100, 100, 0, 1, 18, 0, 0, 0, 0, 0, 0, x, 0, z, 100, 0, vz)
                    + before + body(x, z, vz)
                    + b"".join(INPUT.pack(command - 1 + k, 1, 8, 100, 0, 0, 0, 90, 0) for k in range(2))
                    + bytes(2 * INPUT.size) + TAIL.pack(40000, i * 30 * 4000000 // 1024 & 0xffffffff))
    return b"".join(rows)


def selftest():
    import tempfile
    with tempfile.TemporaryDirectory(dir=os.getenv("TMPDIR")) as directory:
        path = Path(directory) / "move.bin"
        path.write_bytes(synthetic() + b"torn")
        steps = read(path)
        assert len(steps) == 200 and all(comparable(s) for s in steps)
        assert steps[3].input[1].command == steps[3].command and steps[3].input[0].yaw == 90
        text = "\n".join(report(steps))
        assert "200 z 200" in text and "mediana -600.0" in text and "zgubionych w drodze 0" in text, text
        assert "mediana 0.0100 ms" in text, text
        write_csv(steps, path.with_suffix(".csv"))
        with open(path.with_suffix(".csv"), encoding="utf-8") as rows:
            table = list(csv.DictReader(rows))
        assert len(table) == 200 and float(table[5]["after_x"]) == steps[5].after.x and table[5]["why"] == "ok"
        assert reasons(0x102) == "UnknownState+Teleported"
        # Writer of record.py: real localhost datagrams, foreign packets ignored, size limit kept.
        import socket
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "Bridge"))
        import threading
        import move_record
        assert move_record.STEP == SIZE
        receiver = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        receiver.bind(("127.0.0.1", 0))
        address = receiver.getsockname()
        copy = Path(directory) / "copy.bin"
        thread = threading.Thread(target=move_record.write, args=(receiver, copy, 16 + 50 * SIZE))
        thread.start()
        data = synthetic()
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sender:
            sender.sendto(b"noise", address)
            for i in range(60):
                sender.sendto(data[16 + i * SIZE:16 + (i + 1) * SIZE], address)
        thread.join(5)
        assert not thread.is_alive() and copy.read_bytes() == data[:16 + 50 * SIZE]
    print("move_log: ok")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("path", nargs="?")
    parser.add_argument("--csv")
    parser.add_argument("--selftest", action="store_true")
    args = parser.parse_args()
    if args.selftest:
        return selftest()
    if not args.path:
        parser.error("podaj move.bin albo katalog sesji")
    path = Path(args.path)
    if path.is_dir():
        path /= "move.bin"
    try:
        steps = read(path)
    except (OSError, ValueError) as error:
        sys.exit(str(error))
    print("\n".join(report(steps)))
    objects = path.with_name(path.stem + "-objects.bin")
    if objects.exists():
        print("\n".join(object_report(objects, steps)))
    if args.csv:
        write_csv(steps, args.csv)
        print("CSV:", args.csv)


if __name__ == "__main__":
    main()
