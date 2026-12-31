"""Cutscene detection for record.py without touching the movie itself.

The probe answers one question: is ``game/mm/media/cutscene_phenrig_briefing.bik``
inside the marked RB_HOST copy currently held open by a process from this
session's own launch tree? Every other film of the original has the same
question; ``name`` tells which one is open. host.sh exports that tree root as RB_LAUNCH_PID.
Detection is /proc-only: the walk follows ``children`` files of the launch
tree (never unrelated processes), a dead or reused root pid is refused, and a
hit requires an fd symlink that resolves to the exact movie path. Nothing is
guessed from timing or camera position, the movie is never read or copied,
and without a confirmed open file the caller keeps showing no-signal.
"""
from __future__ import annotations

import os
from pathlib import Path

MARKER = ".ashen-l00-sandbox"
MOVIE = Path("game/mm/media/cutscene_phenrig_briefing.bik")
# The films maps play on a level change (trigger_changelevel "videofile").
FILMS = ("cutscene_phenrig_briefing", "cutscene_dinner", "cutscene_phenrig_briefing_demonic",
         "cutscene_boat_nightmare", "death", "altar_leanna", "altar_xana", "zig_leanna",
         "zig_xana", "Intro")


def _ppid(pid: int) -> int:
    """Parent pid from /proc/<pid>/stat; comm may contain spaces or parens."""
    try:
        data = Path(f"/proc/{pid}/stat").read_text()
    except (OSError, ValueError):
        return 0
    fields = data.rsplit(")", 1)[1].split()
    return int(fields[1]) if len(fields) > 1 else 0


def _ancestry(pid: int) -> set[int]:
    """Pids from pid up to init, reading only that chain's own stat files."""
    chain: set[int] = set()
    while pid > 1 and pid not in chain:
        chain.add(pid)
        pid = _ppid(pid)
    return chain


def _children(pid: int) -> list[int]:
    """Child pids reported by every thread of pid via /proc children files."""
    found: list[int] = []
    try:
        tasks = os.listdir(f"/proc/{pid}/task")
    except OSError:
        return found
    for tid in tasks:
        try:
            found += [int(v) for v in Path(f"/proc/{pid}/task/{tid}/children").read_text().split()]
        except (OSError, ValueError):
            continue
    return found


class FilmProbe:
    """Rate-limited check that the cutscene file is open in our own tree."""

    def __init__(self, root_pid, host, interval: float = .25) -> None:
        self.root_pid = int(root_pid)
        self.host = Path(host)
        self.interval = float(interval)
        self.active = False
        self.last = 0.0
        self.denied = 0
        self.paths: dict[str, str] = {}
        self.name: str | None = None
        self.reason = self._configure()

    def _configure(self) -> str | None:
        """Refuse to run outside the marked copy or without a usable /proc."""
        if not Path("/proc").is_dir():
            return "no /proc filesystem"
        if self.root_pid <= 1:
            return "launch pid is not a dedicated session root"
        if not (self.host / MARKER).is_file():
            return f"{self.host} is not the marked RB_HOST copy"
        self.paths = {os.path.realpath(self.host / MOVIE.parent / (f + ".bik")): f.lower()
                      for f in FILMS}
        return None

    def _tree(self) -> set[int] | None:
        """Pids rooted at the launch pid, or None when it is not our launch."""
        if self.root_pid not in _ancestry(os.getpid()):
            # A dead or reused pid must never be scanned as a foreign tree.
            return None
        tree: set[int] = set()
        frontier = [self.root_pid]
        while frontier:
            pid = frontier.pop()
            if pid in tree:
                continue
            tree.add(pid)
            frontier += _children(pid)
        return tree

    def _open(self, tree: set[int]) -> bool:
        """True only when an fd symlink resolves to the exact movie path."""
        self.denied = 0
        for pid in tree:
            base = f"/proc/{pid}/fd"
            try:
                fds = os.listdir(base)
            except PermissionError:
                self.denied += 1
                continue
            except OSError:
                continue
            for fd in fds:
                try:
                    found = self.paths.get(os.readlink(f"{base}/{fd}"))
                    if found:
                        self.name = found
                        return True
                except PermissionError:
                    self.denied += 1
                except OSError:
                    continue
        return False

    def sample(self, now: float) -> bool:
        """Current open state; the /proc walk runs at most once per interval."""
        if self.reason is not None:
            return False
        if now - self.last < self.interval:
            return self.active
        self.last = now
        tree = self._tree()
        if tree is None:
            self.reason = "launch pid left this session's ancestry"
            self.active = False
            self.denied = 0
            return False
        self.reason = None
        self.active = self._open(tree)
        return self.active
