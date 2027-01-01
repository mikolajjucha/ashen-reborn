#!/usr/bin/env python3
"""Eksport encji i połączeń I/O każdej mapy dla AshenLogicCore.h.

Wynik: Private/Logic/<mapa>.lg (dane gry, nie rozpowszechniać). Tylko odczyt VPK.
Format (pola rozdzielone tabulatorem):
  M mapa źródło | E id klasa | K klucz wartość | B minx miny minz maxx maxy maxz
  O wyjście cel wejście parametr opóźnienie razy włączone
Uruchom: python3 -I Tools/logic_export.py [--out KATALOG] [mapa ...]
"""
import collections, struct, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "oryginal"))
from dane_lib import map_entities, maps  # noqa: E402


def clean(s):
    return s.replace("\t", " ").replace("\r", " ").replace("\n", " ")


def connection(v):
    """Dark Messiah: cel,wejście,parametr,opóźnienie,razy[,włączone[,komentarz]]."""
    f = v.replace("\x1b", ",").split(",")
    if len(f) < 5:
        return None
    try:
        delay, times = float(f[3] or 0), int(f[4])
    except ValueError:
        return None
    on = int(f[5]) if len(f) > 5 and f[5].strip().isdigit() else 1
    return f[0], f[1], f[2], delay, times, on


def brush_bounds(bsp):
    # Dark Messiah: rekord modelu ma 52 bajty (zwykły Source 48, o jedno pole mniej).
    raw = bsp.lump(14)
    return [struct.unpack_from("<6f", raw, i) for i in range(0, len(raw) - 51, 52)]


def export(name, out):
    ents, source, bsp = map_entities(name)
    bounds = brush_bounds(bsp)
    lines = ["M\t%s\t%s" % (name, source)]
    stats = collections.Counter()
    for i, pairs in enumerate(ents):
        keys, conns = {}, []
        for k, v in pairs:
            c = connection(v)
            if c and (k.startswith("On") or k.startswith("Out") or k not in keys):
                if k.lower() in ("origin", "angles", "movedir", "rendercolor"):
                    c = None
            if c and c[0] and c[1]:
                conns.append((k,) + c)
            else:
                keys.setdefault(k, v)
        lines.append("E\t%d\t%s" % (i, clean(keys.get("classname", "?"))))
        stats["encji"] += 1
        for k, v in keys.items():
            if k != "classname":
                lines.append("K\t%s\t%s" % (clean(k), clean(v)))
        model = keys.get("model", "")
        if model.startswith("*") and model[1:].isdigit() and int(model[1:]) < len(bounds):
            lines.append("B\t" + "\t".join("%g" % x for x in bounds[int(model[1:])]))
        for k, target, inp, par, delay, times, on in conns:
            lines.append("O\t%s\t%s\t%s\t%s\t%g\t%d\t%d" % (
                clean(k), clean(target), clean(inp), clean(par), delay, times, on))
            stats["polaczen"] += 1
    (out / (name + ".lg")).write_text("\n".join(lines) + "\n", encoding="utf-8")
    return stats


def main(argv):
    out = Path(__file__).resolve().parents[1] / "Private" / "Logic"
    if argv[:1] == ["--out"]:
        out, argv = Path(argv[1]), argv[2:]
    out.mkdir(parents=True, exist_ok=True)
    total = collections.Counter()
    # Kampania to 32 mapy l00..l12_c; menu i mapy pokazowe pomijamy.
    chosen = argv or [m for m in maps() if m.startswith("l")]
    for m in chosen:
        s = export(m, out)
        total.update(s)
        print(m, s["encji"], s["polaczen"])
    print("map", len(chosen), dict(total))


if __name__ == "__main__":
    main(sys.argv[1:])
