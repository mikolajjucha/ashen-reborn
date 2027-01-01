#!/usr/bin/env python3
"""Przypisuje światłom i efektom mapy wzorce z Unreal/Config/LightLib/patterns.json.

Wynik: Private/<Tag>Lights/lib.json (czyta go AshenLightLib.h). Nowa mapa = jedno uruchomienie, bez kodu.
Liczby zależne tylko od mapy (barwa, moc x, zasięg, stożek) trafiają do lib.json; poziomy, granice,
cienie i mgła zostają we wzorcach. Reguła mocy: x = I * skala_HDR / 510 * d50^2 [m^2], bo w Source
światło ma w odległości _fifty_percent_distance połowę mocy, a dalej słabnie z kwadratem odległości.

Światło dostaje wzorzec od najbliższego widocznego źródła (płomień, poświata, model lampy); bez niego
decyduje rodzaj, stożek i barwa. L00, L01_A i L02_A ("frozen") są pomijane, chyba że podano --frozen.

Użycie: python3 -I Tools/light_lib.py <mapa>...|all [--private Private] [--out katalog] [--report plik.json] [--frozen]
Wcześniej: Tools/map_raw.py <mapa> (wymagane) i Tools/map_all.sh <mapa> (dym, efekty, propy; bez nich narzędzie pisze, czego brakuje).
"""
import argparse, collections, json, math, os, re, struct, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "Tools/oryginal"), str(ROOT / "Tools")]
import dane_lib
from dane_lib import ed

PATTERNS = ROOT / "Unreal/Config/LightLib/patterns.json"
MAPS = """l00 l01_a l02_a l02_b1 l02_b2 l03_a l03_b l04_b l05_a l05_b l05_c l06_a l06_b l06_c l06_d l07_a l07_b
l08_a1 l08_a2 l08_b l09_a l09_d l10_a l10_b l10_c l11_a l11_b1 l11_b2 l11_c l12_a l12_b l12_c""".split()

# wzorzec światła, wyrażenie dla ścieżki modelu
MODELS = [("zyrandol", r"chandelier|lustre"), ("swieca", r"candle"), ("lampa", r"lantern|applique|spiderlight|lightstaff"),
          ("pochodnia", r"torch|firebrand"), ("ognisko", r"firecamp0|logsburn|fireplace|firedogs|brazier"),
          ("magiczne", r"womblight|crystals?2?\.mdl|l04_crystal|l12_crystal|crystal0")]
# wzorzec poświaty, wzorzec światła, wyrażenie dla materiału env_sprite
SPRITES = [("plomien_swiecy", "swieca", r"candle_flame"), ("poswiata_swiecy", "swieca", r"glow_candles"),
           ("poswiata_pochodni", "pochodnia", r"glow_torch"), ("poswiata_magiczna", "magiczne", r"blueflare|glow09"),
           ("poswiata_lampy", "lampa", r"light_glow|glow0?[1-4](\.|$)")]
SMOKE = {"smoke_white_thick": "dym_bialy", "smokestack": "dym_szary", "smokestack2": "dym_komin", "smoke_unlite": "dym_ciemny",
         "dust": "kurz", "ash": "popiol", "spark": "iskry", "fog_l00": "opar", "l05_pit_particle": "czastki_otchlani"}
WARM = ("pochodnia", "ognisko", "pozar", "swieca", "zyrandol")
EVEN_KEPT = ("L02_B1",)   # zaakceptowany wygląd: bez "even"
PIXELS = 64   # szerokość tekstur glow_torch i glow09 w Private/Fire/fire.json


def tag_of(name):
    return {"L01_A": "L01", "L02_A": "L02"}.get(name, name.replace("_", ""))


def entities(name, private):
    """Światła i efekty z raw.json (Tools/map_raw.py). Reszta encji (modele, węzły) z BSP, tylko do wskazówek."""
    raw = private / ("L00Raw/raw.json" if name == "L00" else f"{tag_of(name)}Lights/raw.json")
    if not raw.is_file():
        sys.exit(f"{name}: brak {raw}; najpierw python3 Tools/map_raw.py {name.lower()}")
    rows = [dict(e["keys"], classname=e["classname"]) for e in json.loads(raw.read_text())["entities"]]
    try:
        try:
            from entlump import map_entities   # łatki .lmp nowych map
        except ImportError:
            map_entities = dane_lib.map_entities
        rest = [e for e in map(ed, map_entities(name.lower())[0]) if re.match("prop_|info_node$|info_player_start", e.get("classname", ""))]
    except (OSError, KeyError) as error:
        print(f"{name}: bez modeli z BSP ({error})")
        rest = []
    return rows + rest


