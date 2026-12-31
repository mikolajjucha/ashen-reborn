"""Ręczny podgląd AN01. Uruchom zamiast odbiornika UE na porcie 28021."""

import socket
import struct

HEADER = struct.Struct("<4sIII")
RECORD = struct.Struct("<iiIiffIi3f3fII")
BLOCK = struct.Struct("<4sI")
LAYER = struct.Struct("<iiiifffI")
POSE = struct.Struct("<ii24f")


def decode(packet):
    """Zwraca (q, ms, rekordy, warstwy, pozy) dla dokładnie jednego datagramu AN01."""
    if len(packet) < HEADER.size:
        raise ValueError("niepełny nagłówek")
    magic, q, ms, count = HEADER.unpack_from(packet)
    if magic != b"AN01" or count > 32 or len(packet) < HEADER.size + RECORD.size * count:
        raise ValueError("nieprawidłowy nagłówek lub długość AN01")
    end = HEADER.size + RECORD.size * count
    records = list(RECORD.iter_unpack(packet[HEADER.size:end]))
    layers, poses = [], []
    for tag, fmt, limit, rows in ((b"AL01", LAYER, 128, layers), (b"AP01", POSE, 32, poses)):
        if packet[end:end + 4] != tag:
            continue
        if len(packet) - end < BLOCK.size:
            raise ValueError(f"niepełny nagłówek {tag!r}")
        _, size = BLOCK.unpack_from(packet, end)
        start = end + BLOCK.size
        end = start + size * fmt.size
        if size > limit or end > len(packet):
            raise ValueError(f"nieprawidłowa długość {tag!r}")
        rows.extend(fmt.iter_unpack(packet[start:end]))
    if packet[end:end + 4] == b"RG01":
        if end + BLOCK.size > len(packet):
            raise ValueError("niepełny nagłówek RG01")
        _, count = BLOCK.unpack_from(packet, end)
        end += BLOCK.size
        if not 1 <= count <= 16:
            raise ValueError("liczba obiektów RG01")
        for _ in range(count):
            if end + 24 > len(packet):
                raise ValueError("niepełny obiekt RG01")
            bones, = struct.unpack_from("<I", packet, end + 20)
            if not 1 <= bones <= 32:
                raise ValueError("liczba kości RG01")
            end += 24 + bones * 28
    if end != len(packet):
        raise ValueError("nadmiarowe dane lub zła kolejność bloków AN01")
    return q, ms, records, layers, poses


def describe(record):
    entity, serial, model, seq, cycle, rate, flags, parity, x, y, z, p, yaw, roll, weapon, _ = record
    kind = "widok" if flags & 1 else "gracz" if flags & 16 else "NPC"
    phase = f"{cycle:.4f}" if flags & 2 else "?"
    state = (" martwy" if flags & 4 else "") + (" ukryty" if flags & 8 else "")
    return (f"{kind} {entity}/{serial} model={model:08x} seq={seq} cycle={phase} "
            f"rate={rate:.3f} parity={parity} flags={flags:#x}{state} "
            f"pos=({x:.1f},{y:.1f},{z:.1f}) rot=({p:.1f},{yaw:.1f},{roll:.1f}) "
            f"weapon={weapon:08x}")


def main():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.bind(("127.0.0.1", 28021))
        while True:
            try:
                q, ms, records, layers, poses = decode(sock.recv(65535))
            except ValueError as error:
                print(error)
                continue
            print(f"AN01 q={q} ms={ms} count={len(records)}")
            for record in records:
                print(" ", describe(record))
            for entity, serial, seq, order, cycle, weight, rate, flags in layers:
                phase = f"{cycle:.4f}" if flags & 1 else "?"
                print(f"  AL01 {entity}/{serial} seq={seq} order={order} cycle={phase} "
                      f"weight={weight:.4f} rate={rate:.3f} flags={flags:#x}")
            for entity, serial, *params in poses:
                print(f"  AP01 {entity}/{serial}", " ".join(f"{p:.3f}" for p in params))


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
