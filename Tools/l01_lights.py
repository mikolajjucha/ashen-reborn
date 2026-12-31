#!/usr/bin/env python3
"""Światła L01_A z encji BSP -> Private/L01Lights/lights.json (czyta je AshenL01Lights.h).

Z encji light/light_spot: barwa (_light, gamma 2.2 -> liniowa, najjaśniejszy kanał = 1), zasięg
(_zero_percent_distance), stożek i kierunek spotów, stan początkowy i nazwa (światła przełączane).
Jasność: dotychczasowa kalibracja UE min(108, max(12, 0.12*jasność)), żeby dzień się nie zmienił.
Wypełnienia: 6 z Bridge/chapter_scene.py (bez zmian) oraz FILLS - odbite światło, którego Lumen nie
daje, dopasowane do lightmap HDR na ujęciach trasy (Runs/l01-a3-swiatlo/fit.py, potem korekty ręczne).
Światła z pattern "a" (boulet_6_firelight, zapala je skrypt po uderzeniu kuli) UE nie zapala: na L01 nie dostaje zdarzeń;
zostają w pliku z "off": true.

Spoty okienne (156 182 201) są przesunięte 90 jednostek wzdłuż osi, mają miękki stożek 0/50 i połowę
jasności (z miejsca encji paliły nadproże plamą); spot przy baliście ma dwukrotność, bo oświetla podłogę.

Użycie: python3 -I Tools/l01_lights.py [--private Private] [--out plik]
"""
import argparse, json, math, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Tools/oryginal"))

# [x, y, z (Source), r, g, b (liniowo), kandele, zasięg cm, cień]
FILLS = [
    [-789, 1010, 840, 1.0, 0.75, 0.5, 7.0, 1100, 1],
    [1484, -818, 253, 1.0, 0.837, 0.582, 214.0, 1100, 1],
    [-1285, 1274, 450, 1.0, 0.595, 0.197, 60.0, 1100, 1],
    [1359, 1091, 845, 1.0, 0.441, 0.147, 27.0, 1100, 1],
    [735, -566, 252, 1.0, 0.839, 0.581, 214.0, 1100, 1],
    [1408, -385, 153, 1.0, 0.837, 0.582, 96.0, 1100, 1],
    [-1009, 1100, 765, 1.0, 0.555, 0.319, 40.0, 1100, 1],
    [855, -786, 252, 1.0, 0.839, 0.581, 144.0, 1100, 1],
    [1301, -526, 353, 1.0, 0.837, 0.582, 96.0, 1100, 1],
    [1556, -359, 153, 1.0, 0.837, 0.582, 3.0, 1100, 1],
    [1535, -666, 472, 1.0, 0.839, 0.581, 29.0, 1100, 1],
]

def ue(p):
    return [(p[0] - 1408) * 2.54, (320 - p[1]) * 2.54, (p[2] + 416) * 2.54]

def src(p):
    return [p[0] / 2.54 + 1408, 320 - p[1] / 2.54, p[2] / 2.54 - 416]

def colour(rgb):
    lin = [(max(v, 0) / 255) ** 2.2 for v in rgb]
    top = max(lin) or 1
    return [round(v / top, 4) for v in lin]

def lights(private):
    from dane_lib import ed, map_entities
    ents, _, _ = map_entities("l01_a")
    ents = [ed(e) for e in ents]
    bsp = [e for e in ents if e.get("classname") in ("light", "light_spot")]
    rows = json.loads((private / "L01_A/scene.json").read_text())["lights"]
    out, used = [], set()
    for row in rows:
        at = src(row[:3])
        near = sorted((math.dist(at, list(map(float, e["origin"].split()))), i) for i, e in enumerate(bsp) if i not in used)
        if not near or near[0][0] > 2:   # wypełnienie spoza BSP
            out.append({"p": row[:3], "c": row[3:6], "cd": row[6], "r": row[7], "s": row[8], "kind": "fill"})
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
            if (r, g, b) == (156, 182, 201):   # spoty przy oknach: z miejsca encji i z ostrym stożkiem palą nadproże plamą
                axis = item["dir"]
                item["p"] = [round(item["p"][k] + 90 * 2.54 * axis[k], 2) for k in range(3)]
                ballista = abs(float(e["origin"].split()[0]) + 790) < 5   # snop na podłogę przy baliście
                item["cone"], item["cd"] = [0.0, 50.0], round(item["cd"] * (2 if ballista else .5), 1)
        out.append(item)
    for x, y, z, r, g, b, cd, reach, shadow in FILLS:
        out.append({"p": [round(v, 2) for v in ue((x, y, z))], "c": [r, g, b], "cd": cd, "r": reach, "s": shadow, "kind": "bounce"})
    return out, len(used), len(bsp)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--private", default=str(ROOT / "Private"))
    ap.add_argument("--out")
    a = ap.parse_args()
    private = Path(a.private)
    out, matched, total = lights(private)
    path = Path(a.out) if a.out else private / "L01Lights/lights.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(out))
    on = [l for l in out if not l.get("off")]
    print(f"światła={len(out)} z BSP={matched}/{total} spoty={sum('dir' in l for l in out)} "
          f"wypełnienia={sum(l['kind'] in ('fill', 'bounce') for l in out)} wyłączone={len(out) - len(on)} "
          f"z cieniem={sum(l['s'] for l in on)} -> {path}")

if __name__ == "__main__":
    main()
