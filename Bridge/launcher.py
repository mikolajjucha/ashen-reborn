"""./ashen play-game: UE with a menu, Source hidden in the marked RB_HOST copy.

Menu protocol: UDP 127.0.0.1:28023, <4sIB3x64s> = "MN01", number, command,
save name. Answer: $RB_OUT/menu.json, replaced atomically. Save names are only
ever taken from files that exist; nothing typed by a client reaches Source.

Source is driven through mm/cfg/ashen_cmd.cfg plus one F10 press inside its
private Gamescope display (game.sh does the press). Nothing is ever deleted
from the save folders: every replaced version goes to Private/saves/history.
"""
import hashlib
import json
import math
import os
import re
import shutil
import signal
import socket
import struct
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MENU_PORT = 28023
PORTS = (*range(28017, 28027), 28029, 28030)
MN01 = struct.Struct("<4sIB3x64s")
NEW, CONTINUE, LOAD, SAVE, RESUME, PAUSE, MAIN_MENU, EXIT, SETTINGS = range(1, 10)
# New game behind the intro film: paused and silent until RESUME.
NEW_INTRO = 10
NAME = re.compile(r"^[A-Za-z0-9_]{1,63}$")
MAPS = ("L00", "L01_A")
MIN_FREE_VRAM_MIB = 6000
# As "map_warrior L00" in the game's chapter0.cfg: class 1 owns Dark Vision.
START_CLASS = os.environ.get("RB_START_CLASS", "1")
NEW_GAME = ["mm_start_as_class " + (START_CLASS if START_CLASS in ("0", "1", "2", "3") else "1"), "map l00"]
# (mm_game_easy_difficulty, mm_game_hard_difficulty), as in the game's own
# dialog. The player entity copies them when the map starts and every save
# carries the copy, so they go before "map" and a load needs nothing.
DIFFICULTY = {"easy": (1, 0), "normal": (0, 0), "hard": (0, 1)}
UE_TIMEOUT = 180.0
SOURCE_TIMEOUT = 240.0
PAUSE_TIMEOUT = 5.0


