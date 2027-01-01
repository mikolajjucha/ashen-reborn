"""Read the JSAV v115 header in the marked local game copy."""
import os
import struct
import sys
from pathlib import Path

from levels import READY

saves = ('r96guards', 'r96upper', 'r96end', 'r96film', 'r96chapter')


def _engine_counters(pid, engine):
    """Only our launcher's child with this exact RB_HOST engine mapped.

    The launcher stays runnable during a server frame. No game callbacks,
    writes, audio samples, hooks or thread suspension are needed.
    """
    from film import _ancestry

    proc = Path("/proc") / str(pid)
    if os.getpid() not in _ancestry(pid):
        return None
    st = engine.stat()
    maps = (proc / "maps").read_bytes().splitlines()
    for line in maps:
        address, _, offset, dev, ino, *_ = line.split()
        if int(ino) != st.st_ino or os.makedev(*(int(x, 16) for x in dev.split(b":"))) != st.st_dev:
            continue
        if int(address.split(b"-")[0], 16) - int(offset, 16) == 0x20000000:
            break
    else:
        return None
    fd = os.open(proc / "mem", os.O_RDONLY)
    try:
        # Check the PE signature, timestamp and SizeOfImage before sampling.
        if (os.getpid() in _ancestry(pid) and (proc / "comm").read_bytes().strip().lower() == b"mm.exe"
                and struct.unpack("<4s4xI68xI", os.pread(fd, 84, 0x20000118))
                == (b"PE\0\0", 0x456C6273, 0x78C000)):
            return fd
    except Exception:
        os.close(fd)
        raise
    os.close(fd)
    return None


def _save_timing(host, session, stop):
    import ctypes
    import select
    import time
    import zlib
    from stall import find

    directory = host / "game/mm/SAVE"
    engine = host / "game/bin/engine.dll"
    if (not (host / ".ashen-l00-sandbox").is_file() or directory.resolve() != directory
            or engine.resolve() != engine):
        return
    while not session.is_dir():
        if stop.wait(.25):
            return
    # One thread in the launcher. File notifications work even if Wine or
    # the OS prevents reading the mixer counters. Never request privileges.
    libc = ctypes.CDLL(None)
    notify = libc.inotify_init1(os.O_CLOEXEC | os.O_NONBLOCK)
    fd = None
    try:
        # IN_MODIFY, CLOSE_WRITE, MOVED_TO, CREATE. No wakeups on menu reads.
        if notify >= 0 and libc.inotify_add_watch(notify, os.fsencode(directory), 0x18a) < 0:
            os.close(notify)
            notify = -1
        poll = select.poll()
        if notify >= 0:
            poll.register(notify, select.POLLIN)
        with (session / "save-io.csv").open("x", buffering=1) as io, \
                (session / "mixer.csv").open("x") as mix:
            io.write("mono_ns,event,file\n")
            mix.write("mono_ns,poll_ns,host_frame,run_sound_s,deadline_s,soundtime,paintedtime,"
                      "mean_frame_s,save_count,changed_hl\n")
            enabled = engine.stat().st_size == 4055040 and zlib.crc32(engine.read_bytes()) == 0x1075B8A9
            io.write(f"{time.monotonic_ns()},inotify_{int(notify >= 0)},engine_{int(enabled)}\n")
            previous = handles = None
            last = flushed = 0
            retry = pending_pid = 0
            while not stop.is_set():
                if poll.poll(5 if fd is not None else 100):
                    events = os.read(notify, 65536)
                    now = time.monotonic_ns()
                    i = 0
                    while i < len(events):
                        _, mask, _, size = struct.unpack_from("iIII", events, i)
                        name = events[i+16:i+16+size].split(b"\0")[0].lower()
                        i += 16 + size
                        if mask & 0x4000:
                            io.write(f"{now},overflow,-\n")
                        if name.endswith((b".hl1", b".hl2", b".hl3", b".sav", b".tga")):
                            # Category and extension only, no user save names.
                            kind = "auto" if name.startswith(b"autosave") else "file"
                            io.write(f"{now},{mask:#x},{kind}{name[-4:].decode('ascii')}\n")
                now = time.monotonic_ns()
                if fd is None and enabled and now >= retry:
                    retry = now + 1_000_000_000
                    pid = find()
                    if pid:
                        try:
                            fd = _engine_counters(pid, engine)
                        except (OSError, struct.error) as error:
                            if pending_pid != pid:
                                io.write(f"{now},unavailable,{type(error).__name__}\n")
                        else:
                            if fd is None and pending_pid != pid:
                                io.write(f"{now},waiting,engine_mapping\n")
                        pending_pid = pid
                        if fd is not None:
                            now = time.monotonic_ns()
                            io.write(f"{now},attached,mm.exe\n")
                            previous = handles = None
                            last = now
                if fd is None:
                    continue
                try:
                    # _Host_RunFrame_Sound records its start even if S_Update
                    # skips mixing. Extra mixes change the deadline separately.
                    frame, = struct.unpack("<I", os.pread(fd, 4, 0x20532024))
                    run, = struct.unpack("<d", os.pread(fd, 8, 0x20532138))
                    deadline, = struct.unpack("<d", os.pread(fd, 8, 0x206DB4D8))
                    sound, = struct.unpack("<I", os.pread(fd, 4, 0x206DD95C))
                    painted, = struct.unpack("<I", os.pread(fd, 4, 0x206E08B8))
                    mean, = struct.unpack("<f", os.pread(fd, 4, 0x20391028))
                    a, b, c, count = struct.unpack("<4I", os.pread(fd, 16, 0x205336F8))
                except (OSError, struct.error):
                    os.close(fd)
                    fd = None
                    mix.flush()
                    io.write(f"{now},detached,-\n")
                    continue
                keys = (a, b, c)
                changed = sum(1 << i for i in range(3) if handles and keys[i] != handles[i])
                handles = keys
                current = (frame, run, deadline, sound, painted, mean, count)
                if previous != current or changed or now - last > 12_000_000:
                    mix.write(f"{now},{now-last},{frame},{run:.6f},{deadline:.6f},{sound},{painted},"
                              f"{mean:.6f},{count},{changed}\n")
                    previous = current
                last = now
                if now - flushed >= 1_000_000_000:
                    mix.flush()
                    flushed = now
    finally:
        if fd is not None:
            os.close(fd)
        if notify >= 0:
            os.close(notify)


