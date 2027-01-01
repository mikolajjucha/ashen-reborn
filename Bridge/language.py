"""Language of the game's texts: RB_LANG=pl|en, else the menu setting, else pl.

    language.py current          print pl or en (used by ./ashen)
    language.py on <game>        lay Private/Polski over the marked game copy
    language.py off <game>       remove exactly those files again

Source takes the first match of its search paths, and ashen_r2 comes before the
VPKs (gameinfo.txt). So the translated files go to ashen_r2/resource under the
names of the English ones: %language% stays "english", the voices stay English,
and the archives and the Steam installation are not touched. Files that were
there before are never overwritten.
"""
import json
import os
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TEXTS = ROOT / "Private/Polski/resource"
SETTINGS = ROOT / "Private/settings.json"
LIST = "ashen-polski.json"


def current(env=os.environ, settings=SETTINGS):
    wanted = env.get("RB_LANG")
    if wanted not in ("pl", "en"):
        try:
            wanted = json.loads(Path(settings).read_text(encoding="utf-8")).get("language")
        except (OSError, ValueError, AttributeError):
            wanted = None
    return "en" if wanted == "en" else "pl"


def target(game):
    game = Path(game).resolve()
    folder = game / "ashen_r2"
    if not (game.parent / ".ashen-l00-sandbox").is_file() or folder.is_symlink() or not folder.is_dir():
        raise SystemExit("language.py: to nie jest oznaczona kopia gry")
    if (folder / "resource").is_symlink():
        raise SystemExit("language.py: resource jest dowiązaniem")
    return folder / "resource"


def off(game):
    """Also heals a copy whose last session was killed."""
    folder = target(game)
    try:
        names = json.loads((folder / LIST).read_text(encoding="utf-8"))
    except OSError:
        return 0
    for name in names:
        path = folder / name
        if ".." not in Path(name).parts and not Path(name).is_absolute():
            path.unlink(missing_ok=True)
    (folder / LIST).unlink()
    for path in (folder / "english", folder):
        try:
            path.rmdir()
        except OSError:
            pass    # missing, or holds someone else's files
    return len(names)


def on(game, texts=TEXTS):
    off(game)
    folder = target(game)
    names = sorted(str(p.relative_to(texts)) for p in Path(texts).rglob("*.txt"))
    if not names:
        print("Ostrzeżenie: brak Private/Polski, teksty gry po angielsku (Tools/polski/buduj.py).")
        return 0
    taken = [name for name in names if (folder / name).exists()]
    if taken:
        print("Ostrzeżenie: w kopii gry są już inne pliki, pomijam:", ", ".join(taken))
        names = [name for name in names if name not in taken]
    folder.mkdir(exist_ok=True)
    temp = folder / (LIST + ".tmp")
    temp.write_text(json.dumps(names), encoding="utf-8")
    os.replace(temp, folder / LIST)    # listed before the first copy: a kill leaves nothing unknown
    for name in names:
        (folder / name).parent.mkdir(exist_ok=True)
        shutil.copyfile(Path(texts) / name, folder / name)
    return len(names)


if __name__ == "__main__":
    action = sys.argv[1]
    if action == "current":
        print(current())
    elif action == "off" or current() == "en":
        print("language en, usunięte pliki:", off(sys.argv[2]))
    else:
        print("language pl, pliki:", on(sys.argv[2]))
