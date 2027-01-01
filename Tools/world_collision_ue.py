#!/usr/bin/env python3
"""Zapytania dla próby UE (rb.WorldTest): te same punkty i wynik liczony na CPU, plus schodki 45/47 cm.

  python3 -I Tools/world_collision_ue.py <katalog-próby> --runs <Runs>
Tworzy <katalog>/Private/Collision (dowiązania .bin i syntetyczny STEP.bin) i <katalog>/zapytania.txt.
"""
import argparse
import random
import struct
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Tools"))
sys.path.insert(0, str(ROOT / "Tools/oryginal"))
import dane_lib  # noqa: E402
import entlump  # noqa: E402
import world_collision as export  # noqa: E402
import world_collision_check as check  # noqa: E402

STEPS = (45 / 2.54, 47 / 2.54)


def step_map(path):
    records = [export.box_hull((-200, -100, -10), (200, 300, 0), 0).record(0, 1)]
    for y, height in zip((0, 200), STEPS):
        records.append(export.box_hull((0, y - 50, 0), (200, y + 50, height), 0).record(0, 1))
    blob = struct.pack("<4sIHH", b"AWC1", 1, 1, 7) + b"default" + struct.pack("<I", len(records)) + b"".join(records)
    blob += struct.pack("<6I", 0, 0, 0, 0, 0, 0)[:20]       # woda, siatki, drabiny, zejścia, encje
    path.write_bytes(blob)


def cpu_row(world, p):
    half, duck = check.STAND, 0
    depth = world.depth(p + (0, 0, half[2]), half)[0]
    if depth > check.TOL and world.depth(p + (0, 0, check.DUCK[2]), check.DUCK)[0] < depth - 0.05:
        half, duck = check.DUCK, 1
    gap = check.probe(world, p, half)[0]
    return "%.3f %.3f %.3f %d %.4f" % (p[0], p[1], p[2], duck, 999.0 if gap is None else gap)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("out")
    ap.add_argument("--runs", required=True)
    args = ap.parse_args()
    out = Path(args.out).resolve()
    coll = out / "Private/Collision"
    coll.mkdir(parents=True, exist_ok=True)
    for f in (ROOT / "Private/Collision").glob("*.bin"):
        link = coll / f.name
        if not link.exists():
            link.symlink_to(f)
    step_map(coll / "STEP.bin")
    check.load(coll / "STEP.bin")
    rows = ["map STEP"] + ["step %.4f" % h for h in STEPS]
    tracks = check.tracks(args.runs, None)
    random.seed(1)
    for f in sorted((ROOT / "Private/Collision").glob("*.bin")):
        name = f.stem
        # tylko świat i propy: ruchome encje liczy osobno i CPU, i UE by je zliczyło
        m = check.load(f)
        world = check.Solids()
        for h in m["solid"]:
            world.add_hull(h, ("swiat", h["kind"]))
        for _, verts, tris in m["meshes"]:
            world.add_mesh(verts, tris, ("disp", 0))
        for e in m["entities"]:
            if e["cls"] != "func_water_analog" and not e["flags"] & 1:
                for h in check.entity_world_hulls(e):
                    world.add_hull(h, ("encja", e["number"]))
        world.freeze()
        if name in tracks:
            points = sorted({tuple(s[1:4]) for seg in tracks[name] for s in seg})
            random.shuffle(points)
            points = points[:4000]
        else:
            lmp = entlump.loaded(name.lower())
            ents = (dane_lib.parse_entities(lmp[0].decode("latin1")) if lmp
                    else dane_lib.Bsp(dane_lib.map_bytes(name.lower(), original=False)[0]).entities())
            points = [tuple(float(x) for x in e["origin"].split()) for e in map(dane_lib.ed, ents)
                      if e.get("classname") == "info_node" and "origin" in e]
            random.shuffle(points)
            points = points[:150]
        # obrócone encje: czy UE obraca bryły tak samo jak Source
        turned = [e for e in m["entities"] if e["cls"] != "func_water_analog" and not e["flags"] & 1
                  and any(abs(a) % 360 > 1 for a in e["angles"])]
        turned.sort(key=lambda e: -abs(e["angles"][2]) - abs(e["angles"][0]))
        for e in turned[:40]:
            v = np.concatenate([h["verts"] for h in check.entity_world_hulls(e)])
            mid = (v.max(0) + v.min(0)) / 2
            points.append((mid[0] + 1.3, mid[1] + 0.7, v[:, 2].max() + 4.0))
        rows.append("map " + name)
        rows += [cpu_row(world, np.array(p)) for p in points]
        print(name, len(points), flush=True)
    (out / "zapytania.txt").write_text("\n".join(rows) + "\n")


if __name__ == "__main__":
    main()
