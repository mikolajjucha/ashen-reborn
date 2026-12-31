"""Map of this run for chapter.py, the l01_* tools and the sky.

RB_MAP, or the first argument of their .sh; l01_a when absent. To add a map,
add its row here.
"""
import os

# map: prefix of its files and of its Private/ and /Game/ folders
TAGS = {"l01_a": "L01", "l02_a": "L02"}
MAP = os.environ.get("RB_MAP", "l01_a").lower()
if MAP not in TAGS:
    raise SystemExit(f"Nieznana mapa {MAP}; znane: {', '.join(TAGS)}")
TAG = TAGS[MAP]
NAME = MAP.upper()

if __name__ == "__main__":
    print(TAG)