def num(e, key, default=0.0):
    try:
        v = float(str(e.get(key, default)).split()[0])
        return v if math.isfinite(v) else default
    except (ValueError, IndexError):
        return default


def vec(e, key, default="0 0 0"):
    try:
        v = [float(x) for x in e.get(key, default).split()]
    except ValueError:
        v = []
    return v[:3] if len(v) >= 3 else [float(x) for x in default.split()]


def ue(p):
    return [round((p[0] - 1408) * 2.54, 2), round((320 - p[1]) * 2.54, 2), round((p[2] + 416) * 2.54, 2)]


def src(p):
    return [round(p[0] / 2.54 + 1408, 3), round(320 - p[1] / 2.54, 3), round(p[2] / 2.54 - 416, 3)]


def linear(rgb):
    lin = [(max(v, 0) / 255) ** 2.2 for v in rgb]
    top = max(lin) or 1
    return [round(v / top, 4) for v in lin]


def light_value(e):
    """RGB, jasność, skala HDR (dane-4 rozdz. 5). Trzy liczby zamiast czterech: jasność 200."""
    v = [float(x) for x in e.get("_light", "255 255 255 200").split()]
    v = (v + [200.0] * 4)[:4] if len(v) >= 3 else [255.0, 255.0, 255.0, 200.0]
    hdr = num({"s": (e.get("_lightHDR", "1").split() or ["1"])[-1]}, "s", 1.0)
    return v[:3], v[3], hdr if 0 < hdr <= 4 else 1.0


def style_level(e):
    """Styl światła: litera pattern a = 0, m = 1, z = 2,1 (tak liczy Source); bez pattern = 1."""
    p = e.get("pattern", "")
    return (ord(p[0].lower()) - 97) / 12 if p and p[0].isalpha() else 1.0


def sources(ents, private, name):
    """Widoczne źródła: (wzorzec światła, pozycja Source, promień szukania, opis)."""
    out = []
    for e in ents:
        c, at = e.get("classname", ""), vec(e, "origin")
        if c == "env_torch":
            out.append(("pochodnia", at, 128, c))
        elif c == "env_fire":
            big = num(e, "firesize", 40) >= 150
            out.append(("pozar" if big else "ognisko", at, 256 if big else 128, c))
        elif c == "env_sprite":
            hit = sprite(e)
            if hit:
                out.append((hit[1], at, 64, hit[0]))
        elif c.startswith("prop_"):
            out += [(w, at, 128, m) for w, m in [model(e.get("model", ""))] if w]
    props = private / name / "props.json"
    if props.is_file():
        d = json.loads(props.read_text())
        kinds = {k: model(p) for p, k in {**d.get("paths", {}), **{}}.items()}
        out += [(kinds[r[0]][0], r[1], 128, kinds[r[0]][1]) for r in d["inst"] if kinds.get(r[0], (None,))[0]]
    return out, props.is_file()


def model(path):
    path = path.lower()
    if "borderlight" in path or "busheslighter" in path or "/doors/" in path:
        return None, ""
    return next(((w, path.rsplit("/", 1)[-1]) for w, rx in MODELS if re.search(rx, path)), (None, ""))


def sprite(e):
    path = e.get("model", "").lower().replace("\\", "/")
    return next(((fx, w) for fx, w, rx in SPRITES if re.search(rx, path.rsplit("/", 1)[-1])), None)


