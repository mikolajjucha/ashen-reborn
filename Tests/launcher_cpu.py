"""CPU check of Bridge/launcher.py with fake processes: no UE, Source or GPU."""
import json
import os
import struct
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "Bridge"))
import launcher as L  # noqa: E402

LOCAL = ("127.0.0.1", 50000)


def save(path, level="L00", tag=b"", mtime=None):
    block = bytearray(52)
    struct.pack_into("<H", block, 16, 32)
    block[20:20 + len(level)] = level.encode()
    body = bytes(block) + tag
    path.write_bytes(struct.pack("<4s4I", b"JSAV", 115, len(body), 0, 0) + body)
    if mtime:
        os.utime(path, (mtime, mtime))


class Fake:
    """Stands for UE, Gamescope/Source and the console channel."""

    def __init__(self, session):
        self.session = session
        self.ready = False
        self.ue_code = self.source_code = None
        self.state = ""
        self.boots, self.sent, self.stopped = [], [], []

    def ue_exit(self):
        return self.ue_code

    def ue_is_ready(self):
        return self.ready

    def start_source(self, number, load, lines):
        self.boots.append((number, load, lines))
        self.source_code, self.state = None, "loading"

    def source_exit(self):
        return self.source_code

    def stop_source(self):
        self.stopped.append("source")

    def stop_ue(self):
        self.stopped.append("ue")

    def read_state(self):
        return self.state

    def write_state(self, value):
        self.state = value

    def load_answered(self, clear=False):
        return True

    def send(self, lines):
        self.sent.append(lines)
        return True


class Rig:
    def __init__(self, tmp, saves=(("autosave", "L01_A", 2000), ("quick", "L00", 1000)), patch=True):
        base = Path(tmp)
        self.game, session = base / "SAVE", base / "session"
        self.game.mkdir()
        session.mkdir()
        for name, level, mtime in saves:
            save(self.game / (name + ".sav"), level, name.encode(), mtime)
        self.store = L.SaveStore(self.game, base / "store")
        self.store.restore()
        self.now = 0.0
        self.p = Fake(session)
        self.settings = base / "settings.json"
        self.app = L.Launcher(self.p, self.store, self.settings, session, lambda: self.now, patch)
        self.number = 0

    def step(self, state=None, times=1):
        if state:
            self.p.state = state
        for _ in range(times):
            self.now += .2
            self.app.step()

    def cmd(self, command, name="", number=None):
        if number is None:
            self.number += 1
            number = self.number
        self.app.packet(L.MN01.pack(b"MN01", number, command, name.encode()), LOCAL)

    def menu(self):
        return json.loads((self.p.session / "menu.json").read_text())

    def lines(self):
        return [line for group in self.p.sent for line in group]

    def preload(self):
        """UE ready, Source preloaded and paused behind the menu."""
        self.p.ready = True
        self.step()
        self.step("playing")
        self.step("paused")
        return self


def test_new_game(tmp):
    r = Rig(tmp)
    r.step()
    assert r.menu()["state"] == "starting" and not r.p.boots
    r.preload()
    assert r.p.boots[0][1] is None and "sv_autosave 0" in r.p.boots[0][2]
    assert r.lines() == ["pause"] and r.menu()["state"] == "menu"
    r.cmd(L.NEW)
    assert r.menu()["state"] == "playing"
    r.step(times=2)
    assert r.lines() == ["pause", "sv_autosave 1", "pause"]
    r.step("playing")
    assert r.menu()["state"] == "playing" and len(r.p.boots) == 1
    r.cmd(L.MAIN_MENU)
    r.step()
    r.step("paused")
    assert r.menu()["state"] == "menu"
    r.cmd(L.RESUME)
    r.step()
    r.step("playing")
    assert r.menu()["state"] == "playing"
    r.cmd(L.NEW)   # a second new game restarts the map in the same Source
    r.step()
    assert r.lines()[-1] == "map l00" and r.menu()["state"] == "loading"
    r.step("loading")
    r.step("playing")
    assert r.menu()["state"] == "playing"


def test_new_before_preload_ready(tmp):
    r = Rig(tmp)
    r.p.ready = True
    r.step()
    r.cmd(L.NEW)
    assert r.menu()["state"] == "loading"
    r.step("playing")
    r.step()
    assert r.menu()["state"] == "playing" and "pause" not in r.lines() and "sv_autosave 1" in r.lines()


