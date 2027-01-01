"""Map of this run for chapter.py, the l01_* tools and the sky.

RB_MAP, or the first argument of their .sh; l01_a when absent. The table of
all maps is Bridge/maps.h; to add a map, add its row there.
"""
import os
import sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[1] / "Bridge"))
from levels import LEVELS  # noqa: E402

# map: prefix of its files and of its Private/ and /Game/ folders
# (L00 has its own, older tools)
TAGS = {level.name.lower(): level.tag for level in LEVELS[1:]}
# The maps ported after L01_A and L02_A (Tools/map_all.py).
OTHERS = list(TAGS)[2:]
MAP = os.environ.get("RB_MAP", "l01_a").lower()
if MAP not in TAGS:
    raise SystemExit(f"Nieznana mapa {MAP}; znane: {', '.join(TAGS)}")
TAG = TAGS[MAP]
NAME = MAP.upper()

if __name__ == "__main__":
    print(TAG)
