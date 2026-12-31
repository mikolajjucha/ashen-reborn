"""CPU-only cutscene state checks: no Source, UE, GPU or real movie data.

Part one exercises Bridge/film.py with live helper processes from this test's
own launch tree; the movie is a tiny stand-in file created here, and the real
Bink file in RB_HOST is never opened, read or copied. Part two runs
Bridge/record.py the way Tests/relay.py does (no port, no game) and follows
the source-state file through the film state and back to the proper state.
"""
import io
import os
import runpy
import subprocess
import sys
import tempfile
import time
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'Bridge'))
from film import FilmProbe

HOLD = '''import os,sys,time
f=open(sys.argv[1],'rb')
if len(sys.argv)>2:open(sys.argv[2],'w').write(str(os.getpid()))
print('READY',flush=True)
if len(sys.argv)>3:time.sleep(600)
else:
 for line in sys.stdin:
  if line.strip()=='close':
   f.close();print('CLOSED',flush=True)
'''


def make_host(root, name, marked=True):
    host = root / name
    (host / 'game/mm/media').mkdir(parents=True)
    if marked:
        (host / '.ashen-l00-sandbox').write_text('')
    bik = host / 'game/mm/media/cutscene_phenrig_briefing.bik'
    bik.write_bytes(b'stand-in file, not game data\n')
    return host, bik


