"""Campaign maps for the bridge, the saves and the launcher, from maps.h.

The position in LEVELS is the AR04 map number. A map that is not ``ready`` has
no UE data yet: it is recognised by name, never drawn and never loaded.
``bsp`` is under RB_HOST/game.
"""
import re
from collections import namedtuple
from pathlib import Path

Level = namedtuple("Level", "name tag mark bsp ready")
ROW = re.compile(r'^ASHEN_MAP\("(\w+)",\s*"(\w+)",\s*"(\w{4})",\s*"(\w+)",\s*([01]),\s*[01],\s*[01]\)$')


def table(path=Path(__file__).resolve().with_name("maps.h")):
    rows = []
    for line in path.read_text(encoding="ascii").splitlines():
        if not line.startswith("ASHEN_MAP"):
            continue
        match = ROW.match(line.rstrip())
        if not match:
            raise ValueError(f"{path}: błędny wiersz {line!r}")
        name, tag, mark, folder, ready = match.groups()
        rows.append(Level(name, tag, mark.encode(), f"{folder}/maps/{name.lower()}.bsp", ready == "1"))
    for field in ("name", "tag", "mark"):
        if len({getattr(row, field) for row in rows}) != len(rows):
            raise ValueError(f"{path}: powtórzone pole {field}")
    if not 0 < len(rows) <= 64 or rows[0].name != "L00":
        raise ValueError(f"{path}: pierwszy wiersz to L00, najwyżej 64 mapy")
    return tuple(rows)


LEVELS = table()
NAMES = tuple(level.name for level in LEVELS)
READY = tuple(level.name for level in LEVELS if level.ready)
TAGS = {level.name: level.tag for level in LEVELS}


def tag(name):
    """L02_A -> L02, L02_B1 -> L02B1: prefix of the map's own folders."""
    return TAGS[name.upper()]


if __name__ == "__main__":  # host.sh: BSP of a map
    import sys
    print(LEVELS[NAMES.index(sys.argv[1])].bsp)
