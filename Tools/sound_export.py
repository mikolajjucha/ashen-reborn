#!/usr/bin/env python3
"""Spis dźwięków i definicje tła dla odtwarzania w UE (AshenMix.h). Kilka sekund, ok. 3 MB.

python3 -B Tools/sound_export.py [katalog]      domyślnie Private/Sound
  index.txt   nazwa, plik względem $RB_HOST/game, początek, długość. Nagrania nie są kopiowane.
  scapes.txt  165 czynnych definicji soundscape: pętle, odgłosy losowe, podsceny
  <mapa>.scp  encje env_soundscape i drzewo BSP świata do sprawdzania widoczności
"""
import os
from pathlib import Path
import re
import struct
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent / "oryginal"))
from dane_lib import Bsp, GAME, ed, keyvalues, map_bytes, maps, search_paths, vpk  # noqa: E402


def pair(text, default):
    values = [float(x) for x in re.findall(r"-?\d*\.?\d+", text or "")] or [default]
    return values[0], values[-1]


def text_of(data):
    return data.decode("utf-16" if data[:2] in (b"\xff\xfe", b"\xfe\xff") else "latin1")


def index():
    archive, rows = vpk(), {}
    for key, (_, arc, offset, size, preload) in archive.files.items():
        if key.startswith("mm/sound/") and key.endswith(".wav"):
            if preload:
                raise ValueError("Wpis VPK z częścią wstępną, format spisu jej nie obejmuje: " + key)
            rows[key[9:]] = (arc.relative_to(GAME).as_posix(), offset, size)
    # Loose files win over the archives, the first search path wins over later ones.
    for folder in reversed(search_paths()):
        root = GAME / folder / "sound"
        for p in sorted(root.rglob("*")) if root.is_dir() else ():
            if p.is_file() and p.suffix.lower() == ".wav":
                rows[p.relative_to(root).as_posix().lower()] = (p.relative_to(GAME).as_posix(), 0, p.stat().st_size)
    return rows


def scapes():
    manifest = re.sub(r"//[^\n]*", "", text_of(vpk().get("mm/scripts/soundscapes_manifest.txt")))
    out, names = [], set()
    for file in re.findall(r'"file"\s+"([^"]+)"', manifest):
        for name, block in keyvalues(text_of(vpk().get("mm/" + file.lower()))):
            if not isinstance(block, list) or name.lower() in names:
                continue
            names.add(name.lower())
            out.append(f"S\t{name.lower()}")
            for kind, body in block:
                if not isinstance(body, list):
                    continue
                d = {k.lower(): v for k, v in body if not isinstance(v, list)}
                vol, pitch = pair(d.get("volume"), 1.0), pair(d.get("pitch"), 100.0)
                kind = kind.lower()
                if kind == "playlooping" and d.get("wave"):
                    out.append("L\t%g\t%g\t%g\t%g\t%s" % (*vol, *pitch, d["wave"]))
                elif kind == "playrandom":
                    waves = [w for k, v in body if k.lower() == "rndwave" and isinstance(v, list)
                             for q, w in v if q.lower() == "wave"]
                    # Without a position the engine plays it unattenuated, in both ears.
                    place = int(d["position"]) if d.get("position", "").isdigit() else -1
                    att = float(d.get("attenuation", 0.8) or 0.8)
                    level = 0 if place < 0 else round(50 + 20 / att) if att > 0 else 0
                    if waves:
                        out.append("R\t%g\t%g\t%g\t%g\t%g\t%g\t%d\t%d\t%s" % (
                            *pair(d.get("time"), 10.0), *vol, *pitch, level, place, "\t".join(waves)))
                elif kind == "playsoundscape" and d.get("name"):
                    out.append("U\t%g\t%g\t%s" % (*vol, d["name"].lower()))
    return out, names


def scape_map(name):
    """SCP1, n ent, n nodes, then 120-byte entities and 28-byte nodes (plane, children)."""
    bsp = Bsp(map_bytes(name, original=False)[0])
    entities = [ed(e) for e in bsp.entities()]
    place = {d["targetname"].lower(): d["origin"] for d in entities if d.get("targetname") and d.get("origin")}
    rows = []
    for d in entities:
        if d.get("classname") != "env_soundscape" or not d.get("soundscape") or not d.get("origin"):
            continue
        points, mask = [], 0
        for i in range(3):
            at = place.get(d.get("position%d" % i, "").lower())
            mask |= (at is not None) << i
            points += [float(x) for x in (at or "0 0 0").split()[:3]]
        rows.append(struct.pack("<3ffII9f60s", *[float(x) for x in d["origin"].split()[:3]], float(d.get("radius", 0)),
                                int(d.get("StartDisabled", "0") == "1"), mask, *points, d["soundscape"].lower().encode()[:59]))
    planes, nodes, leaves = bsp.lump(1), bsp.lump(5), bsp.lump(10)
    solid = [c & 1 for c, in struct.iter_unpack("<i28x", leaves)]
    tree = []
    for plane, a, b in struct.iter_unpack("<3i20x", nodes):
        # Leaves become -1 (open) or -2 (solid).
        kids = [k if k >= 0 else -1 - solid[-1 - k] for k in (a, b)]
        tree.append(struct.pack("<4f2i4x", *struct.unpack_from("<4f", planes, plane * 20), *kids))
    return b"SCP1" + struct.pack("<2I", len(rows), len(tree)) + b"".join(rows) + b"".join(tree), len(rows)


def write(path, data):
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_bytes(data if isinstance(data, bytes) else data.encode("latin1"))
    temp.replace(path)


def main(out):
    out.mkdir(parents=True, exist_ok=True)
    rows = index()
    lines, names = scapes()
    write(out / "scapes.txt", "\n".join(lines) + "\n")
    total = 0
    for name in maps():
        data, count = scape_map(name)
        write(out / (name + ".scp"), data)
        total += count
    # Last: its presence means the folder is complete.
    write(out / "index.txt", "".join("%s\t%s\t%d\t%d\n" % (k, *v) for k, v in sorted(rows.items())))
    print(f"Dźwięki {len(rows)}, definicje tła {len(names)}, mapy {len(maps())}, encje tła {total}, katalog {out}")


if __name__ == "__main__":
    default = Path(os.environ.get("RB_BASE", Path(__file__).resolve().parents[1] / "Private")) / "Sound"
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else default)
