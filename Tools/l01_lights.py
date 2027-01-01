#!/usr/bin/env python3
"""Światła mapy RB_MAP (domyślnie L01_A) z encji BSP -> Private/<tag>Lights/lights.json (czyta je AshenL01Lights.h).

Z encji light/light_spot: barwa (_light, gamma 2.2 -> liniowa, najjaśniejszy kanał = 1), zasięg
(_zero_percent_distance), stożek i kierunek spotów, stan początkowy i nazwa (światła przełączane).
Jasność: dotychczasowa kalibracja UE min(108, max(12, 0.12*jasność)), żeby dzień się nie zmienił.
Wypełnienia: 6 z Bridge/chapter_scene.py ("street": gasną, gdy działa siatka światła ulic) oraz FILLS - odbite światło, którego Lumen nie
daje, dopasowane do lightmap HDR na ujęciach trasy (Runs/l01-a3-swiatlo/fit.py, potem korekty ręczne).
Światła z pattern "a" (boulet_6_firelight, zapala je skrypt po uderzeniu kuli) UE nie zapala: na L01 nie dostaje zdarzeń;
zostają w pliku z "off": true.

Spoty okienne (156 182 201) są przesunięte 90 jednostek wzdłuż osi, mają miękki stożek 0/50 i połowę
jasności (z miejsca encji paliły nadproże plamą); spot przy baliście ma dwukrotność, bo oświetla podłogę.

Spoty okienne 233 222 173 dostają dodatkowo słabe ciepłe światło "glow" (łuna w oknach).
FILLS i poprawki spotów okiennych dotyczą tylko L01_A.

Obok powstaje correction.bin: punkty i tablice korekcji barw oryginału (czyta je AshenSky.h).

Użycie: [RB_MAP=l02_a] python3 -I Tools/l01_lights.py [--private Private] [--out plik]
"""
import argparse, json, math, struct, sys
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "Tools/oryginal"), str(ROOT / "Tools")]
from maps import MAP, NAME, TAG

# [x, y, z (Source), r, g, b (liniowo), kandele, zasięg cm, cień]
FILLS = [
    [-789, 1010, 840, 1.0, 0.75, 0.5, 7.0, 1100, 1],
    [-1285, 1274, 450, 1.0, 0.595, 0.197, 60.0, 1100, 1],
    [1359, 1091, 845, 1.0, 0.441, 0.147, 27.0, 1100, 1],
    [-1009, 1100, 765, 1.0, 0.555, 0.319, 40.0, 1100, 1],
    [1340, -750, 300, 1.0, 0.837, 0.582, 309.0, 1300, 1],
    [1340, -300, 170, 1.0, 0.837, 0.582, 97.0, 1300, 1],
    [880, -750, 170, 1.0, 0.837, 0.582, 68.0, 1300, 1],
    [1340, -450, 170, 1.0, 0.837, 0.582, 48.0, 1300, 1],
    [1340, -900, 170, 1.0, 0.837, 0.582, 49.0, 1300, 1],
    [1340, -450, 300, 1.0, 0.837, 0.582, 73.0, 1300, 1],
    [880, -600, 430, 1.0, 0.837, 0.582, 318.0, 1300, 1],
    [1340, -750, 430, 1.0, 0.837, 0.582, 64.0, 1300, 1],
]

GLOW, GLOW_REACH, GLOW_COLOUR = 0.5, 500, [1.0, 0.43, 0.14]

def ue(p):
    return [(p[0] - 1408) * 2.54, (320 - p[1]) * 2.54, (p[2] + 416) * 2.54]

def src(p):
    return [p[0] / 2.54 + 1408, 320 - p[1] / 2.54, p[2] / 2.54 - 416]

def colour(rgb):
    lin = [(max(v, 0) / 255) ** 2.2 for v in rgb]
    top = max(lin) or 1
    return [round(v / top, 4) for v in lin]

