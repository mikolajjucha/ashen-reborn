"""move.bin: the player's commands and movement state from bridge.dll (MVS1, move_wire.h).

The plugin only sends datagrams; this thread of record.py writes them, so the game
thread never waits for the disk. RB_MOVE_LOG=0: off. Read it with Tools/move_log.py.
"""
import os
import socket
import struct
import threading

PORT = 28037
LIMIT = 128 * 1024 * 1024  # about two hours of walking
STEP = 460  # sizeof(AshenMove::Step)


def write(sock, path, limit=LIMIT):
    size = 0
    out = None
    other = None
    extra_size = 0
    while True:
        try:
            packet = sock.recv(8192)
        except OSError:
            break
        if len(packet) < STEP or packet[:4] != b"MVS1" or struct.unpack_from("<I", packet, 4)[0] != STEP:
            continue
        extra = packet[STEP:]
        if extra:
            if len(extra) < 48 or extra[:4] != b"MVO1" or extra[4:8] != packet[20:24]:
                continue
            n = struct.unpack_from("<I", extra, 8)[0]
            if n > 96 or len(extra) != 48 + 68*n:
                continue
        if out is None:  # no file for a session without a single sample
            out = open(path, "xb", buffering=0)
            size = out.write(struct.pack("<4s3I", b"MVL1", 16, STEP, struct.unpack_from("<I", packet, 8)[0]))
        if size + STEP > limit:
            print("MOVE limit reached", path, flush=True)
            break
        size += out.write(packet[:STEP])
        # Do not let a full diagnostic file stop the original motion log.
        if extra and extra_size + len(extra) <= limit:
            try:
                if other is None:
                    other = open(os.path.splitext(path)[0] + "-objects.bin", "xb", buffering=0)
                extra_size += other.write(extra)
            except OSError as error:
                print("MVO1 unavailable", error, flush=True)
                extra_size = limit
    if other:
        other.close()
    if out:
        out.close()
    sock.close()


def start(path):
    """Never raises: the recording is an extra, the game goes on without it."""
    if os.getenv("RB_MOVE_LOG") == "0":
        return None
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 1 << 20)
        sock.bind(("127.0.0.1", PORT))
    except OSError as error:
        print("MOVE unavailable:", error, flush=True)
        return None

    def run():
        try:
            write(sock, path)
        except Exception as error:  # noqa: BLE001
            print("MOVE stopped:", type(error).__name__, error, flush=True)

    thread = threading.Thread(target=run, name="move", daemon=True)
    thread.start()
    return thread