def pattern_of(e, rgb, seen, beams, sun):
    at = vec(e, "origin")
    cool = rgb[2] >= rgb[0]
    near = sorted((math.dist(at, p), w, what) for w, p, reach, what in seen if math.dist(at, p) <= reach)
    near = [n for n in near if not (cool and n[1] in WARM)]
    if near:
        w, what = near[0][1:]
        if w == "swieca" and sum(n[1] == "swieca" and n[2] == "plomien_swiecy" for n in near) >= 3:
            w = "zyrandol"
        return w, what
    top = max(rgb) or 1
    sat = (top - min(rgb)) / top
    if any(math.dist(at, b) <= 128 for b in beams):
        return "okno", "snop"
    if e["classname"] == "light_spot":
        if num(e, "_cone", 45) <= 20:
            return "reflektor", "wąski stożek"
        return ("okno", "stożek i barwa dnia") if sat <= .36 or (cool and sun) else ("reflektor", "stożek i barwa")
    if sat > .45 and max(rgb[1], rgb[2]) >= rgb[0]:
        return "magiczne", "nasycona chłodna barwa"
    return "wypelnienie", ""


def even(e):
    """Odległość 50% w cm dla światła o stałej mocy, które zaraz potem się kończy (0% najwyżej 1,35 raza dalej); inaczej 0."""
    zero, half = num(e, "_zero_percent_distance"), num(e, "_fifty_percent_distance")
    return round(half * 2.54, 1) if 0 < half < zero <= 1.35 * half else 0


def add_even(name, private):
    """Dopisuje "even" do gotowego lib.json; reszta pliku (także "fit") bez zmian. Zwraca liczbę takich lamp."""
    folder = private / f"{tag_of(name)}Lights"
    found = {e["keys"].get("id"): even(e["keys"]) for e in json.loads((folder / "raw.json").read_text())["entities"]
             if e["classname"] in ("light", "light_spot")}
    doc, count = json.loads((folder / "lib.json").read_text()), 0
    for row in doc["lights"]:
        row.pop("even", None)
        if name not in EVEN_KEPT and row["id"] and found.get(row["id"]):
            row["even"] = found[row["id"]]; count += 1
    if doc != json.loads((folder / "lib.json").read_text()):
        part = folder / "lib.part"
        part.write_text(json.dumps(doc, ensure_ascii=False))
        os.replace(part, folder / "lib.json")
    return count


def lights(ents, seen, beams, sun, fixes):
    rows, why = [], []
    for e in ents:
        if e.get("classname") not in ("light", "light_spot"):
            continue
        rgb, bright, hdr = light_value(e)
        w, what = pattern_of(e, rgb, seen, beams, sun)
        zero, half = num(e, "_zero_percent_distance"), num(e, "_fifty_percent_distance")
        half = half or zero / 4 or 100
        zero = max(zero, 2 * half) if zero < half else zero
        level = style_level(e)
        row = dict(id=e.get("id", ""), w=w, p=ue(vec(e, "origin")), c=linear(rgb),
                   x=round(bright * hdr / 510 * (half * .0254) ** 2, 5), r=round(zero * 2.54))
        if e.get("targetname"):
            row["name"] = e["targetname"]
        if level == 0 or (e.get("targetname") and int(num(e, "spawnflags")) & 1):
            row["off"] = True   # gaśnie do zdarzenia mapy
        elif level != 1:
            row["k"] = round(level, 3)
        if e["classname"] == "light_spot":
            a = vec(e, "angles")
            pitch, yaw = math.radians(num(e, "pitch", a[0]) or a[0]), math.radians(a[1])
            row["dir"] = [round(math.cos(pitch) * math.cos(yaw), 4), round(-math.cos(pitch) * math.sin(yaw), 4), round(math.sin(pitch), 4)]
            inner, outer = num(e, "_inner_cone", 30), num(e, "_cone", 45)
            outer = min(max(inner, outer, 2.0), 80.0)
            row["cone"] = [round(min(inner, outer * .9), 1), outer]
        row.update(fixes.get(row["id"], {}))
        rows.append(row); why.append(what)
    return rows, why


_width = {}
def texture_height(path):
    """Szerokość tekstury sprite'a: tyle jednostek Source ma sprite przy skali 1."""
    path = path.lower().replace("\\", "/").removeprefix("materials/").rsplit(".", 1)[0]
    if path not in _width:
        files, size = dane_lib.vpk(), None
        try:
            vmt = files.get(f"mm/materials/{path}.vmt").decode("latin1")
            base = re.search(r'\$basetexture"?\s+"?([^"\s]+)', vmt, re.I)
            head = files.get(f"mm/materials/{base[1].lower().replace(chr(92), '/').removesuffix('.vtf')}.vtf")[:20] if base else b""
            size = struct.unpack_from("<HH", head, 16) if len(head) == 20 else None
        except KeyError:
            pass
        _width[path] = size
    return _width[path] or (PIXELS, PIXELS)