def test_load_and_continue(tmp):
    r = Rig(tmp).preload()
    assert [s["name"] for s in r.menu()["saves"]] == ["autosave", "quick"]
    r.cmd(L.CONTINUE)
    r.step()
    assert r.lines()[-2:] == ["sv_autosave 1", "load autosave"] and r.menu()["state"] == "loading"
    r.step(times=3)
    assert r.menu()["state"] == "loading"
    r.step("playing")
    assert r.menu()["state"] == "playing"
    r.cmd(L.LOAD, "quick")
    r.step()
    assert r.lines()[-1] == "load quick"
    before = list(r.p.sent)
    for bad in ("nope", "quick;quit", "../quick", ""):
        r.cmd(L.LOAD, bad)
        r.step()
        assert r.menu()["message"] == "Nie ma takiego zapisu."
    assert r.p.sent == before


def test_load_needs_patch(tmp):
    r = Rig(tmp, patch=False).preload()
    r.cmd(L.LOAD, "quick")
    assert "launcher.patch" in r.menu()["message"]
    r.cmd(L.LOAD, "autosave")
    r.step()
    assert "load autosave" in r.lines()


def test_save(tmp):
    r = Rig(tmp).preload()
    r.cmd(L.SAVE)
    assert "rozpocznij" in r.menu()["message"]
    r.cmd(L.NEW)
    r.step()
    r.step("playing")
    old = (r.game / "quick.sav").read_bytes()
    r.cmd(L.SAVE, "quick")
    r.step()
    assert r.lines()[-1] == "save quick" and r.menu()["message"] == "Zapisywanie..."
    save(r.game / "quick.sav", "L00", b"new-quick", 3000)   # what Source would do
    r.step(times=3)
    assert r.menu()["message"] == "Zapisano."
    assert any(p.read_bytes() == old for p in r.store.history.iterdir())
    assert (r.store.current / "quick.sav").read_bytes().endswith(b"new-quick")
    r.cmd(L.SAVE)
    r.step()
    assert r.lines()[-1].startswith("save ashen_")
    count = len(r.lines())
    for bad in ("autosave", "x\"; quit", "ashen_missing"):
        r.cmd(L.SAVE, bad)
        r.step()
    assert len(r.lines()) == count


def test_autosaves_survive_preload(tmp):
    r = Rig(tmp).preload()
    old = (r.store.current / "autosave.sav").read_bytes()
    save(r.game / "autosave.sav", "L00", b"preload", 5000)
    r.step(times=3)
    assert r.menu()["saves"][0]["map"] == "L01_A"
    r.cmd(L.CONTINUE)
    assert (r.game / "autosave.sav").read_bytes() == old
    assert any(p.read_bytes().endswith(b"preload") for p in r.store.history.iterdir())
    # Autosaves of the player's own game, L01_A included, are mirrored.
    save(r.game / "autosave.sav", "L01_A", b"later", 6000)
    r.step(times=3)
    assert (r.store.current / "autosave.sav").read_bytes().endswith(b"later")


def test_source_crash(tmp):
    r = Rig(tmp).preload()
    r.cmd(L.NEW)
    r.step()
    r.step("playing")
    r.p.source_code = 40
    r.step()
    assert r.menu()["state"] == "menu" and "40" in r.menu()["message"] and r.menu()["saves"]
    assert r.p.stopped == ["source"] and len(r.p.boots) == 1 and not r.app.done
    r.cmd(L.CONTINUE)
    assert r.p.boots[-1][:2] == (2, "autosave") and r.menu()["state"] == "loading"
    r.step("playing")
    r.step()
    assert r.menu()["state"] == "playing" and r.lines().count("pause") == 1  # the preload one, none after the reboot


def test_source_hang(tmp):
    r = Rig(tmp)
    r.p.ready = True
    r.step()
    r.now += L.SOURCE_TIMEOUT
    r.step()
    assert r.p.stopped == ["source"] and "nie odpowiada" in r.menu()["message"]


