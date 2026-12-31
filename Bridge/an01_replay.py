"""Local replay of length-prefixed PS01 and AN01 (including RG01)."""
import argparse
import math
import socket
import struct
import time

SIZE = struct.Struct("<I")
PORT = {b"AN01": 28021, b"PS01": 28022}


def packets(stream):
    while prefix := stream.read(4):
        if len(prefix) < 4:
            return  # A crash can truncate the last write.
        size, = SIZE.unpack(prefix)
        if not 16 <= size <= 24232:
            raise ValueError(f"Niepoprawny rozmiar datagramu {size}")
        data = stream.read(size)
        if len(data) < size:
            return
        magic, q, ms = struct.unpack_from("<4sII", data)
        if magic == b"PS01":
            end = size - 20 if size >= 108 and data[-20:-16] == b"AC01" else size
            if end != 88:
                if end < 96 or data[88:92] != b"NP01":
                    raise ValueError("Niepoprawny PS01")
                n, = SIZE.unpack_from(data, 92)
                if not 1 <= n <= 32 or end != 96 + 24*n:
                    raise ValueError("Niepoprawny NP01")
        elif magic == b"AN01":
            n, = SIZE.unpack_from(data, 12)
            if n > 32 or size < 16 + 64*n:
                raise ValueError("Niepoprawny AN01")
        else:
            raise ValueError("Nieznany datagram")
        yield q, ms, PORT[magic], data


# Only for pre-fix L00 captures where the collision box erased all NPC angles.
# Neither the combat target nor the real facing can be recovered exactly.
LOCOMOTION = {0x0B3F1224: (179, 181, 182), 0x8B5D24F2: (89, 90, 91)}


def estimate_yaw(data, history):
    n, = SIZE.unpack_from(data, 12)
    end = 16 + 64*n
    records = range(16, end, 64)
    player = next((struct.unpack_from("<ff", data, i+32) for i in records
                   if SIZE.unpack_from(data, i)[0] == 1), None)
    if player is None:
        return data
    p = end
    if data[p:p+4] == b"AL01" and p+8 <= len(data):
        p += 8 + 32*SIZE.unpack_from(data, p+4)[0]
    params = {}
    if data[p:p+4] == b"AP01" and p+8 <= len(data):
        count, = SIZE.unpack_from(data, p+4)
        if count <= n and p+8+104*count <= len(data):
            for j in range(p+8, p+8+104*count, 104):
                entity, serial, move = struct.unpack_from("<iif", data, j)
                if 0 <= move <= 1:
                    params[entity, serial] = move*360 - 180
    result = bytearray(data)
    for i in records:
        entity, serial, model, seq = struct.unpack_from("<iiIi", data, i)
        if model not in LOCOMOTION or any(struct.unpack_from("<3f", data, i+44)):
            continue
        key = entity, serial
        x, y = struct.unpack_from("<ff", data, i+32)
        yaw = math.degrees(math.atan2(player[1]-y, player[0]-x))
        if seq in LOCOMOTION[model] and key in history and key in params:
            px, py, previous = history[key]
            if .01 < math.hypot(x-px, y-py) < 64:
                yaw = math.degrees(math.atan2(y-py, x-px)) - params[key]
            else:
                yaw = previous
        history[key] = x, y, yaw
        struct.pack_into("<f", result, i+48, (yaw+180) % 360 - 180)
    return bytes(result)


def replay(stream, send, first=0, last=0xffffffff, clock=time.monotonic, wait=time.sleep,
           *, legacy_yaw=False):
    history = {}
    previous = None
    deadline = clock()
    for q, ms, port, data in packets(stream):
        if not first <= q <= last:
            continue
        if previous is not None:
            delta = (ms - previous) & 0xffffffff
            if delta < 0x80000000:
                deadline += delta / 1000
                remaining = deadline - clock()
                if remaining > 0:
                    wait(remaining)
        previous = ms
        if legacy_yaw and port == PORT[b"AN01"]:
            data = estimate_yaw(data, history)
        send(data, ("127.0.0.1", port))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=argparse.FileType("rb"))
    parser.add_argument("--first", type=int, default=0)
    parser.add_argument("--last", type=int, default=0xffffffff)
    parser.add_argument("--legacy-yaw", action="store_true",
                        help="Szacuj brakujący obrót wrogów tylko w starych nagraniach L00")
    args = parser.parse_args()
    with args.file, socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        replay(args.file, sock.sendto, args.first, args.last, legacy_yaw=args.legacy_yaw)