def fires(ents, missing):
    rows = []
    for e in ents:
        c = e.get("classname", "")
        flags = int(num(e, "spawnflags"))
        row = dict(id=e.get("id", ""), name=e.get("targetname", ""), origin=vec(e, "origin"))
        if c == "env_fire":
            size = num(e, "firesize", 40)
            row.update(w="plomien_pozaru" if size >= 150 else "plomien_ogniska", size=size,
                       enabled=bool(flags & 4) and num(e, "StartDisabled") == 0)
        elif c == "env_torch":
            row.update(w="plomien_pochodni_bialy" if "white" in e.get("TorchMaterial", "").lower() else "plomien_pochodni",
                       size=num(e, "firesize", 40), enabled=bool(flags & 4))
        elif c == "env_sprite":
            hit = sprite(e)
            if not hit:
                missing[f"env_sprite {e.get('model', '').lower()}"] += 1
                continue
            width, height = texture_height(e["model"])
            scale = num(e, "scale", 1) or 1
            amount = min(max(num(e, "renderamt", 255), 0), 255) / 255
            row.update(w=hit[0], enabled=not e.get("targetname") or bool(flags & 1))
            if hit[0] == "plomien_swiecy":
                row["size"] = round(scale * height / .65, 3)   # AshenFire: wysokość pochodni = 0,65 * size
            else:
                row.update(size=round(scale * width / PIXELS, 4), rendermode=int(num(e, "rendermode")),
                           color=[round(v * amount ** (1 / 2.2), 1) for v in vec(e, "rendercolor", "255 255 255")])
        else:
            continue
        rows.append(row)
    return rows


def smoke(private, tag, missing, notes):
    """Wzorce emiterów z <Tag>Smoke/smoke.json i dodatkowe emitery z żaru, pary i kurzu (<Tag>Fx/fx.json)."""
    rows, extra, fx = [], [], {}
    path = private / f"{tag}Smoke/smoke.json"
    if path.is_file():
        for e in json.loads(path.read_text())["emitters"]:
            stem = re.sub(r"\.vmt$", "", e["smoke_material"].lower().replace("\\", "/")).rsplit("/", 1)[-1]
            if stem not in SMOKE:
                missing[f"env_smokestack {stem}"] += 1
            rows.append(dict(i=e["index"], w=SMOKE.get(stem, "")))
    else:
        notes.append("brak smoke.json")
    path = private / f"{tag}Fx/fx.json"
    if path.is_file():
        fx = json.loads(path.read_text())

    def angles(way):
        return [round(-math.degrees(math.asin(max(-1, min(1, way[2])))), 2), round(math.degrees(math.atan2(-way[1], way[0])), 2), 0]

    def add(w, e, at, way, **kv):
        extra.append(dict(w=w, name=e["name"], origin=src(at), angles=angles(way), enabled=e.get("enabled", True), event_driven=False,
                          wind_angle=0, wind_speed=0, twist=0, roll=0, max_dist=2000, rendercolor=[round(255 * v) for v in e["color"]], **kv))

    for e in fx.get("embers", ()):
        way, half = e["dir"], e["extent"]
        along = sum(abs(way[k]) * half[k] for k in range(3))
        side = sorted(half)[1] if max(abs(v) for v in way) < .9 else math.sqrt(max(1, math.prod(half) / max(along, 1)))
        add("zar", e, [e["center"][k] - way[k] * along for k in range(3)], way, renderamt=255, base_spread=round(side / 2.54, 2),
            spread_speed=round(e["speed"] / 2.54 * .15, 2), speed=e["speed"] / 2.54, start_size=1.5, end_size=.5, rate=e["density"],
            jet_length=e["speed"] / 2.54 * e["lifetime"])
    for e in fx.get("steam", ()):
        add("para", e, e["pos"], e["dir"], renderamt=round(255 * e["alpha"]), base_spread=0, spread_speed=e["spread"] / 2.54,
            speed=e["speed"] / 2.54, start_size=e["start_size"] / 2.54, end_size=e["end_size"] / 2.54, rate=e["rate"], jet_length=e["length"] / 2.54)
    for e in fx.get("motes", ()):
        life = sum(e["life"]) / 2
        half = e["extent"]
        add("kurz_snop", e, [e["center"][0], e["center"][1], e["center"][2] + half[2] / 2], [0, 0, -1], renderamt=round(255 * e["alpha"]),
            base_spread=round(math.sqrt(half[0] * half[1]) / 2.54, 2), spread_speed=e["speed"] / 2.54 / 2, speed=round(half[2] / 2.54 / life, 3),
            start_size=e["size"][0] / 2.54, end_size=e["size"][1] / 2.54, rate=e["rate"], jet_length=round(half[2] / 2.54, 3))
    for e in fx.get("smoke_volumes", ()):   # obszar dymu: wolne, duże kłęby w całej bryle
        half, life = e["extent"], 10
        size = min(e["width"], 2 * max(half[0], half[1])) / 2.54
        many = min(24, max(2, math.ceil(8 * math.prod(half) / max(e["spacing"], 100) ** 3)))
        add("dym_obszaru", dict(e, color=[sum(c) / 2 for c in zip(*e["color"])]), e["center"], [0, 0, 1], renderamt=round(255 * min(e["density"], 1)),
            base_spread=round(math.sqrt(half[0] * half[1]) / 2.54, 2), spread_speed=e["speed"] / 2.54, speed=round(max(e["speed"] / 2.54 * .2, 1.1), 3),
            start_size=round(size * .8, 2), end_size=round(size, 2), rate=round(many / life, 3), jet_length=round(max(e["speed"] / 2.54 * .2, 1.1) * life, 3))
    return rows, extra, fx