def test_ue_crash_and_exit(tmp):
    r = Rig(tmp).preload()
    r.p.ue_code = -11
    r.step()
    assert r.app.done and r.app.exit_code == -11 and r.p.stopped == ["source", "ue"]
    (Path(tmp) / "b").mkdir()
    r = Rig(Path(tmp) / "b").preload()
    r.cmd(L.EXIT)
    assert r.app.done and not r.app.exit_code and r.p.stopped == ["source", "ue"]


def test_packets(tmp):
    r = Rig(tmp).preload()
    before = (r.menu()["ack"], r.app.state())
    for raw, addr in ((b"MN01", LOCAL), (L.MN01.pack(b"XXXX", 1, 1, b""), LOCAL),
                      (L.MN01.pack(b"MN01", 2, 99, b""), LOCAL), (L.MN01.pack(b"MN01", 3, 0, b""), LOCAL),
                      (L.MN01.pack(b"MN01", 4, 1, b""), ("10.0.0.2", 1)),
                      (L.MN01.pack(b"MN01", 5, 1, b"") + b"x", LOCAL)):
        r.app.packet(raw, addr)
    assert (r.menu()["ack"], r.app.state()) == before
    r.cmd(L.NEW, number=9)
    r.cmd(L.NEW, number=9)
    r.step(times=2)
    assert r.menu()["ack"] == 9 and r.lines().count("sv_autosave 1") == 1 and "map l00" not in r.lines()


def test_settings(tmp):
    r = Rig(tmp)
    r.settings.write_text('{"sensitivity": 4.5, "invert_y": true}')
    r.preload()
    assert "sensitivity 4.500" in r.p.boots[0][2] and "m_pitch -0.022" in r.p.boots[0][2]
    r.settings.write_text('{"sensitivity": 999, "invert_y": false}')
    r.cmd(L.SETTINGS)
    r.step()
    assert r.lines()[-2:] == ["sensitivity 20.000", "m_pitch 0.022"]
    for bad in ("[]", "{", '{"sensitivity": "1; quit", "invert_y": 1}', '{"sensitivity": NaN}'):
        r.settings.write_text(bad)
        assert L.console_settings(r.settings) == []


def test_requirements(tmp):
    base = Path(tmp)
    found = L.requirements(base, {}, ports=lambda: [28019], vram=lambda: 100, running=lambda: True,
                           which=lambda _: None, build=lambda _: False)
    text = "\n".join(found)
    for part in ("DISPLAY", "znacznikiem", "gamescope", "bridge.dll", "UE_ROOT", "Moduł UE", "Private/index.json",
                 "28019", "zajęta: wolne 100", "już otwarta"):
        assert part in text, part


def test_steam(tmp):
    log = Path(tmp) / "connection_log.txt"
    line = "[2027-01-01 08:30:21] [%s, 4, 79] [U:1:1] x\n"
    log.write_text(line % "Logged On")
    state = {"on": False, "t": 0.0, "launched": 0, "login": True}

    def launch():
        state["on"] = True
        state["launched"] += 1

    def sleep(dt):
        state["t"] += dt
        if state["t"] == 5 and state["login"]:
            log.write_text(log.read_text() + line % "Logging On" + line % "Logged On")

    def run():
        return L.ensure_steam(running=lambda: state["on"], launch=launch, log=log, sleep=sleep,
                              clock=lambda: state["t"], say=lambda _: None)

    assert run() is None and state["launched"] == 1 and state["t"] == 5   # the old login did not count
    assert run() is None and state["launched"] == 1 and state["t"] == 5   # already on: no wait
    log.write_text(log.read_text() + line % "Logged Off")
    state["login"] = False
    assert "nie jest zalogowany" in run()
    state["on"] = False
    launch_broken = L.ensure_steam(running=lambda: False, launch=lambda: None, log=log, sleep=sleep,
                                   clock=lambda: state["t"], say=lambda _: None)
    assert "nie uruchomił" in launch_broken


def test_restore(tmp):
    r = Rig(tmp)
    (r.game / "quick.sav").rename(base_copy := Path(tmp) / "gone.sav")
    r.store.restore()
    assert (r.game / "quick.sav").read_bytes() == base_copy.read_bytes()


if __name__ == "__main__":
    tests = [(n, f) for n, f in globals().items() if n.startswith("test_")]
    for name, test in tests:
        with tempfile.TemporaryDirectory() as tmp:
            test(tmp)
        print("OK", name)
    print(f"launcher CPU OK ({len(tests)})")