class Holder:
    """A child of this test process that keeps one file open."""

    def __init__(self, path):
        self.p = subprocess.Popen([sys.executable, '-c', HOLD, str(path)],
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        assert self.p.stdout.readline().strip() == 'READY'

    def release(self):
        self.p.stdin.write('close\n')
        self.p.stdin.flush()
        assert self.p.stdout.readline().strip() == 'CLOSED'

    def stop(self):
        self.p.stdin.close()
        self.p.wait(timeout=15)


def orphan(path, pidfile):
    """Start a holder that is reparented out of this test's process tree."""
    subprocess.run([sys.executable, '-c',
                    'import subprocess,sys;subprocess.Popen(sys.argv[1:],'
                    'stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL)',
                    sys.executable, '-c', HOLD, str(path), str(pidfile), 'hold'], check=True)
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        if pidfile.exists():
            pid = int(pidfile.read_text())
            if Path(f'/proc/{pid}').is_dir():
                return pid
        time.sleep(.05)
    raise RuntimeError('orphan holder never started')


def holds(pid, path):
    """Direct /proc check used only to prepare this test's expectations."""
    base = f'/proc/{pid}/fd'
    try:
        fds = os.listdir(base)
    except OSError:
        return False
    target = os.path.realpath(path)
    for fd in fds:
        try:
            if os.readlink(f'{base}/{fd}') == target:
                return True
        except OSError:
            pass
    return False


# --- Part one: the probe itself -------------------------------------------
with tempfile.TemporaryDirectory() as tmp:
    tmp = Path(tmp)
    host, bik = make_host(tmp, 'marked')
    probe = FilmProbe(os.getpid(), host)
    assert probe.reason is None, probe.reason
    assert probe.sample(10.0) is False                    # nobody holds the movie
    holder = Holder(bik)
    assert holds(holder.p.pid, bik)
    scans = []
    real_open = probe._open
    probe._open = lambda tree: (scans.append(len(tree)), real_open(tree))[1]
    assert probe.sample(11.0) is True                     # own tree, file open
    assert probe.sample(11.2) is True and len(scans) == 1  # 1 Hz cap, no rescan
    assert probe.sample(12.5) is True and len(scans) == 2
    assert probe.denied == 0
    holder.release()
    assert probe.sample(13.5) is False                    # closed file reverts
    assert probe.reason is None
    holder.stop()

    pid = orphan(bik, tmp / 'orphan.pid')
    assert holds(pid, bik)
    foreign = FilmProbe(pid, host)
    assert foreign.sample(10.0) is False                  # foreign pid, never scanned
    assert foreign.reason and 'ancestry' in foreign.reason
    init = FilmProbe(1, host)
    assert init.reason and 'dedicated' in init.reason
    assert init.sample(10.0) is False
    try:
        os.kill(pid, 9)
    except ProcessLookupError:
        pass

    plain, _ = make_host(tmp, 'plain', marked=False)
    unmarked = FilmProbe(os.getpid(), plain)
    assert unmarked.reason and 'marked' in unmarked.reason
    assert unmarked.sample(10.0) is False                 # only the marked copy

    other, other_bik = make_host(tmp, 'other')
    elsewhere = Holder(bik)                               # same name, different copy
    strict = FilmProbe(os.getpid(), other)
    assert strict.sample(20.0) is False                   # path verified exactly
    match = Holder(other_bik)
    assert strict.sample(21.5) is True
    match.stop()
    elsewhere.stop()

# --- Part two: record.py wiring, no game ----------------------------------
with tempfile.TemporaryDirectory() as tmp:
    work = Path(tmp)
    (work / 'ashen_r2').mkdir()
    (work / 'ashen_r2/console.log').write_bytes(b'')
    session = work / 'session'
    session.mkdir()
    host, bik = make_host(work, 'host')
    holder = open(bik, 'rb')                              # this test is the launch root
    import film as film_module
    real_probe = film_module.FilmProbe
    t0 = time.monotonic()
    events = {'spawn': False, 'close': False}

    def drive(*args):
        now = time.monotonic() - t0
        if now > .3 and not events['spawn']:
            events['spawn'] = True
            with (work / 'ashen_r2/console.log').open('ab') as out:
                out.write(b'Spawn Server l00\n')
        if now > 1.5 and not events['close']:
            events['close'] = True
            holder.close()
        if now > 2.6:
            (work / 'stop').touch()
        return ([], [], [])

    sock = MagicMock()
    controls = MagicMock()
    controls.sock = MagicMock()
    env = dict(RB_PLAY='1', RB_CAMPAIGN='0', RB_CHAPTER_PROBE='0', RB_VERIFY='0',
               RB_SAVE='r96guards', RB_SESSION=str(session),
               RB_LAUNCH_PID=str(os.getpid()), RB_HOST=str(host))
    out = io.StringIO()
    old_cwd = os.getcwd()
    os.chdir(work)
    try:
        with patch.dict(os.environ, env), \
             patch('socket.socket', return_value=sock), \
             patch('controls.Controls', return_value=controls), \
             patch('select.select', side_effect=drive), \
             patch('film.FilmProbe', new=lambda pid, host: real_probe(pid, host, interval=.05)), \
             patch.object(sys, 'argv', ['record.py', str(work)]), \
             redirect_stdout(out):
            runpy.run_path(str(ROOT / 'Bridge/record.py'))
    finally:
        os.chdir(old_cwd)
        holder.close()
    states = [line.split(' ', 1)[1] for line in out.getvalue().splitlines()
              if line.startswith('STATE ')]
    # Film confirmed -> 'film'; a Spawn event clears it at once; the still open
    # file re-confirms; closing it returns the proper underlying state.
    assert states == ['loading', 'film', 'loading', 'film', 'loading'], states
    assert (session / 'source-state').read_text() == 'loading'
    assert 'FILM' not in out.getvalue()

# --- Part three: the state contract across the three changed files --------
text = (ROOT / 'Unreal/Source/Ashen02/Ashen02.cpp').read_text()
assert 'State==TEXT("film")' in text
assert 'Trwa film w grze źródłowej' in text and 'Przejście nastąpi automatycznie' in text
assert 'RB_LAUNCH_PID=$$' in (ROOT / 'Bridge/host.sh').read_text()
assert 'RB_LAUNCH_PID' in (ROOT / 'Bridge/record.py').read_text()
print('OK • film: własne drzewo /proc, obcy pid odrzucony, ścieżka i znacznik, '
      'limit 1 Hz, stan film w record.py i UI')