def environment(name, ents, stats, private, tag, fixes):
    """Klasa mapy z danych i siła słońca oraz nieba wobec L01_A."""
    env = next((e for e in ents if e.get("classname") == "light_environment"), None)
    out = {}
    if env:
        rgb, bright, hdr = light_value(env)
        fill, fill_bright, _ = light_value({"_light": env.get("_ambient", "0 0 0 0")})
        fill_hdr = light_value({"_light": "0 0 0 0", "_lightHDR": env.get("_ambientHDR", "1")})[2]
        out = dict(sun=round(bright * hdr / 700, 4), sky=round(fill_bright * fill_hdr / 210, 4))
    lm = stats.get(name.lower(), {}).get("lightmapy", {}).get("hdr", {})
    dark = lm.get("udzial_ciemnych_lum<0.02", 1)
    if not env:
        faces = ROOT / f"Runs/oryginal-dane/lightmap/{name.lower()}.json"
        rows = json.loads(faces.read_text())["sciany"] if faces.is_file() else []
        area = sum(r[7] for r in rows) or 1
        kind = "jaskinia" if sum(r[7] for r in rows if r[16] >= 0) / area > .5 else "wnetrze"
    elif bright * hdr < 150:
        kind = "noc"
    elif dark > .6:
        kind = "jaskinia"
    else:
        r, _, b = ((v / 255) ** 2.2 for v in rgb)
        kind = "zmierzch" if r > 3 * b else "ulica_dzien"
    return fixes.get("class", kind), out


def crowd(rows, ents, patterns):
    """Najwięcej świateł w zasięgu wzroku z jednego punktu (węzły NPC i gracza), bez liczenia zasłon."""
    spots = [ue(vec(e, "origin")) for e in ents if e.get("classname") in ("info_node", "info_player_start")]
    lamps = [(r["p"], patterns.get(r["w"], {}).get("cull", 5000)) for r in rows if not r.get("off")]
    return max((sum(math.dist(s, p) < cull for p, cull in lamps) for s in spots[::4]), default=len(lamps))


