"""Entity lump the game really loads for the maps ported after L02_A.

Source overrides BSP lumps with maps/<map>_l_<n>.lmp, n = 0, 1, ... until one is
missing; each file comes from the first gameinfo search path that has it,
whichever folder the BSP itself came from. L00, L01_A and L02_A keep reading
what their exporters were accepted with.
"""
import functools
import os
import struct
import sys
from pathlib import Path

KEPT = ("", "l00", "l01_a", "l02_a")


def ported_later():
    """True for the maps after L02_A, whose output may still change."""
    return os.environ.get("RB_MAP", "").lower() not in KEPT


@functools.lru_cache(maxsize=None)
def override(name=None):
    """(text of lump 0, where it came from) or None when the BSP's own lump counts."""
    name = (name or os.environ.get("RB_MAP", "")).lower()
    return None if name in KEPT else loaded(name)


@functools.lru_cache(maxsize=None)
def loaded(name):
    """The same for any map, the kept ones included: what the engine reads."""
    sys.path.insert(0, str(Path(__file__).resolve().parent / "oryginal"))
    import dane_lib

    found = None
    for index in range(128):
        rel = "maps/%s_l_%d.lmp" % (name, index)
        for folder in dane_lib.search_paths():
            path = dane_lib.GAME / folder / rel
            if path.is_file():
                raw, source = path.read_bytes(), "%s/%s" % (folder, rel)
                break
        else:
            key = "mm/" + rel
            if key not in dane_lib.vpk().files:
                break
            raw, source = dane_lib.vpk().get(key), "vpk:" + key
        offset, lump, _version, length, _revision = struct.unpack_from("<5i", raw, 0)
        if lump == 0:
            found = raw[offset:offset + length], source
    return found


def text(bsp, name=None):
    """Lump 0 of these BSP bytes, unless a .lmp file replaces it."""
    found = override(name)
    if found:
        return found[0]
    offset, size = struct.unpack_from("<ii", bsp, 8)
    return bsp[offset:offset + size]


def map_entities(name):
    """dane_lib.map_entities for the maps the game reads differently."""
    found = override(name)
    import dane_lib

    original = dane_lib.map_entities(name)
    if not found:
        return original
    return dane_lib.parse_entities(found[0].decode("latin1")), found[1], original[2]
