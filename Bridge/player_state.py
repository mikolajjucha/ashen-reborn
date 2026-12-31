"""PS01 from the local Source bridge. Run directly for a CPU-only check."""
from dataclasses import dataclass
import math
import socket
import struct

PS01 = struct.Struct("<4sIIiIii6f8fI")
HP01 = struct.Struct("<4sffffffI")
BLOCK = struct.Struct("<4sI")
NPC = struct.Struct("<ii3fI")
ACTION = struct.Struct("<4s4i")
MAX_PACKET = PS01.size + BLOCK.size + 32 * NPC.size + ACTION.size


@dataclass(frozen=True)
class NpcState:
    id: int
    serial: int
    health: float
    damage_time: float
    player_damage_time: float
    block_layer: int


@dataclass(frozen=True)
class Action:
    """AC01: m_PlayerCombatMove, ...Parallel, m_iNumMoulinet, m_iActiveLayer (-1 = none)."""
    move: int
    parallel: int
    combo: int
    layer: int


@dataclass(frozen=True)
class PlayerState:
    q: int
    ms: int
    serial: int
    flags: int
    command: int
    tick: int
    camera: tuple | None
    resources: tuple
    hp_flags: int
    npcs: tuple
    action: Action | None = None  # None: older plugin or recording

    @property
    def parry(self):
        return (self.flags >> 4) & 3 if self.flags & 8 else None

    @property
    def adrenaline(self):
        return self.resources[6:] if self.flags & 64 else None

    def hp_suffix(self):
        return HP01.pack(b"HP01", *self.resources[:6], self.hp_flags)


def decode(packet):
    if not PS01.size <= len(packet) <= MAX_PACKET:
        raise ValueError("PS01 length")
    magic, q, ms, serial, flags, command, tick, *values, hp = PS01.unpack_from(packet)
    if magic != b"PS01" or flags & ~127 or hp & ~15:
        raise ValueError("PS01 header")
    if flags & 48 and (not flags & 8 or flags & 48 == 48):
        raise ValueError("PS01 parry")
    if (flags & 4 and (command <= 0 or tick < 0)) or (not flags & 4 and (command or tick)):
        raise ValueError("PS01 command")
    if not all(math.isfinite(v) and abs(v) <= 1e6 for v in values):
        raise ValueError("PS01 float")
    camera = tuple(values[:6]) if flags & 1 else None
    if camera and (flags & 2 or hp & 8 or abs(camera[3]) > 180
                   or abs(camera[4]) > 3600 or abs(camera[5]) > 360):
        raise ValueError("PS01 camera")
    resources = tuple(values[6:])
    for i, known in enumerate((hp & 1, hp & 2, hp & 4, flags & 64)):
        current, maximum = resources[2*i:2*i+2]
        if (known and (current < 0 or maximum <= 0)) or (not known and (current or maximum)):
            raise ValueError("PS01 resource")
    npcs = []
    tail = packet[PS01.size:]
    action = None
    if len(tail) >= ACTION.size and tail[-ACTION.size:][:4] == b"AC01":
        action = Action(*ACTION.unpack(tail[-ACTION.size:])[1:])
        tail = tail[:-ACTION.size]
        if not (0 <= action.move <= 409 and 0 <= action.parallel <= 409
                and 0 <= action.combo <= 15 and -1 <= action.layer <= 14):
            raise ValueError("AC01 value")
    if tail:
        if len(tail) < BLOCK.size:
            raise ValueError("NP01 header")
        tag, count = BLOCK.unpack_from(tail)
        if tag != b"NP01" or not 1 <= count <= 32 or len(tail) != BLOCK.size + count * NPC.size:
            raise ValueError("NP01 size")
        seen = set()
        for row in NPC.iter_unpack(tail[BLOCK.size:]):
            if (not 1 < row[0] < 2048 or row[0] in seen or row[-1] > 1
                    or not all(math.isfinite(v) and abs(v) <= 1e6 for v in row[2:5])):
                raise ValueError("NP01 value")
            seen.add(row[0])
            npcs.append(NpcState(*row))
    return PlayerState(q, ms, serial, flags, command, tick, camera, resources, hp, tuple(npcs), action)


class PlayerFeed:
    """Match exact samples only. No waiting, interpolation or hold across loads."""

    def __init__(self):
        self.pending = {}
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            self.sock.bind(("127.0.0.1", 28022))
            self.sock.setblocking(False)
        except OSError:
            self.close()  # Optional receiver. Preserve the existing getpos path.

    def close(self):
        self.sock.close()
        self.pending.clear()

    def _accept(self, packet):
        try:
            state = decode(packet)
        except ValueError:
            return
        self.pending[state.q, state.ms, state.serial] = state
        if len(self.pending) > 64:
            del self.pending[next(iter(self.pending))]

    def take(self, q, ms, serial):
        key = q, ms, serial
        if key not in self.pending and self.sock.fileno() >= 0:
            for _ in range(64):
                try:
                    packet = self.sock.recv(MAX_PACKET + 1)
                except OSError:
                    break
                self._accept(packet)
                if key in self.pending:
                    break
        return self.pending.pop(key, None)


def _cpu():
    assert PS01.size == 88 and HP01.size == 32
    def sample(flags=93, hp=7, command=71, tick=90, health=45.0):
        return PS01.pack(b"PS01", 100, 101, 42, flags, command, tick, 1, 2, 67, -15, 179, 0,
                         health, 80, 23, 50, 37, 60, 10, 100, hp)
    packet = sample()
    state = decode(packet)
    assert state.camera == (1, 2, 67, -15, 179, 0)
    assert (state.command, state.tick, state.parry, state.adrenaline) == (71, 90, 1, (10, 100))
    assert state.hp_suffix() == struct.pack("<4s6fI", b"HP01", 45, 80, 23, 50, 37, 60, 7)
    assert decode(sample(flags=70)).camera is None
    dead = decode(sample(flags=64, hp=15, command=0, tick=0, health=0))
    assert dead.camera is None and dead.hp_flags == 15 and dead.parry is None
    empty = decode(PS01.pack(b"PS01", *([0]*21)))
    assert empty.hp_suffix() == b"HP01" + bytes(28) and empty.adrenaline is None
    row = NPC.pack(7, 42, 30, 18.5, 16, 1)
    extended = packet + BLOCK.pack(b"NP01", 1) + row
    assert decode(extended).npcs == (NpcState(7, 42, 30, 18.5, 16, 1),)
    acting = ACTION.pack(b"AC01", 248, 0, 2, 1)
    assert decode(packet).action is None
    assert decode(packet + acting).action == Action(248, 0, 2, 1)
    assert decode(extended + acting).npcs == decode(extended).npcs
    for bad in (packet + ACTION.pack(b"AC01", 410, 0, 0, 0), extended + acting[:-1], extended[:-1], packet+BLOCK.pack(b"NP01", 2)+row*2, packet[:-1], packet+b"x", b"XXXX"+packet[4:], sample(flags=95),
                sample(health=math.nan), sample(command=0), sample(hp=3), sample(flags=125)):
        try:
            decode(bad)
        except ValueError:
            continue
        raise AssertionError("invalid PS01 accepted")
    feed = PlayerFeed.__new__(PlayerFeed)
    feed.pending = {}
    feed._accept(packet)
    assert feed.take(100, 101, 42) == state and not feed.pending
    print("PS01 / HP01 CPU OK")


if __name__ == "__main__":
    _cpu()