def build(name, private, out, lib, stats):
    tag, notes, missing = tag_of(name), [], collections.Counter()
    ents = entities(name, private)
    fixes = lib["maps"].get(name, {})
    seen, props = sources(ents, private, name)
    if not props:
        notes.append("brak props.json")
    beams = [vec(e, "origin") for e in ents if e.get("classname") == "point_spotlight"]
    kind, sky = environment(name, ents, stats, private, tag, fixes)
    rows, why = lights(ents, seen, beams, bool(sky) and kind in ("ulica_dzien", "zmierzch", "jaskinia"), fixes.get("lights", {}))
    fire = fires(ents, missing)
    emitters, extra, fx = smoke(private, tag, missing, notes)
    if fx.get("bubbles"):
        missing["env_bubbles"] += len(fx["bubbles"])
    puffs = sum(e.get("classname") == "env_dustpuff" for e in ents)
    if puffs:
        missing["env_dustpuff"] += puffs
    doc = dict(version=1, map=name, **{"class": kind}, sky=sky, lights=rows, fire=fire, smoke=emitters, smoke_extra=extra,
               fx=dict(beams="snop", rays="promien", sprites="poswiata_ekranowa", moths="cmy", rain="deszcz", sun="tarcza_slonca"))
    if fx.get("precipitation"):
        doc["rain"] = [dict(center=e["center"], extent=e["extent"], color=e["color"], alpha=e["alpha"]) for e in fx["precipitation"] if e["type"] == 0]
    suns = fx.get("suns", ())
    if suns and kind in ("ulica_dzien", "zmierzch"):   # nocą tarczę ma już tekstura nieba
        doc["sun"] = dict(size=suns[0]["size"], color=suns[0]["color"])
    folder = Path(out) if out else private / f"{tag}Lights"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / (f"{name}.json" if out else "lib.json")
    part = path.with_suffix(".part")
    part.write_text(json.dumps(doc, ensure_ascii=False))
    os.replace(part, path)
    if not out:
        add_even(name, private)
    others = {k: len(fx.get(k, ())) for k in ("beams", "rays", "shafts", "sprites", "moths", "precipitation", "suns")}
    covered = len(rows) + len(fire) + sum(bool(r["w"]) for r in emitters) + len(extra) + sum(others.values())
    return dict(map=name, klasa=kind, swiatla=len(rows), bez_zrodla=sum(not w for w in why), wylaczone=sum(bool(r.get("off")) for r in rows),
                wzorce=collections.Counter(r["w"] for r in rows), powody=collections.Counter(why),
                ogien=collections.Counter(r["w"] for r in fire), dym=collections.Counter(r["w"] or "?" for r in emitters + extra),
                inne=others, bez_wzorca=missing, pokryte=covered, razem=covered + sum(missing.values()),
                tlok=crowd(rows, ents, lib["lights"]), uwagi=notes, plik=str(path))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("maps", nargs="+")
    ap.add_argument("--private", default=str(ROOT / "Private"))
    ap.add_argument("--out", help="zapisz <mapa>.json tutaj zamiast w Private/<Tag>Lights")
    ap.add_argument("--report")
    ap.add_argument("--frozen", action="store_true", help="także L00, L01_A, L02_A (gra użyje ich tylko z RB_LIGHTLIB=all)")
    ap.add_argument("--even", action="store_true", help='tylko dopisz "even" do gotowych lib.json (bez ponownego light_fill.py)')
    a = ap.parse_args()
    lib = json.loads(PATTERNS.read_text(encoding="utf-8"))
    stats = json.loads((ROOT / "Docs/Oryginal/tabele/dane-swiatlo.json").read_text(encoding="utf-8"))
    names = MAPS if a.maps == ["all"] else [m.lower() for m in a.maps]
    report = []
    for m in names:
        name = m.upper()
        if m not in MAPS:
            sys.exit(f"nieznana mapa {m}")
        if name in lib["frozen"] and not a.frozen:
            print(f"{name}: zamrożona, pomijam (--frozen, by policzyć)")
            continue
        if a.even:
            if (Path(a.private) / f"{tag_of(name)}Lights/lib.json").is_file():
                print(f"{name}: even {add_even(name, Path(a.private))}")
            continue
        r = build(name, Path(a.private), a.out, lib, stats)
        report.append(r)
        print(f"{name}: {r['klasa']}, światła {r['swiatla']} {dict(r['wzorce'].most_common())}, ogień {sum(r['ogien'].values())}, "
              f"dym {sum(r['dym'].values())}, inne { {k: v for k, v in r['inne'].items() if v} }, pokrycie {100 * r['pokryte'] / max(r['razem'], 1):.1f}%, "
              f"naraz do {r['tlok']}" + (f", bez wzorca {dict(r['bez_wzorca'])}" if r["bez_wzorca"] else "") + (f" [{'; '.join(r['uwagi'])}]" if r["uwagi"] else ""))
    if a.report:
        Path(a.report).write_text(json.dumps(report, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
