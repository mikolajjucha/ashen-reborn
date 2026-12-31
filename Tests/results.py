#!/usr/bin/env python3
"""Weryfikuje istniejące sesje Runs/verify_* bez GPU i bez uruchamiania gry.

Użycie (po: source .local.sh; export RB_HOST):
    python3 Tests/results.py Runs/verify_... [Runs/verify_...]

Dla każdej sesji sprawdza: nazwę verify_<liczby>_<liczby>, znacznik
RB_HOST/.ashen-l00-sandbox, linię CHECK OK w sąsiednim pliku .log,
linię USER_EXIT z dodatnimi received/applied/backbuffers w report,
niepuste loading.png/playing.png/paused.png oraz w RB_HOST/runs/<id>
plik exit o treści 0 i pusty record-err. Nie czyta dużych logów UE.
Wypisuje po polsku jeden wiersz na sesję; kod wyjścia 1 przy błędzie.
"""
import os
import re
import sys
from pathlib import Path

NAME_RE = re.compile(r"^verify_(\d+)_(\d+)$")
# Dopasowanie całej pojedynczej linii: tylko poziome odstępy (spacje/taby)
# między polami; dopasowanie między wierszami jest niedozwolone.
USER_EXIT_RE = re.compile(
    r"USER_EXIT[ \t]+received=(\d+)[ \t]+applied=(\d+)[ \t]+backbuffers=(\d+)"
)
PNGS = ("loading.png", "playing.png", "paused.png")


def log_has_exact_check_ok(path: Path) -> bool:
    try:
        with path.open("rb") as fh:
            for line in fh:
                if line.rstrip(b"\r\n") == b"CHECK OK":
                    return True
    except OSError:
        return False
    return False


def report_has_valid_user_exit(path: Path) -> bool:
    try:
        text = path.read_text(errors="replace")
    except OSError:
        return False
    for line in text.splitlines():
        m = USER_EXIT_RE.fullmatch(line.strip())
        if m and all(int(v) > 0 for v in m.groups()):
            return True
    return False


def check_session(arg: str) -> tuple[bool, str]:
    session = Path(arg)
    sid = session.name
    errors: list[str] = []

    name_ok = bool(NAME_RE.match(sid))
    if not name_ok:
        errors.append("zła nazwa (oczekiwano verify_<liczby>_<liczby>)")
    if not session.is_dir():
        errors.append("brak katalogu sesji")

    rb_host_env = os.environ.get("RB_HOST", "")
    marker_ok = False
    if not rb_host_env:
        errors.append("brak zmiennej RB_HOST")
    else:
        marker_ok = (Path(rb_host_env).expanduser() / ".ashen-l00-sandbox").is_file()
        if not marker_ok:
            errors.append("brak znacznika RB_HOST/.ashen-l00-sandbox")

    log_path = session.parent / (sid + ".log")
    if not log_path.is_file():
        errors.append(f"brak pliku {log_path.name}")
    elif not log_has_exact_check_ok(log_path):
        errors.append("brak linii CHECK OK w pliku .log")

    report = session / "report"
    if not report.is_file():
        errors.append("brak pliku report")
    elif not report_has_valid_user_exit(report):
        errors.append("brak poprawnej linii USER_EXIT w report")

    for png in PNGS:
        p = session / png
        if not p.is_file() or p.stat().st_size == 0:
            errors.append(f"pusty lub brakujący {png}")

    # Ścieżki RB_HOST/runs/<id> czytaj tylko przy poprawnej nazwie sesji
    # i poprawnym znaczniku; w przeciwnym razie nie zgaduj ich lokalizacji.
    if name_ok and marker_ok:
        run_dir = Path(rb_host_env).expanduser() / "runs" / sid
        exit_file = run_dir / "exit"
        try:
            ok_exit = exit_file.is_file() and exit_file.read_text(errors="replace").strip() == "0"
        except OSError:
            ok_exit = False
        if not ok_exit:
            errors.append("RB_HOST/runs/<id>/exit nie ma treści 0")
        record_err = run_dir / "record-err"
        if not record_err.is_file() or record_err.stat().st_size != 0:
            errors.append("RB_HOST/runs/<id>/record-err nie jest pusty")

    if errors:
        return False, f"BŁĄD {sid}: {'; '.join(errors)}"
    return True, f"OK {sid}"


def main(argv: list[str]) -> int:
    if not argv:
        print("BŁĄD: brak argumentów (oczekiwane: katalogi Runs/verify_...)")
        return 1
    failed = False
    for arg in argv:
        ok, line = check_session(arg)
        print(line)
        failed = failed or not ok
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