def lights(private):
    from dane_lib import ed
    from entlump import map_entities
    ents, _, _ = map_entities(MAP)
    ents = [ed(e) for e in ents]
    bsp = [e for e in ents if e.get("classname") in ("light", "light_spot")]
    rows = json.loads((private / NAME / "scene.json").read_text())["lights"]
    out, used = [], set()
    for row in rows:
        at = src(row[:3])
        near = sorted((math.dist(at, list(map(float, e["origin"].split()))), i) for i, e in enumerate(bsp) if i not in used)
        if not near or near[0][0] > 2:   # wypełnienie spoza BSP
            out.append({"p": row[:3], "c": row[3:6], "cd": row[6], "r": row[7], "s": row[8], "kind": "fill"})
            if not row[8]:   # zimne wypełnienia drogi bez cienia: zastępuje je siatka z l01_street.py
                out[-1]["street"] = True
            continue
        used.add(near[0][1])
        e = bsp[near[0][1]]
        r, g, b, bright = map(float, e["_light"].split()[:4])
        zero = float(e.get("_zero_percent_distance") or 0) or 4 * float(e.get("_fifty_percent_distance") or 200)
        item = {"p": row[:3], "c": colour((r, g, b)), "cd": round(min(108, max(12, bright * .12)), 1),
                "r": int(min(1800, max(400, zero * 2.54))), "s": row[8], "kind": e["classname"]}
        if e.get("targetname"):
            item["name"] = e["targetname"]
        if e.get("pattern") == "a":   # ogien w dziurze (spawnflags 1) gracz widzi zapalony: skrypt wlacza go przy wejsciu
            item["off"] = True
        if e["classname"] == "light_spot":
            a = list(map(float, e.get("angles", "0 0 0").split()))
            pitch, yaw = math.radians(float(e.get("pitch") or a[0])), math.radians(a[1])
            item["dir"] = [round(math.cos(pitch) * math.cos(yaw), 4), round(-math.cos(pitch) * math.sin(yaw), 4), round(math.sin(pitch), 4)]
            item["cone"] = [float(e.get("_inner_cone") or 30), float(e.get("_cone") or 45)]
            if MAP == "l01_a" and (r, g, b) == (156, 182, 201):   # spoty przy oknach: z miejsca encji i z ostrym stożkiem palą nadproże plamą
                axis = item["dir"]
                item["p"] = [round(item["p"][k] + 90 * 2.54 * axis[k], 2) for k in range(3)]
                ballista = abs(float(e["origin"].split()[0]) + 790) < 5   # snop na podłogę przy baliście
                item["cone"], item["cd"] = [0.0, 50.0], round(item["cd"] * (2 if ballista else .5), 1)
        out.append(item)
        if e["classname"] == "light_spot" and (r, g, b) == (233, 222, 173):
            # słaby ciepły blask w oknach i szczycie dachu (łuna pożaru): w miejscu encji, z cieniem, mały zasięg
            out.append({"p": row[:3], "c": GLOW_COLOUR, "cd": round(item["cd"] * GLOW, 1), "r": GLOW_REACH, "s": 1, "kind": "glow"})
    for x, y, z, r, g, b, cd, reach, shadow in FILLS if MAP == "l01_a" else ():
        out.append({"p": [round(v, 2) for v in ue((x, y, z))], "c": [r, g, b], "cd": cd, "r": reach, "s": shadow, "kind": "bounce"})
    return out, len(used), len(bsp)

def correction(path):
    """Korekcja barw mapy (encje color_correction + tablice materials/correction/*.raw) -> correction.bin.
    ACC1, liczba punktów i tablic; punkt: xyz (Source), minfalloff, maxfalloff, waga, tablica; tablica: 256x16 BGRA (16^3)."""
    from dane_lib import ed, vpk
    from entlump import map_entities
    rows = [e for e in map(ed, map_entities(MAP)[0]) if e.get("classname") == "color_correction" and e.get("StartDisabled", "0") == "0"]
    names = sorted({e["filename"].lower() for e in rows if "mm/" + e["filename"].lower() in vpk().files})
    rows = [e for e in rows if e["filename"].lower() in names]
    if not rows:
        return 0
    at = np.arange(16) * 31 / 15
    i = np.minimum(at.astype(int), 30); f = at - i
    data = b""
    for name in names:
        t = np.frombuffer(vpk().get("mm/" + name), "u1").reshape(32, 32, 32, 3).astype(float)   # osie: b, g, r
        for axis in range(3):
            t = np.moveaxis(t, axis, -1)
            t = t[..., i] * (1 - f) + t[..., i + 1] * f
            t = np.moveaxis(t, -1, axis)
        out = np.full((16, 256, 4), 255, "u1")
        out[..., :3] = np.rint(t.transpose(1, 0, 2, 3).reshape(16, 256, 3)[..., ::-1])
        data += out.tobytes()
    points = b"".join(struct.pack("<6fi", *map(float, e["origin"].split()), float(e["minfalloff"]), float(e["maxfalloff"]),
                                  float(e["maxweight"]), names.index(e["filename"].lower())) for e in rows)
    path.write_bytes(b"ACC1" + struct.pack("<2i", len(rows), len(names)) + points + data)
    return len(rows)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--private", default=str(ROOT / "Private"))
    ap.add_argument("--out")
    a = ap.parse_args()
    private = Path(a.private)
    out, matched, total = lights(private)
    path = Path(a.out) if a.out else private / f"{TAG}Lights/lights.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(out))
    print(f"korekcja barw: {correction(path.with_name('correction.bin'))} punktów")
    on = [l for l in out if not l.get("off")]
    print(f"światła={len(out)} z BSP={matched}/{total} spoty={sum('dir' in l for l in out)} "
          f"wypełnienia={sum(l['kind'] in ('fill', 'bounce') for l in out)} wyłączone={len(out) - len(on)} "
          f"z cieniem={sum(l['s'] for l in on)} -> {path}")

if __name__ == "__main__":
    main()