def start_save_timing(host, session):
    """Best-effort session telemetry, independent of saving and loading."""
    import atexit
    import threading

    stop = threading.Event()

    def run():
        try:
            _save_timing(host, session, stop)
        except Exception as error:
            print("Save timing disabled:", type(error).__name__, flush=True)

    def finish():
        stop.set()
        worker.join(timeout=.2)

    try:
        worker = threading.Thread(target=run, daemon=True, name="save-timing")
        worker.start()
        atexit.register(finish)
    except RuntimeError:
        pass


def check_new_campaign():
    host = Path(os.environ['RB_HOST']).resolve()
    bsp = host / 'game/ashen_r2/maps/l00.bsp'
    if not (host / '.ashen-l00-sandbox').is_file() or bsp.resolve() != bsp:
        raise ValueError('Wymagana lokalna kopia RB_HOST')
    with bsp.open('rb') as f:
        if f.read(4) != b'VBSP':
            raise ValueError('Nieprawidłowy nagłówek BSP L00')

def shelf_probe_enabled():
    return (os.getenv('RB_VERIFY') == '1' and (
            (os.getenv('RB_TEST_FROM_SHELF') == '1' and os.getenv('RB_TEST_TUNNEL') == '1')
            or os.getenv('RB_TEST_SHELF_SAVE') == '1'))


def arch_probe_enabled():
    return (os.getenv('RB_VERIFY') == '1'
            and os.getenv('RB_TEST_FROM_ARCH') == '1'
            and os.getenv('RB_TEST_SWORD') == '1'
            and os.getenv('RB_TEST_FROM_UNDEAD') != '1')


def undead_probe_enabled():
    return (os.getenv('RB_VERIFY') == '1'
            and os.getenv('RB_TEST_FROM_UNDEAD') == '1'
            and os.getenv('RB_TEST_UNDEAD') == '1'
            and os.getenv('RB_TEST_FROM_ARCH') != '1'
            and os.getenv('RB_TEST_FROM_SHELF') != '1'
            and os.getenv('RB_TEST_SHELF_SAVE') != '1')


