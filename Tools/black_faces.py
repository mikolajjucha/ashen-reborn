"""Czarne ściany mapy (tools/toolsblack, tools/toolsblack_arkane) -> Private/<Tag>Lights/black.bin.

W grze to zwykłe czarne płaszczyzny: dna przepaści, tła okien i otworów. Eksport mapy pomija wszystkie
tools/*, więc w UE było przez nie widać niebo. Zapisywane są ściany świata i func_illusionary; szyby
portali (cel func_areaportalwindow), func_brush i reszta encji nie, bo gra je włącza i przesuwa.
Plik: "ABK1", potem trójkąty po 9 floatów, w centymetrach UE. Czyta go AshenSky.h (Black).

Użycie (RB_HOST ustawiony, z katalogu projektu): RB_MAP=l06_b python3 Tools/black_faces.py
"""
import os
import sys
from pathlib import Path

import numpy as np

import chapter
import entlump
import mesh
from maps import MAP, TAG

BLACK = ("tools/toolsblack", "tools/toolsblack_arkane")
KEPT = ("l00", "l01_a", "l02_a", "l02_b1")  # zaakceptowany wygląd


def main():
    if MAP in KEPT:
        sys.exit(f"{MAP}: mapa zamrożona, pomijam")
    chosen, _ = chapter.select_maps(chapter.ROOT / "mm/gameinfo.txt")
    mesh.b = Path(chosen).read_bytes()
    entities = chapter.parse_entities(entlump.text(mesh.b, MAP)) or chapter.parse_entities(mesh.lump(0))
    panes = {e.get("target", "").lower() for e in entities if e.get("classname") == "func_areaportalwindow"}
    strings = mesh.lump(43)
    names = [strings[i:].split(b"\0")[0].decode("latin1").lower() for i, in mesh.items(44, "i")]
    tex = [names[i] for i, _, _ in mesh.items(2, "12xiii8x")]
    infos = mesh.items(6, "8f56xii")
    vertices = np.frombuffer(mesh.lump(3), "<f4").reshape(-1, 3)
    edges = np.frombuffer(mesh.lump(12), "<u2").reshape(-1, 2)
    surfedges = np.frombuffer(mesh.lump(13), "<i4")
    surf = vertices[edges[abs(surfedges), (surfedges < 0).astype(int)]]
    models = mesh.items(14, "9f4i")
    faces = mesh.items(7, "HBxihhh2x4xif28x")
    chosen = [(f, np.zeros(3)) for f in range(models[0][11], models[0][11] + models[0][12])]
    for e in entities:
        if e.get("classname") == "func_illusionary" and e.get("model", "").startswith("*") \
                and e.get("targetname", "").lower() not in panes - {""}:
            rec = models[int(e["model"][1:])]
            at = chapter.vector(e.get("origin", "0 0 0"))
            chosen.extend((f, at) for f in range(rec[11], rec[11] + rec[12]))
    out, count = [], 0
    for index, shift in chosen:
        _, _, first, num, tid, disp, _, _ = faces[index]
        *_, flags, data = infos[tid]
        if tex[data] not in BLACK or flags & (0x80 | 4 | 2) or num < 3 or disp >= 0:
            continue
        points = (surf[first:first + num].astype(float) + shift - [1408, 320, -416]) * [2.54, -2.54, 2.54]
        count += 1
        for k in range(1, num - 1):
            out.append(points[[0, k, k + 1]])
    folder = Path(os.environ.get("RB_PRIVATE", "Private")) / f"{TAG}Lights"
    part = folder / "black.part"
    part.write_bytes(b"ABK1" + np.asarray(out, "<f4").tobytes())
    os.replace(part, folder / "black.bin")
    print(f"{MAP}: {count} czarnych ścian, {len(out)} trójkątów")


if __name__ == "__main__":
    main()
