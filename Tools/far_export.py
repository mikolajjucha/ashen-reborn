#!/usr/bin/env python3
"""Mgła map dla Unreal/Source/Ashen02/AshenFar.h -> Private/Far/far.json (wszystkie mapy z Bridge/maps.h).

    python3 Tools/far_export.py [--out KATALOG] [--tabela]

Dane pochodzą z ORYGINALNYCH map. Source uruchamia kopię ashen_scenery, w której nasze stare łatki
zmieniły mgłę, więc obok `fog` jest `host`: wartości startowe tej kopii. Stan czytany z gry, który
równa się `host`, oznacza „bez zmian” i UE bierze wtedy `fog`.
Wzór i znaczenie pól: Docs/Oryginal/zasieg-widzenia.md.
"""
import argparse, json, sys
from pathlib import Path

import numpy as np

T = Path(__file__).resolve().parent
sys.path[:0] = [str(T / "oryginal"), str(T.parent / "Bridge")]
import dane_lib as L  # noqa: E402
from levels import LEVELS  # noqa: E402

PRIVATE = T.parent / "Private"


def nums(s, n):
    v = [float(x) for x in str(s or "").split()]
    return (v + [0.0] * n)[:n]


def linear(c):
    c = np.asarray(c, float) / 255
    return np.where(c <= .04045, c / 12.92, ((c + .055) / 1.055) ** 2.4)


def lum(c):
    return float(np.dot(linear(c), (.2126, .7152, .0722)))


def fog(e):
    """Pola env_fog_controller / sky_camera z wartościami domyślnymi klasy (zera)."""
    if not e:
        return None
    f = lambda k, d=0.0: float(e.get(k) or d)
    return dict(enabled=int(f("fogenable")), color=nums(e.get("fogcolor"), 3), start=f("fogstart"), end=f("fogend"),
                farz=f("farz", -1), blend=int(f("fogblend")), color2=nums(e.get("fogcolor2"), 3), dir=nums(e.get("fogdir"), 3),
                type=int(f("fogtype")), height=int(f("fogenable_height")), height_color=nums(e.get("fogcolor_height"), 3),
                height_start=f("fogstart_height"), height_end=f("fogend_height"))


def entities(data):
    b = L.Bsp(data)
    return [L.ed(e) for e in b.entities()], b.entities()


def horizon(tag):
    """Średnia barwa kopuły nieba od -2 do 12 stopni, liniowo (to, na tle czego stoją sylwetki)."""
    from PIL import Image
    base = PRIVATE / ("Sky" if tag in ("L00", "L01") else tag + "Sky")
    if not (base / "sky.json").is_file():
        return None
    for m in json.loads((base / "sky.json").read_text())["maps"]:
        key = m["textures"]["rt"]
        if tag in ("L00", "L01") and ("l00" in key) != (tag == "L00"):
            continue
        rows = []
        for side in "rt lf ft bk".split():
            a = np.asarray(Image.open(base / (m["textures"][side] + ".png")).convert("RGB"), float)
            h = len(a)
            rows.append(linear(a[int(h * .39):int(h * .52)]).reshape(-1, 3))
        return [round(float(x), 4) for x in np.concatenate(rows).mean(0)]


def events(raw, names):
    out = []
    for e in raw:
        d = L.ed(e)
        for k, v in (e if isinstance(e, list) else e.items()):
            t = str(v).split(",")
            if len(t) >= 4 and t[0].lower() in names:
                out.append(dict(by=d.get("classname"), name=d.get("targetname", ""), at=nums(d.get("origin"), 3),
                                output=k, target=t[0], input=t[1], value=t[2], delay=float(t[3] or 0)))
    return out


WORKS = {"setcolor", "setcolorsecondary", "setstartdist", "setenddist", "setfarz", "turnon", "turnoff",
         "turnonheight", "turnoffheight", "enableheightlinearfog", "enableheightfog", "disableheightfog"}


def brightest(tag):
    """Granica jasności mgły z klasy mapy: far_max w patterns.json. Bez klasy (L00-L02) bez granicy."""
    try:
        kind = json.loads((PRIVATE / (tag + "Lights") / "lib.json").read_text())["class"]
        rules = json.loads((T.parent / "Unreal/Config/LightLib/patterns.json").read_text())
        return float(rules["classes"][kind].get("far_max", 1))
    except (OSError, KeyError):
        return 1.0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=PRIVATE / "Far")
    ap.add_argument("--tabela", action="store_true")
    o = ap.parse_args()
    rows = []
    for level in LEVELS:
        name = level.name.lower()
        raw = L.map_entities(name)[0]; es = [L.ed(e) for e in raw]
        pick = lambda items, kind: next((e for e in items if e.get("classname") == kind), None)
        control, camera = pick(es, "env_fog_controller"), pick(es, "sky_camera")
        try:
            host = fog(pick(entities((L.GAME / level.bsp).read_bytes())[0], "env_fog_controller"))
        except Exception as x:
            host, _ = None, print(name, "host:", x)
        world = pick(es, "worldspawn") or {}
        names = {e.get("targetname", "").lower() for e in (control,) if e} - {""}
        ev = events(raw, names)
        for v in ev:
            v["works"] = v["input"].lower() in WORKS
        own = fog(control)
        ends = ([own["end"]] if own and own["enabled"] else []) + [float(v["value"]) for v in ev if v["input"].lower() == "setenddist"]
        rows.append(dict(map=level.name, tag=level.tag, fog=own, host=host, sky_fog=fog(camera), sky_scale=float(camera.get("scale", 16)) if camera else 0,
                         sky=world.get("skyname", ""), sky_seen=world.get("skyname", "").lower() not in ("", "sky_null", "sky_black"), horizon=horizon(level.tag), max=brightest(level.tag), end_max=max(ends, default=0), events=ev))
    o.out.mkdir(parents=True, exist_ok=True)
    (o.out / "far.json").write_text(json.dumps(dict(version=1, maps=rows), ensure_ascii=False, indent=1) + "\n")
    print("zapisano", o.out / "far.json", len(rows))
    if o.tabela:
        for r in rows:
            f, h = r["fog"] or {}, r["host"] or {}
            s = lambda f: f"{f.get('enabled')} {[int(x) for x in f.get('color', [])]} {f.get('start')}-{f.get('end')} t{f.get('type')} h{f.get('height')} {[int(x) for x in f.get('height_color', [])]} {f.get('height_start')}..{f.get('height_end')}"
            print(f"{r['map']:7}{s(f)} | {'host: ' + s(h) if h != f else 'host ='} | niebo {r['sky']} {r['horizon']} mgla {lum(f['color']) if f else 0:.3f} | {'blend %s %s' % (f['color2'], f['dir']) if f.get('blend') else ''} zdarzen {len(r['events'])} martwych {sum(not v['works'] for v in r['events'])}")


if __name__ == "__main__":
    main()