def log_timing(session, stage, detail=""):
    """Append monotonic + UTC timestamp for Source startup diagnostics (RB_SOURCE_TIMING=0 disables)."""
    if os.getenv("RB_SOURCE_TIMING") == "0" or not session:
        return
    try:
        path = Path(session)
        if not path.is_dir():
            return
        now_utc = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime())
        frac = int((time.time() % 1.0) * 1000)
        mono_ms = time.monotonic_ns() // 1_000_000
        line = f"{now_utc}.{frac:03d}Z mono_ms={mono_ms} stage={stage}"
        if detail:
            line += f" {detail}"
        with open(path / "source-timing.log", "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass


# ---------------------------------------------------------------- saves

def save_map(path):
    """Map name from a JSAV v115 header, or None (other format, half written)."""
    try:
        with open(path, "rb") as f:
            magic, version, length, _, tokens = struct.unpack("<4s4I", f.read(20))
            if magic != b"JSAV" or version != 115 or not 52 <= length <= 65536 or tokens > 1 << 20:
                return None
            if os.fstat(f.fileno()).st_size < 20 + tokens + length:
                return None
            f.seek(20 + tokens)
            block = f.read(52)
        if len(block) != 52 or struct.unpack_from("<H", block, 16)[0] != 32:
            return None
        return block[20:52].partition(b"\0")[0].decode("ascii").upper()
    except (OSError, struct.error, UnicodeDecodeError):
        return None


def hidden_save(name):
    """Developer checkpoints of the sandbox are not part of the menu."""
    return name.startswith("r96") or name == "ashen_shelf"


class SaveStore:
    """Mirror of mm/SAVE that outlives Runs and keeps every replaced version."""

    def __init__(self, game_dir, store_dir):
        self.game = Path(game_dir)
        self.current = Path(store_dir) / "current"
        self.history = Path(store_dir) / "history"
        self.current.mkdir(parents=True, exist_ok=True)
        self.history.mkdir(parents=True, exist_ok=True)
        self.seen = {}
        self.hold_autosave = False

    @staticmethod
    def stamp(path):
        st = path.stat()
        return st.st_size, st.st_mtime_ns

    @staticmethod
    def copy(src, dst):
        tmp = dst.with_name(dst.name + ".tmp")
        shutil.copy2(src, tmp)
        os.replace(tmp, dst)

    def archive(self, path):
        if not path.is_file():
            return
        target = self.history / f"{path.stem}.{path.stat().st_mtime_ns}{path.suffix}"
        if not target.exists():
            self.copy(path, target)

    @staticmethod
    def files(folder):
        if not folder.is_dir():
            return []
        return [p for p in folder.iterdir()
                if p.suffix in (".sav", ".tga") and p.is_file() and not p.is_symlink()]

    def restore(self):
        """At start: the newer side wins, the other version goes to history."""
        for kept in self.files(self.current):
            live = self.game / kept.name
            if live.is_symlink():
                continue
            if not live.exists() or kept.stat().st_mtime_ns > live.stat().st_mtime_ns:
                self.archive(live)
                self.copy(kept, live)
        self.sync(force=True)

    def sync(self, force=False):
        """Mirror changed saves once their size and time stayed put for one poll."""
        for live in self.files(self.game):
            if self.hold_autosave and live.name.startswith("autosave"):
                continue
            try:
                now = self.stamp(live)
                kept = self.current / live.name
                if kept.is_file() and self.stamp(kept) == now:
                    continue
                if not force and self.seen.get(live.name) != now:
                    self.seen[live.name] = now
                    continue
                if live.suffix == ".sav" and save_map(live) is None:
                    continue
                self.archive(kept)
                self.copy(live, kept)
            except OSError:
                continue

    def hold(self):
        """A preloaded new game must not replace the player's autosaves."""
        self.sync(force=True)
        self.hold_autosave = True

    def release(self, adopt):
        """adopt: the preload becomes the player's game. Otherwise put the old ones back."""
        if not self.hold_autosave:
            return
        self.hold_autosave = False
        if adopt:
            return
        for kept in self.files(self.current):
            if not kept.name.startswith("autosave"):
                continue
            live = self.game / kept.name
            if not live.exists() or self.stamp(live) != self.stamp(kept):
                self.archive(live)
                self.copy(kept, live)

    def listing(self):
        rows = []
        for path in self.files(self.game):
            name = path.stem
            if path.suffix != ".sav" or not NAME.match(name) or hidden_save(name):
                continue
            # While held, autosaves on disk belong to the preload: show the old ones.
            if self.hold_autosave and name.startswith("autosave"):
                path = self.current / path.name
                if not path.is_file():
                    continue
            level = save_map(path)
            if level not in MAPS:
                continue
            try:
                mtime = path.stat().st_mtime
            except OSError:  # Source rotated the slot after save_map()
                continue
            when = time.strftime("%Y-%m-%d %H:%M", time.localtime(mtime))
            if name == "autosave":
                label = "Autozapis"
            elif name.startswith("autosave"):
                label = "Autozapis (starszy)"
            elif name == "quick":
                label = "Szybki zapis"
            else:
                label = "Zapis " + when
            thumb = self.current / (name + ".tga")
            rows.append((mtime, {"name": name, "label": label, "map": level, "time": when,
                                 "thumb": str(thumb) if thumb.is_file() else ""}))
        return [row for _, row in sorted(rows, key=lambda r: (-r[0], r[1]["name"]))]


# ---------------------------------------------------------------- settings

def console_settings(path):
    """Private/settings.json as Source console lines. Bad values are skipped."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        items = data.items()
    except (OSError, ValueError, AttributeError):
        return []
    data = dict(items)
    lines = []
    sensitivity = data.get("sensitivity")
    if (isinstance(sensitivity, (int, float)) and not isinstance(sensitivity, bool)
            and math.isfinite(sensitivity) and sensitivity > 0):
        lines.append(f"sensitivity {min(max(float(sensitivity), 0.1), 20.0):.3f}")
    if isinstance(data.get("invert_y"), bool):
        lines.append(f"m_pitch {-0.022 if data['invert_y'] else 0.022}")
    return lines


# ---------------------------------------------------------------- state machine

class Launcher:
    """Menu state machine. All processes are behind ``procs`` (see Procs)."""

    def __init__(self, procs, store, settings_path, session, clock=time.monotonic, load_patch=True,
                 preload_new=True, warm_source=False):
        self.procs = procs
        self.store = store
        self.settings_path = settings_path
        self.session = Path(session)
        self.clock = clock
        self.load_patch = load_patch
        self.preload_new = preload_new
        self.warm_source = warm_source
        self.seen = set()
        self.ack = 0
        self.message = ""
        self.ue_ready = False
        self.done = False
        self.exit_code = 0
        self.published = None
        self.queue = []          # console command groups waiting for the key press
        self.started = clock()
        self.boots = 0
        self.chosen = False      # the player asked for this game
        self.intro = False       # UE still shows the intro film
        self.menu = True         # main menu is on top
        self._no_source()

    def _no_source(self):
        self.source = False      # process exists
        self.standby = False     # warm SLR waiting for new/load without GPU load
        self.ready = False       # Source reported a controllable view at least once
        self.preload = False     # untouched new game waiting behind the menu
        self.pending = None      # ("load", name) or ("new",) until Source is ready
        self.loading = False
        self.want_pause = None   # True/False until observed
        self.flight = None       # (target, time) of a "pause" toggle not yet confirmed
        self.switch = None       # load/map command group still waiting to be sent
        self.queue = []
        self.observed = "loading"
        self.waiting_since = 0.0
        self.saving = None

    # ----- commands

    def packet(self, raw, addr):
        if addr[0] != "127.0.0.1" or len(raw) != MN01.size:
            return
        magic, number, command, name = MN01.unpack(raw)
        if magic != b"MN01" or not NEW <= command <= NEW_INTRO:
            return
        if number in self.seen:
            self.publish(force=True)
            return
        name, _, rest = name.partition(b"\0")
        try:
            name = name.decode("ascii")
        except UnicodeDecodeError:
            name = "?"
        self.seen.add(number)
        self.ack = number
        self.command(command, name)
        self.publish(force=True)

    def command(self, command, name):
        self.message = ""
        if command in (NEW, CONTINUE, LOAD, MAIN_MENU):
            self.intro = False
        if command == NEW_INTRO:
            self.intro = True
            self.new_game(name)
        elif command == NEW:
            self.new_game(name)
        elif command == CONTINUE:
            saves = self.store.listing()
            if not saves:
                self.message = "Brak zapisów do wczytania."
            else:
                self.load(saves[0]["name"])
        elif command == LOAD:
            self.load(name)
        elif command == SAVE:
            self.save(name)
        elif command == RESUME:
            if self.chosen:
                if self.intro:
                    self.intro = False
                    # Carries the volume back (Procs.send).
                    self.queue.append(["sv_autosave 1"])
                self.menu = False
                self.pause(False)
        elif command == PAUSE:
            if self.chosen:
                self.pause(True)
        elif command == MAIN_MENU:
            self.menu = True
            if self.chosen:
                self.pause(True)
        elif command == EXIT:
            self.shutdown()
        elif command == SETTINGS:
            lines = console_settings(self.settings_path)
            if self.source and lines:
                self.queue.append(lines)

    def new_game(self, difficulty="normal"):
        if difficulty not in DIFFICULTY:
            difficulty = "normal"
        self.procs.difficulty = difficulty
        log_timing(self.session, "click_new", f"source={int(self.source)} standby={int(self.standby)} preload={int(self.preload)}")
        self.chosen = True
        self.menu = False
        if self.preload and difficulty != "normal":
            # The map behind the menu already runs as normal: start it again.
            self.preload = False
            self.store.release(adopt=False)
        if not self.source:
            self.boot("new")
        elif self.standby:
            if self.procs.source_exit() is None and self.procs.activate_standby(
                    "new", None, ["sv_autosave 1"] + console_settings(self.settings_path) + self._muted()):
                self.standby = False
                self.loading = True
                self.waiting_since = self.clock()
            else:
                self.procs.stop_source()
                self.boot("new")
        elif self.preload:
            # Adopt the game that is already loaded (or still loading) behind the menu.
            self.preload = False
            self.store.release(adopt=True)
            # The preload is paused and silent; with the intro it stays so.
            if not self.intro:
                self.queue.append(["sv_autosave 1"])
            if self.ready:
                self.pause(self.intro)
            else:
                self.loading = True
                self.want_pause = None
        elif self.ready:
            self._switch(["sv_autosave 1"] + self._muted() + self._new_lines())
        else:
            self.pending = ("new",)
            self.loading = True

    def _new_lines(self):
        easy, hard = DIFFICULTY[self.procs.difficulty]
        return [f"mm_game_easy_difficulty {easy}", f"mm_game_hard_difficulty {hard}", *NEW_GAME]

    def _muted(self):
        return self.procs.mute() if self.intro else []

    def load(self, name):
        rows = {row["name"]: row for row in self.store.listing()}
        if name not in rows:
            self.message = "Nie ma takiego zapisu."
            return
        if rows[name]["map"] == "L00" and not self.load_patch:
            self.message = "Zapis z L00 wymaga łaty Bridge/launcher.patch (campaign.py)."
            return
        log_timing(self.session, "click_load", f"name={name} map={rows[name]['map']} source={int(self.source)} standby={int(self.standby)}")
        was_preload, self.preload = self.preload, False
        if was_preload:
            self.store.release(adopt=False)
        self.chosen = True
        self.menu = False
        if not self.source:
            self.boot("load", name)
        elif self.standby:
            if self.procs.source_exit() is None and self.procs.activate_standby(
                    "load", name, ["sv_autosave 1"] + console_settings(self.settings_path)):
                self.standby = False
                self.loading = True
                self.waiting_since = self.clock()
            else:
                self.procs.stop_source()
                self.boot("load", name)
        elif self.ready:
            self._switch(["sv_autosave 1", "load " + name])
        else:
            self.pending = ("load", name)
            self.loading = True

    def _switch(self, lines):
        self.queue = [group for group in self.queue if group != ["pause"]]
        self.queue.append(lines)
        self.switch = lines
        self.loading = True
        self.waiting_since = self.clock()
        self.want_pause = None
        self.flight = None
        # The old "playing" must not end the loading state.
        self.procs.write_state("loading")
        self.observed = "loading"

    def save(self, name):
        if not (self.chosen and self.ready and not self.loading):
            self.message = "Najpierw rozpocznij grę."
            return
        existing = {row["name"] for row in self.store.listing()}
        if not name:
            name = "ashen_" + time.strftime("%Y%m%d_%H%M%S")
            while name in existing:
                name += "_1"
        elif name != "quick" and not (name in existing and name.startswith("ashen_")):
            self.message = "Można nadpisać tylko własny zapis."
            return
        self.store.sync(force=True)
        self.queue.append(["save " + name])
        kept = self.store.current / (name + ".sav")
        self.saving = (kept, self.store.stamp(kept) if kept.is_file() else None)
        self.message = "Zapisywanie..."

    def pause(self, value):
        self.want_pause = value

    # ----- processes

    def boot(self, mode, name=None):
        self._no_source()
        self.boots += 1
        if mode == "new" and not self.chosen:
            self.preload = True
            self.procs.difficulty = "normal"
            self.store.hold()
        lines = ["sv_autosave " + ("0" if self.preload else "1")] + console_settings(self.settings_path)
        if mode == "new" and self.intro:
            lines += self._muted()
        self.source = True
        self.loading = True
        self.waiting_since = self.clock()
        log_timing(self.session, "boot_source", f"boot={self.boots} mode={mode} name={name or ''}")
        self.procs.start_source(self.boots, name if mode == "load" else None, lines)

    def boot_standby(self):
        """Pre-warm Gamescope + SLR behind the menu."""
        self._no_source()
        self.boots += 1
        self.source = True
        self.standby = True
        self.loading = False
        self.waiting_since = self.clock()
        log_timing(self.session, "warm_start", f"boot={self.boots}")
        self.procs.start_standby(self.boots)

    def source_lost(self, why):
        self.procs.stop_source()
        self.store.release(adopt=False)
        self.store.sync(force=True)
        self._no_source()
        self.chosen = False
        self.menu = True
        self.message = why + " Ostatni zapis: wybierz „Kontynuuj”."

    def shutdown(self, message=""):
        if self.done:
            return
        self.done = True
        self.message = message
        try:
            self.procs.stop_source()
            self.store.release(adopt=False)
            self.store.sync(force=True)
        finally:
            self.procs.stop_ue()

    # ----- tick

    def step(self):
        if self.done:
            return
        now = self.clock()
        code = self.procs.ue_exit()
        if code is not None:
            if code:
                self.exit_code = code
                self.shutdown(f"UE zakończyło się błędem (kod {code}). Zapisy są zachowane.")
            else:
                self.shutdown()
            return
        if not self.ue_ready:
            if self.procs.ue_is_ready():
                self.ue_ready = True
                log_timing(self.session, "ue_ready")
                # A pending load would otherwise wait for the full L00 intro.
                if self.preload_new and not self.source:
                    self.boot("new")
                elif self.warm_source and not self.source:
                    self.boot_standby()
            elif now - self.started > UE_TIMEOUT:
                self.exit_code = 4
                self.shutdown("UE nie uruchomiło się w wyznaczonym czasie.")
                return
        if self.source:
            code = self.procs.source_exit()
            if code is not None:
                if self.standby:
                    # Standby failed silently before any user choice; fall back to normal boot on click.
                    log_timing(self.session, "warm_exited", f"code={code}")
                    self.procs.stop_source()
                    self._no_source()
                else:
                    self.source_lost(f"Gra Source zakończyła się nieoczekiwanie (kod {code}).")
            elif not self.standby:
                if (self.loading or not self.ready) and now - self.waiting_since > SOURCE_TIMEOUT:
                    self.source_lost("Gra Source nie odpowiada.")
                else:
                    self.observe(now)
        self.quick_missing()
        self.store.sync()
        if self.saving:
            kept, before = self.saving
            if kept.is_file() and self.store.stamp(kept) != before:
                self.message = "Zapisano."
                self.saving = None
        self.publish()

    def quick_missing(self):
        """F9 without a quick save loads the newest one, as the screens promise."""
        flag = self.session / "quick-missing"
        if not flag.exists():
            return
        flag.unlink(missing_ok=True)
        if (os.getenv("RB_F9_LATEST") == "0" or not self.chosen or self.menu
                or not self.source or not self.ready or self.loading):
            return
        self.command(CONTINUE, "")

    def observe(self, now):
        state = self.procs.read_state()
        if state:
            self.observed = state
        if self.observed == "unsupported":
            self.message = "Ta mapa nie jest jeszcze obsługiwana."
        if self.observed in ("playing", "paused") and self.switch is None:
            first = not self.ready
            self.ready = True
            if self.pending:
                pending, self.pending = self.pending, None
                if pending[0] == "load":
                    self._switch(["sv_autosave 1", "load " + pending[1]])
                else:
                    self._switch(["sv_autosave 1"] + self._muted() + self._new_lines())
            else:
                self.loading = False
                if first and self.preload:
                    self.pause(True)
        if self.intro and self.observed == "playing" and not self.loading and self.want_pause is None:
            self.pause(True)
        if self.observed == "loading" and self.ready and not self.loading:
            self.loading = True   # F9, level change
            self.waiting_since = now
        self._drive_pause(now)
        if self.queue and self.ready and self.procs.send(self.queue[0]):
            if self.queue.pop(0) is self.switch:
                self.switch = None

    def _drive_pause(self, now):
        # "pause" toggles: one at a time, and only from the opposite state.
        if not self.ready or self.loading:
            return
        if self.flight:
            target, sent = self.flight
            if self.observed == ("paused" if target else "playing"):
                self.flight = None
            elif now - sent > PAUSE_TIMEOUT:
                self.flight = self.want_pause = None
                self.message = "Gra nie potwierdziła pauzy."
            return
        if self.want_pause is None:
            return
        if self.observed == ("paused" if self.want_pause else "playing"):
            self.want_pause = None
        elif self.observed in ("playing", "paused") and not self.queue:
            self.queue.append(["pause"])
            self.flight = (self.want_pause, now)

    # ----- menu.json

    def state(self):
        if self.done:
            return "error" if self.exit_code else "menu"
        if not self.ue_ready:
            return "starting"
        if self.menu:
            return "menu"
        if not self.source:
            return "menu"
        if self.loading or not self.ready:
            return "loading"
        if self.intro:
            return "paused"
        if self.want_pause is not None:
            return "paused" if self.want_pause else "playing"
        return "paused" if self.observed == "paused" else "playing"

    def publish(self, force=False):
        if not self.session.is_dir():
            return
        data = {"ack": self.ack, "state": self.state(), "message": self.message,
                "saves": self.store.listing()}
        if data == self.published and not force:
            return
        tmp = self.session / "menu.json.tmp"
        tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, self.session / "menu.json")
        self.published = data


# ---------------------------------------------------------------- real processes

class Procs:
    """Own UE and Gamescope process groups. Nothing else is ever signalled."""

    def __init__(self, root, host, session_id, bridge_dll=None):
        self.difficulty = "normal"
        self.root = Path(root)
        self.host = Path(host)
        self.id = session_id
        self.session = self.root / "Runs" / session_id
        self.bridge_dll = str(bridge_dll) if bridge_dll else ""
        self.ue = None
        self.gamescope = None
        self.source_log = None
        self.restore_volume = None

    def env(self, **extra):
        env = dict(os.environ)
        for key in list(env):
            if key.startswith(("RB_TEST_", "RB_PROBE_", "RB_LITE", "RB_CHAPTER_PROBE", "RB_BOT")):
                del env[key]
        env.update(RB_PLAY="1", RB_CAMPAIGN="1", RB_MANUAL_L00="1", RB_VERIFY="0", RB_LAUNCHER="1",
                   RB_ANIM=env.get("RB_ANIM", "1"), RB_RUN=self.id, RB_SESSION=str(self.session),
                   RB_DESKTOP=os.environ["DISPLAY"], **extra)
        return env

    def start_ue(self):
        self.ue = subprocess.Popen(["bash", str(self.root / "ashen"), "play-render"],
                                   env=self.env(), start_new_session=True)

    def ue_exit(self):
        return self.ue.poll()

    def ue_is_ready(self):
        try:
            return "READY live" in (self.session / "report").read_text(errors="replace")
        except OSError:
            return False

    def start_source(self, number, load, boot_lines):
        for name in ("stop-input", "press", "launch-cmd"):
            (self.session / name).unlink(missing_ok=True)   # own flag files only
        self.write_state("loading")
        # Only the unchosen L00 preload starts with autosave disabled.
        self.restore_volume = None
        preload = "sv_autosave 0" in boot_lines
        if preload or "volume 0" in boot_lines:   # preload or new game behind the intro
            self.restore_volume = self.configured_volume()
            if preload:
                boot_lines = [*boot_lines, "volume 0"]
        (self.session / "boot.cfg").write_text("".join(line + "\n" for line in boot_lines))
        self.source_log = open(self.session / "source.log", "ab")
        extra = dict(RB_SAVE=load or "new", RB_GENERATION_BASE=str((number - 1) * 1000),
                     RB_LAUNCHER_PID=str(os.getpid()))
        extra["RB_DIFFICULTY"] = self.difficulty
        if self.bridge_dll:
            extra["RB_BRIDGE_DLL"] = self.bridge_dll
        env = self.env(**extra)
        log_timing(self.session, "gamescope_spawn", f"boot={number} save={extra['RB_SAVE']}")
        self.gamescope = subprocess.Popen(
            ["gamescope", "--backend", "headless", "-w", "1280", "-h", "720", "-W", "1280", "-H", "720",
             "-r", "60", "--", "env", "-u", "WAYLAND_DISPLAY", "SDL_VIDEODRIVER=x11",
             "bash", str(self.root / "Bridge/game.sh"), "host", f"{self.id}_{number}", "1280"],
            env=env, stdout=self.source_log, stderr=subprocess.STDOUT, start_new_session=True)

    def start_standby(self, number):
        for name in ("stop-input", "press", "launch-cmd"):
            (self.session / name).unlink(missing_ok=True)
        self.restore_volume = None
        self.source_log = open(self.session / "source.log", "ab")
        extra = dict(RB_SAVE="standby", RB_GENERATION_BASE=str((number - 1) * 1000),
                     RB_LAUNCHER_PID=str(os.getpid()))
        if self.bridge_dll:
            extra["RB_BRIDGE_DLL"] = self.bridge_dll
        env = self.env(**extra)
        log_timing(self.session, "gamescope_spawn", f"boot={number} save=standby")
        self.gamescope = subprocess.Popen(
            ["gamescope", "--backend", "headless", "-w", "1280", "-h", "720", "-W", "1280", "-H", "720",
             "-r", "60", "--", "env", "-u", "WAYLAND_DISPLAY", "SDL_VIDEODRIVER=x11",
             "bash", str(self.root / "Bridge/game.sh"), "host", f"{self.id}_{number}", "1280"],
            env=env, stdout=self.source_log, stderr=subprocess.STDOUT, start_new_session=True)

    def mute(self):
        """Lines that silence Source; the next send with sv_autosave 1 restores it."""
        self.restore_volume = self.restore_volume or self.configured_volume()
        return ["volume 0"]

    def configured_volume(self):
        if os.getenv("RB_SOUND") != "0":   # same level as Bridge/sound.sh
            return "volume " + (os.getenv("RB_VOLUME") or "1")
        config = (self.root / "Bridge/play.cfg").read_text().splitlines()
        return next((line for line in reversed(config) if line.startswith("volume ")), "volume 0.35")

    def activate_standby(self, mode, load, boot_lines):
        if self.gamescope is None or self.gamescope.poll() is not None:
            return False
        self.write_state("loading")
        (self.session / "boot.cfg").write_text("".join(line + "\n" for line in boot_lines))
        cmd = f"new {self.difficulty}\n" if mode == "new" else f"load {load}\n"
        tmp = self.session / "launch-cmd.tmp"
        tmp.write_text(cmd, encoding="utf-8")
        os.replace(tmp, self.session / "launch-cmd")
        log_timing(self.session, "standby_activate", f"mode={mode} name={load or ''}")
        return True

    def source_exit(self):
        return None if self.gamescope is None else self.gamescope.poll()

    def stop_source(self):
        proc, self.gamescope = self.gamescope, None
        if proc is None:
            return
        if proc.poll() is None:
            (self.session / "stop-input").touch()
            if not wait(proc, 25):
                killed = not end_group(proc, 15)
                if killed:
                    # Only our own sandbox prefix; game.sh held its lock until now.
                    self.kill_wine()
        if self.source_log is not None:
            self.source_log.close()
            self.source_log = None

    def kill_wine(self):
        server = Path.home() / ".local/share/Steam/steamapps/common/Proton - Experimental/files/bin/wineserver"
        if server.is_file():
            subprocess.run([str(server), "-k"], env={**os.environ, "WINEPREFIX": str(self.host / "compat/pfx")},
                           timeout=20, check=False)

    def stop_ue(self):
        if self.ue is None or self.ue.poll() is not None:
            return
        if self.session.is_dir():
            (self.session / "source-ended").touch()
        if not wait(self.ue, 20):
            end_group(self.ue, 10)

    def read_state(self):
        try:
            return (self.session / "source-state").read_text().strip()
        except OSError:
            return ""

    def write_state(self, value):
        if self.session.is_dir():
            tmp = self.session / "source-state.launcher"
            tmp.write_text(value)
            os.replace(tmp, self.session / "source-state")

    def send(self, lines):
        flag = self.session / "press"
        cfg = self.host / "game/mm/cfg/ashen_cmd.cfg"
        if flag.exists() or cfg.is_symlink():
            return False
        if self.restore_volume and "sv_autosave 1" in lines and "volume 0" not in lines:
            lines = [self.restore_volume, *lines]
            self.restore_volume = None
        cfg.write_text("".join(line + "\n" for line in lines))
        flag.touch()
        return True


def wait(proc, seconds):
    try:
        proc.wait(seconds)
        return True
    except subprocess.TimeoutExpired:
        return False


def end_group(proc, seconds):
    """TERM then KILL the group this launcher created. False if KILL was needed."""
    for sig, clean in ((signal.SIGTERM, True), (signal.SIGKILL, False)):
        try:
            os.killpg(proc.pid, sig)
        except ProcessLookupError:
            return True
        if wait(proc, seconds):
            return clean
    return False


def press(key):
    """Runs inside Gamescope (called by game.sh): one key to the private display."""
    import ctypes as C
    display = os.environ["DISPLAY"]
    if not display.startswith(":") or display.split(".")[0] == os.environ["RB_DESKTOP"].split(".")[0]:
        raise SystemExit("Expected an isolated Gamescope display")
    x, xt = C.CDLL("libX11.so.6"), C.CDLL("libXtst.so.6")
    x.XOpenDisplay.restype = C.c_void_p
    d = C.c_void_p(x.XOpenDisplay(None))
    if not d:
        raise SystemExit("Cannot open Gamescope display")
    code = x.XKeysymToKeycode(d, x.XStringToKeysym(key.encode()))
    for down in (1, 0):
        xt.XTestFakeKeyEvent(d, code, down, 0)
        x.XFlush(d)
        time.sleep(0.02 if os.getenv("RB_SOURCE_FAST") != "0" else 0.05)
    x.XCloseDisplay(d)


# ---------------------------------------------------------------- requirements

def busy_ports():
    busy = []
    for port in PORTS:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            try:
                s.bind(("127.0.0.1", port))
            except OSError:
                busy.append(port)
    return busy


def free_vram():
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=memory.free", "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=15, check=True).stdout
        return int(out.split()[0])
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        return None


def locked(path):
    import fcntl
    try:
        with open(path, "a") as f:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return False
    except BlockingIOError:
        return True
    except OSError:
        return False


def game_running():
    return subprocess.run(["pgrep", "-ix", "mm.exe"], capture_output=True, check=False).returncode == 0


def build_plugin(root, destination=None):
    """Reuse a verified build across launches. Never depend on a shared Bridge.dll."""
    variant = os.getenv("RB_ANIM") or "1"
    if variant not in ("0", "1"):
        return False
    cache = root / "Runs/bridge-cache" / variant
    try:
        cache.mkdir(parents=True, exist_ok=True)
        headers = sorted(path.name for path in (root / "Bridge").glob("*.h"))
        sources = {name: (root / "Bridge" / name).read_bytes() for name in ("bridge.cpp", "build.sh", *headers)}
        key = hashlib.sha256(variant.encode())
        for data in sources.values():
            key.update(hashlib.sha256(data).digest())
        for tool in ("clang-cl", "lld-link", "llvm-dlltool"):
            path = Path(shutil.which(tool) or tool).resolve()
            key.update(str((path, path.stat().st_mtime_ns, path.stat().st_size)).encode())
        dll, stamp = cache / "bridge.dll", cache / "stamp"

        def signature(data):
            return (key.hexdigest() + " " + hashlib.sha256(data).hexdigest()).encode()

        try:
            data = dll.read_bytes()
            valid = data and stamp.read_bytes() == signature(data)
        except FileNotFoundError:
            valid = False
        if not valid or (os.getenv("RB_BRIDGE_REBUILD") == "1" and destination is None):
            with tempfile.TemporaryDirectory(dir=cache) as folder:
                work = Path(folder)
                for name, content in sources.items():
                    (work / name).write_bytes(content)
                subprocess.run(["bash", "build.sh"], cwd=work, check=True,
                               env={**os.environ, "RB_ANIM": variant})
                data = (work / "bridge.dll").read_bytes()
                if not data:
                    return False
                (work / "stamp").write_bytes(signature(data))
                os.replace(work / "bridge.dll", dll)
                os.replace(work / "stamp", stamp)
            print("Bridge: build", variant, flush=True)
        else:
            print("Bridge: cache", variant, flush=True)
        if destination is not None:
            destination.write_bytes(data)
        return True
    except (OSError, subprocess.CalledProcessError) as error:
        print(error, file=sys.stderr)
        return False


def requirements(root, env, ports=busy_ports, vram=free_vram, running=game_running,
                 which=shutil.which, build=build_plugin):
    """All missing things at once, in Polish. Empty list: ready to start."""
    root, problems = Path(root), []
    if not env.get("DISPLAY"):
        problems.append("Brak sesji graficznej (DISPLAY).")
    host = Path(env.get("RB_HOST") or "/nonexistent")
    if not (host / ".ashen-l00-sandbox").is_file():
        problems.append("Brak kopii gry ze znacznikiem .ashen-l00-sandbox (ustaw RB_HOST w .local.sh).")
    else:
        for part in ("game/mm.exe", "game/mm/SAVE", "game/mm/cfg", "game/bin/addons/bridge.dll", "compat/pfx"):
            path = host / part
            if not path.exists() or path.resolve() != path.absolute():
                problems.append(f"Kopia gry jest niekompletna albo zawiera link: {part}.")
        for cfg in sorted((root / "Bridge/cfg").glob("*.cfg")):
            other = host / "game/mm/cfg" / cfg.name
            if not other.is_file() or other.read_bytes() != cfg.read_bytes():
                problems.append(f"Plik {cfg.name} w kopii gry różni się od Bridge/cfg.")
        if not (host / "game/d3d9.dll").is_file() and not (host / "local/rb-remix.dll").is_file():
            problems.append("W kopii gry brakuje d3d9.dll.")
        if locked(host / "lock"):
            problems.append("Kopia gry jest zajęta przez inny start.")
    missing = [t for t in ("gamescope", "clang-cl", "lld-link", "llvm-dlltool") if not which(t)]
    if missing:
        problems.append("Brak programów: " + ", ".join(missing) + ".")
    if missing or not build(root):
        problems.append("Nie można przygotować wtyczki bridge.dll.")
    ue = env.get("UE_ROOT")
    if not ue or not os.access(Path(ue) / "Engine/Binaries/Linux/UnrealEditor", os.X_OK):
        problems.append("Nie znaleziono Unreal Engine (ustaw UE_ROOT w .local.sh).")
    module = root / "Unreal/Binaries/Linux/libUnrealEditor-Ashen02.so"
    code = [p for p in (root / "Unreal/Source").rglob("*") if p.suffix in (".cpp", ".h", ".cs")]
    if not module.is_file():
        problems.append("Moduł UE nie jest zbudowany (./ashen build).")
    elif code and module.stat().st_mtime < max(p.stat().st_mtime for p in code):
        problems.append("Moduł UE jest starszy niż kod (./ashen build).")
    for part in ("Private/index.json", "Private/poses.json", "Private/L01_A", "Unreal/Content/Lab"):
        if not (root / part).exists():
            problems.append(f"Brak przygotowanych zasobów: {part}.")
    taken = ports()
    if taken:
        problems.append("Zajęte porty UDP: " + ", ".join(map(str, taken)) + ". Zamknij poprzednią grę.")
    free = vram()
    if free is None:
        problems.append("Nie można sprawdzić karty graficznej (nvidia-smi).")
    elif free < MIN_FREE_VRAM_MIB:
        problems.append(f"Karta graficzna jest zajęta: wolne {free} MiB, potrzeba {MIN_FREE_VRAM_MIB} MiB.")
    if locked(root / "Runs/ue.lock"):
        problems.append("Projekt UE jest już uruchomiony (Runs/ue.lock).")
    if running():
        problems.append("Gra Dark Messiah jest już otwarta.")
    return problems


def tell(title, text):
    """Visible without a terminal (start from the .desktop file)."""
    print(f"{title}\n{text}", file=sys.stderr, flush=True)
    if sys.stderr.isatty():
        return
    for command in (["kdialog", "--title", title, "--error", text],
                    ["zenity", "--error", "--title", title, "--text", text],
                    ["notify-send", "-u", "critical", title, text]):
        if shutil.which(command[0]):
            subprocess.run(command, check=False)
            return


def main():
    problems = requirements(ROOT, os.environ)
    if problems:
        tell("Ashen Reborn — nie można uruchomić", "\n".join("• " + p for p in problems))
        return 2
    host = Path(os.environ["RB_HOST"]).resolve()
    (ROOT / "Runs").mkdir(exist_ok=True)
    session_id = f"play_{time.strftime('%Y%m%d_%H%M%S')}_{os.getpid()}"
    session = ROOT / "Runs" / session_id
    store = SaveStore(host / "game/mm/SAVE", ROOT / "Private/saves")
    store.restore()
    patched = "RB_LAUNCHER" in (ROOT / "Bridge/campaign.py").read_text(encoding="utf-8")
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind(("127.0.0.1", MENU_PORT))
    procs = Procs(ROOT, host, session_id, bridge_dll=ROOT / "Runs/bridge-cache" / (os.getenv("RB_ANIM") or "1") / "bridge.dll")
    # Decide after restoring saves. CONTINUE/LOAD still revalidate at click time.
    policy = os.getenv("RB_PRELOAD_NEW", "auto")
    preload = policy == "1" or (policy == "auto" and not store.listing())
    warm = (not preload) and os.getenv("RB_SOURCE_WARM", "0") == "1"
    launcher = Launcher(procs, store, ROOT / "Private/settings.json", session,
                        load_patch=patched, preload_new=preload, warm_source=warm)

    def stop(*_):
        raise KeyboardInterrupt

    for sig in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, stop)
    print(f"Ashen Reborn: Runs/{session_id}/", flush=True)
    try:
        procs.start_ue()
        while not launcher.done:
            fast_poll = 0.02 if os.getenv("RB_SOURCE_FAST") != "0" else 0.1
            sock.settimeout(fast_poll if launcher.loading or not launcher.ue_ready else 0.2)
            try:
                launcher.packet(*sock.recvfrom(256))
            except socket.timeout:
                pass
            launcher.step()
    except KeyboardInterrupt:
        pass
    finally:
        for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
            signal.signal(sig, signal.SIG_IGN)
        launcher.shutdown()
        launcher.publish()
        sock.close()
    if launcher.exit_code:
        tell("Ashen Reborn", launcher.message)
    return launcher.exit_code


if __name__ == "__main__":
    if sys.argv[1:2] == ["press"]:
        press(sys.argv[2])
    elif sys.argv[1:2] == ["plugin"]:
        sys.exit(0 if build_plugin(ROOT, Path(sys.argv[2])) else 1)
    else:
        sys.exit(main())
