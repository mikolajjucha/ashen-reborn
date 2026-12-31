"""Cutscene data of L00, L01_A and L02_A for Bridge/scenes.py.

Writes Private/Scenes/<map>.json from the marked local RB_HOST copy: spoken
lines of every logic_choreographed_scene with their caption, all env_fade
entities and the starting points of the scripted cameras.

    RB_HOST=... python3 Tools/scenes_export.py [--table]
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import struct
import sys

import assets

PROJECT = Path(__file__).resolve().parents[1]
OUT = Path(os.getenv("RB_SCENES_OUT") or PROJECT / "Private/Scenes")
MAPS = {"l00": "ashen_r2/maps/l00.bsp", "l01_a": "ashen_scenery/maps/l01_a.bsp",
        "l02_a": "ashen_scenery/maps/l02_a.bsp"}
LANGUAGE = os.getenv("RB_SCENES_LANG", "english")


def entities(path):
    data = path.read_bytes()
    offset, size = struct.unpack_from("<ii", data, 8)
    text = data[offset:offset+size].decode("latin1")
    return [re.findall(r'"([^"]*)"\s*"([^"]*)"', block)
            for block in re.findall(r"\{([^{}]*)\}", text)]


def captions():
    found = {}
    pattern = re.compile(rf"mm/resource/{LANGUAGE}/closecaption_speech_\w+\.txt")
    for name in sorted(filter(pattern.fullmatch, assets.files)):
        raw = assets.get(name)
        text = raw.decode("utf-16" if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8", "replace")
        text = re.sub(r"^\s*//.*$", "", text, flags=re.M)
        for key, value in re.findall(r'"([^"\n]+)"[ \t]+"((?:[^"\\]|\\.)*)"', text):
            value = re.sub(r"<[^>]*>", "", value).replace('\\"', '"').replace("\\n", " ")
            found[key.lower()] = " ".join(value.split())
    return found


def floats(text, count):
    values = [float(x) for x in text.split()]
    return (values + [0.0]*count)[:count]


def read_scene(name, texts):
    path = "mm/" + name.lower().replace("\\", "/")
    if path not in assets.files:
        return None
    source = assets.get(path).decode("latin1")
    lines, silent, kinds, length = [], [], set(), 0.0
    for kind, body in re.findall(r'event (\w+) "[^"]*"\s*\{(.*?)\n    \}', source, re.S):
        kinds.add(kind)
        start, end = floats(re.search(r"time (\S+ \S+)", body)[1], 2)
        length = max(length, start, end)
        if kind != "speak" or re.search(r'active "?0', body):
            continue
        sound = re.search(r'param "([^"]*)"', body)[1]
        token = re.search(r'cctoken "([^"]*)"', body)
        text = texts.get((token and token[1] or sound).lower(), "")
        if text:
            lines.append([round(start, 3), round(max(end, start+1), 3), text])
        else:
            silent.append(sound)
    return dict(file=path[3:], lines=sorted(lines), length=round(length, 3),
                kinds=sorted(kinds), silent=silent)


def sees_only_sky(path):
    """Test for a camera whose potentially visible set holds nothing but sky.

    Such a scene room is a closed box of sky faces. Source draws none of the
    level around it, UE has to be told so.
    """
    data = path.read_bytes()

    def rows(index, layout):
        offset, size = struct.unpack_from("<ii", data, 8 + 16*index)
        size -= size % struct.calcsize("<" + layout)
        return list(struct.iter_unpack("<" + layout, data[offset:offset+size]))

    planes, nodes = rows(1, "4f4x"), rows(5, "3i20x")
    leaves, listed = rows(10, "4xh14x2H8x"), rows(16, "H")
    faces, surfaces = rows(7, "10xh44x"), rows(6, "88xi4x")
    base, = struct.unpack_from("<i", data, 8 + 16*4)
    count, = struct.unpack_from("<i", data, base)

    def test(point):
        node = 0
        while node >= 0:
            plane, front, back = nodes[node]
            x, y, z, d = planes[plane]
            node = front if x*point[0] + y*point[1] + z*point[2] >= d else back
        cluster = leaves[-1-node][0]
        if not 0 <= cluster < count:
            return False
        at = base + struct.unpack_from("<i", data, base + 4 + 8*cluster)[0]
        visible, k = set(), 0
        while k < count:
            if data[at]:
                visible.update(k+j for j in range(8) if data[at] >> j & 1)
                k, at = k + 8, at + 1
            else:
                k, at = k + 8*max(1, data[at+1]), at + 2
        seen = {listed[i][0] for c, first, n in leaves if c in visible for i in range(first, first+n)}
        flags = [surfaces[faces[i][0]][0] for i in seen if faces[i][0] >= 0]
        return any(f & 6 for f in flags) and all(f & 0x86 for f in flags)
    return test


def export(level, path, texts):
    rows = [dict(e) for e in entities(path)]
    scenes, fades, cameras, problems = {}, {}, [], []
    for e in rows:
        kind, name = e.get("classname"), e.get("targetname", "").lower()
        if kind == "logic_choreographed_scene" and name:
            scene = read_scene(e.get("SceneFile", ""), texts)
            if scene is None:
                problems.append(e.get("SceneFile", ""))
                continue
            scene.update(actor=e.get("target1", "").lower(), busy=e.get("busyactor", "1") == "1")
            scenes[name] = scene
        elif kind == "env_fade" and name:
            flags = int(e.get("spawnflags", "0"))
            fades[name] = dict(fade_in=bool(flags & 1), stay=bool(flags & 8),
                               rgb=floats(e.get("rendercolor", ""), 3),
                               alpha=float(e.get("renderamt", "255")),
                               duration=float(e.get("duration", "0")), hold=float(e.get("holdtime", "0")))
        elif kind == "point_viewcontrol":
            cameras.append(floats(e["origin"], 3))
    only_sky = sees_only_sky(path)
    return dict(map=level, language=LANGUAGE, scenes=scenes, fades=fades, cameras=cameras,
                sky_only=[c for c in cameras if only_sky(c)],
                missing=sorted(set(problems))), rows


def table(level, data, path):
    """Markdown rows: scene, what starts it, what it needs."""
    causes = {}
    for pairs in entities(path):
        own = dict(pairs)
        source = f"{own.get('classname')} {own.get('targetname', '')}".strip()
        for key, value in pairs:
            part = value.split(",")
            if len(part) >= 4 and part[1].lower() in ("start", "enable", "fade"):
                delay = f" +{part[3]} s" if part[3] not in ("0", "") else ""
                causes.setdefault((part[0].lower(), part[1].lower()), []).append(f"{source} {key}{delay}")
    print(f"\n### {level}: sceny .vcd\n\n| Scena | Uruchamia | Aktor | Długość | Zdarzenia | Napisy |\n|---|---|---|---:|---|---|")
    for name, s in data["scenes"].items():
        why = "; ".join(dict.fromkeys(causes.get((name, "start"), ["brak wejścia Start w mapie"])))
        note = f"{len(s['lines'])}" + (f" (bez tekstu: {', '.join(s['silent'])})" if s["silent"] else "")
        print(f"| {name} | {why} | {s['actor'] or '-'} | {s['length']:.1f} s | {', '.join(s['kinds'])} | {note} |")
    if data["fades"]:
        print(f"\n### {level}: zaciemnienia\n\n| env_fade | Uruchamia | Rodzaj |\n|---|---|---|")
        for name, f in data["fades"].items():
            why = "; ".join(dict.fromkeys(causes.get((name, "fade"), ["-"])))
            print(f"| {name} | {why} | {'z koloru' if f['fade_in'] else 'do koloru'} {f['rgb']}, {f['duration']} s, trzyma {f['hold']} s |")


def main():
    texts = captions()
    if len(texts) < 100:
        sys.exit(f"Brak napisów dla języka {LANGUAGE}")
    OUT.mkdir(parents=True, exist_ok=True)
    for level, relative in MAPS.items():
        path = assets.root.parent / relative
        data, _ = export(level, path, texts)
        (OUT / f"{level}.json").write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        if "--table" in sys.argv:
            table(level, data, path)
        else:
            print(level, "scenes", len(data["scenes"]), "with text", sum(bool(s["lines"]) for s in data["scenes"].values()),
                  "fades", len(data["fades"]), "cameras", len(data["cameras"]), "sky only", len(data["sky_only"]), "missing", data["missing"])


if __name__ == "__main__":
    main()