def map_name(name, chapter_probe=False, *, campaign=False):
    if os.getenv('RB_TEST_FROM_ARCH') == '1' and os.getenv('RB_TEST_FROM_UNDEAD') == '1':
        raise ValueError('Nie można łączyć RB_TEST_FROM_ARCH=1 i RB_TEST_FROM_UNDEAD=1')
    shelf_probe = campaign and name == 'ashen_shelf' and shelf_probe_enabled()
    arch_probe = campaign and name == 'autosave' and arch_probe_enabled()
    undead_probe = campaign and name == 'autosave' and undead_probe_enabled()
    if name not in saves and not (campaign and name == 'autosave') and not shelf_probe:
        raise ValueError('Nieznany zapis')
    if chapter_probe and name != 'r96chapter':
        raise ValueError('Tryb diagnostyczny L01 wymaga zapisu r96chapter')
    host = Path(os.environ['RB_HOST']).resolve()
    marker = host / '.ashen-l00-sandbox'
    if name == 'autosave' and (Path(os.environ['RB_HOST']).absolute() != host or marker.is_symlink()):
        raise ValueError('Niedozwolony link symboliczny RB_HOST')
    path = host / 'game/mm/SAVE' / (name + '.sav')
    if not (host / '.ashen-l00-sandbox').is_file() or path.resolve() != path or not path.is_file():
        raise ValueError('Wymagana lokalna kopia RB_HOST')
    with path.open('rb') as f:
        header = f.read(20)
        if len(header) != 20:
            raise ValueError('Niepełny nagłówek zapisu')
        magic, version, length, _, tokens = struct.unpack('<4s4I', header)
        if magic != b'JSAV' or version != 115 or not 52 <= length <= 65536 or tokens > 1<<20:
            raise ValueError('Nieobsługiwany format zapisu')
        if os.fstat(f.fileno()).st_size < 20 + tokens + length:
            raise ValueError('Ucięty blok zapisu')
        f.seek(20 + tokens)
        block = f.read(52)
    if len(block) != 52 or struct.unpack_from('<H',block,16)[0] != 32:
        raise ValueError('Nieznany układ nagłówka mapy')
    level = block[20:52].partition(b'\0')[0].decode('ascii').upper()
    if shelf_probe and level != 'L00':
        raise ValueError('ashen_shelf jest dozwolony diagnostycznie wyłącznie dla L00')
    if arch_probe and level != 'L00':
        raise ValueError('autosave z RB_TEST_FROM_ARCH=1 jest dozwolony diagnostycznie wyłącznie dla L00')
    if undead_probe and level != 'L00':
        raise ValueError('autosave z RB_TEST_FROM_UNDEAD=1 jest dozwolony diagnostycznie wyłącznie dla L00')
    if name == 'autosave' and not arch_probe and not undead_probe and level not in READY[1:]:
        raise ValueError(f'Automatyczny zapis prowadzi do {level}, a musi do ' + ' albo '.join(READY[1:]))
    return level

if __name__ == '__main__':
    args = sys.argv[1:]
    chapter_probe = args[:1] == ['--chapter-probe']
    campaign = args[:1] == ['--campaign']
    if chapter_probe or campaign:
        args = args[1:]
    if campaign and args == ['new']:
        try:
            check_new_campaign()
        except (OSError, ValueError) as err:
            sys.exit(str(err))
        print('new L00 kampania')
        sys.exit(0)
    if chapter_probe:
        if args != ['r96chapter']:
            sys.exit('Użycie: saves.py --chapter-probe r96chapter')
    selected = args or saves
    for name in selected:
        try:
            level = map_name(name, chapter_probe=chapter_probe, campaign=campaign)
        except (OSError,ValueError) as err:
            if sys.argv[1:]:
                sys.exit(str(err))
            print(name, 'niedostępny')
            continue
        if chapter_probe:
            if level != 'L01_A':
                sys.exit(f'{name} prowadzi do {level}, oczekiwano L01_A.')
            print(name, level, 'diagnostyka izolowana')
        elif campaign:
            if name == 'autosave' and (arch_probe_enabled() or undead_probe_enabled()):
                if level != 'L00':
                    sys.exit(f'{name} prowadzi do {level}, oczekiwano L00.')
                print(name, level, 'diagnostyka izolowana')
            else:
                expected = READY[1:] if name == 'autosave' else ('L01_A',) if name == 'r96chapter' else ('L00',)
                if level not in expected:
                    sys.exit(f'{name} prowadzi do {level}, oczekiwano {" albo ".join(expected)}.')
                print(name, level, 'kampania')
        elif level != 'L00':
            if sys.argv[1:]:
                sys.exit(f'{name} prowadzi do {level}. Renderer obsługuje L00.')
            print(name, level, 'poza zakresem L00')
        else:
            print(name, level)
