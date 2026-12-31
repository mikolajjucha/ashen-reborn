"""Audit of L00: every visible BSP item against what UE has and draws.

Read-only for the game data. Writes only Private/L00Audit/audit.json: one row
per instance (class, id, name, position, model, skin, status, reason) and a
summary table. Exports are read from Private/; the game is not started.
"drawn" means an export and a UE module exist for it, not that a picture was
checked.

Run from the repo root (or a copy of it):
  RB_HOST=<marked copy> RB_PBR=<dir> python3 Tools/l00_audit.py
"""
from __future__ import annotations

import collections
import csv
import json
import math
import os
from pathlib import Path
import struct

import numpy as np

import entities_export as ee
import l00_extras
import mesh

PROJECT = Path(__file__).resolve().parents[1]
PRIVATE = PROJECT / "Private"
CONTENT = PROJECT / "Unreal/Content"
OUT = PRIVATE / "L00Audit"
# Classes which never put anything on the screen by themselves.
INVISIBLE = ("ai_", "ambient_generic", "assault_", "env_fade", "env_fog_controller",
             "env_hudhint", "env_shake", "env_soundscape", "env_tonemap", "env_zoom",
             "filter_", "func_areaportal", "func_clip", "func_mm_avoidsimplify",
             "game_", "info_", "logic_", "math_", "mm_player_inputs", "path_",
             "phys_", "player_speedmod", "point_clientcommand", "point_message",
             "point_teleport", "point_template", "point_viewcontrol",
             "scripted_sequence", "shadow_control", "trigger_", "water_lod",
             "worldspawn", "npc_template_maker", "sky_camera")


def load(path):
    try:
        return json.loads((PRIVATE / path).read_text())
    except (OSError, ValueError):
        return None


def asset(path):
    """Is /Game/a/b/C.C present in this tree?"""
    return (CONTENT / (path.split(".")[0][len("/Game/"):] + ".uasset")).is_file()


def vec(e, key="origin"):
    try:
        return [float(x) for x in e.get(key, "").split()]
    except ValueError:
        return []


def main():
    if not (Path(os.environ["RB_HOST"]).expanduser() / ".ashen-l00-sandbox").is_file():
        raise SystemExit("RB_HOST nie wskazuje oznaczonej lokalnej kopii")
    rows = []

    def row(cls, ident, status, reason="", pos=None, name="", model="", skin=0):
        rows.append(dict(cls=cls, id=ident, name=name, model=model, skin=skin,
                         pos=[round(float(v), 1) for v in pos] if pos is not None else None,
                         status=status, reason=reason))

    ents = ee.read_entities()
    bsp = l00_extras.Bsp()
    scene = load("scene.json") or {}
    props = load("props.json") or {}
    manifest = load("L00Entities/entities.json") or {}
    extras = load("L00Extras/extras.json") or {}
    extras_ready = (PRIVATE / "L00Extras/ready.json").is_file()

    # --- world faces (Tools/mesh.py world()) ---
    for face in range(bsp.world):
        _, _, _, num, tid, di, _, _ = bsp.faces[face]
        *_, flags, j = bsp.infos[tid]
        name = bsp.tex[j][0]
        if num < 3:
            continue
        cls = "world displacement" if di >= 0 else "world face"
        if flags & (0x80 | 4 | 2):
            row("world nodraw/sky", face, "invisible", "nodraw/sky", model=name)
        elif name.startswith(("tools/", "effects/", "decals/", "sprites/")):
            tool = any(r["kind"] == "tool" and r["id"] == face for r in extras.get("rows", []))
            row("world tools face", face, "drawn" if tool and extras_ready else "missing",
                "L00Extras" if tool else "pominięte przez mesh.world()",
                pos=bsp.triangles(face).reshape(-1, 3).mean(0), model=name)
        else:
            row(cls, face, "drawn", "L00Stone/L00Water", model=name)

    # --- static props: every instance by position, model and skin ---
    paths = props.get("paths", {})
    placed = collections.defaultdict(list)
    for r in scene.get("rows", []):
        placed[r[0].rsplit(".", 1)[-1]].append((r[1:4], r[0]))
    dark = [p for _, p in extras.get("replaced", [])]
    g = mesh.lump(35)
    offset, length = struct.unpack_from("<ii", g, 16)
    sprp = mesh.b[offset:offset + length]
    count = struct.unpack_from("<i", sprp, 0)[0]
    names = [sprp[4 + 128 * i:132 + 128 * i].split(b"\0")[0].decode("latin1").lower().replace("\\", "/")
             for i in range(count)]
    p = 4 + 128 * count
    p += 4 + 2 * struct.unpack_from("<i", sprp, p)[0]
    total = struct.unpack_from("<i", sprp, p)[0]
    p += 4
    stride = (len(sprp) - p) // total
    for i in range(total):
        q = p + i * stride
        x, y, z, _, _, _, kind = struct.unpack_from("<6fH", sprp, q)
        skin = struct.unpack_from("<i", sprp, q + 32)[0]
        name, here = names[kind], ee.game((x, y, z))
        if name.startswith("models/fx/"):
            row("prop_static fx", i, "missing", "snop światła (addytywny), pomijany przez eksport",
                (x, y, z), model=name, skin=skin)
            continue
        key = paths.get(name)
        hit = [a for pos, a in placed.get(key, []) if math.dist(pos, here) < 3]
        status, why = "drawn", "Details"
        if not key or not hit:
            status, why = "missing", "brak w scene.json"
        elif not asset(hit[0]):
            status, why = "missing", "brak assetu " + hit[0]
        elif skin and name == l00_extras.SPIDER and skin == l00_extras.DARK_SKIN:
            fixed = extras_ready and any(math.dist(here, d) < 3 for d in dark)
            status, why = ("drawn", "Details + materiał zgaszony (L00Extras)") if fixed \
                else ("wrong", "UE rysuje skin 0 (świecąca), mapa ma skin 2")
        elif skin:
            status, why = "wrong", "skin %d niewybierany" % skin
        row("prop_static", i, status, why, (x, y, z), model=name, skin=skin)

    # --- overlays and infodecals ---
    for r in extras.get("rows", []):
        if r["kind"] not in ("overlay", "decal"):
            continue
        cls = "info_overlay" if r["kind"] == "overlay" else "infodecal"
        if not r["triangles"]:
            row(cls, r["id"], "invisible", "brak ścian pod nakładką (także w grze)",
                r["pos"], model=r["material"])
        else:
            row(cls, r["id"], "drawn" if extras_ready else "missing",
                "L00Extras" if extras_ready else "niezaimportowane", r["pos"], model=r["material"])
    if not extras:
        for i in range(len(mesh.lump(45)) // 352):
            row("info_overlay", i, "missing", "brak eksportu")

    # --- entities ---
    slots = {s["entity"]: s for s in manifest.get("slots", [])}
    ignored = {s["entity"]: s for s in manifest.get("ignored", [])}
    rope_spans = 0
    spans = PRIVATE / "L00Ropes/spans.csv"
    if spans.is_file():
        rope_spans = sum(1 for _ in csv.reader(spans.open()))
    fire = load("Fire/fire.json") or {}
    fires = [r["origin"] for m in fire.get("maps", []) if m.get("name") == "L00" for r in m["rows"]]
    smoke = load("L00Smoke/smoke.json") or {}
    for i, e in enumerate(ents):
        cls = e.get("classname", "")
        if cls.startswith(INVISIBLE) or cls == "infodecal":
            continue
        pos = vec(e) or None
        model = e.get("model", "").replace("\\", "/")
        common = dict(pos=pos, name=e.get("targetname", ""), model=model)
        if cls in ("light", "light_spot"):
            here = ee.game(pos)
            ok = any(math.dist(here, l[:3]) < 6 for l in scene.get("lights", []))
            row("light", i, "drawn" if ok else "not-emitted",
                "" if ok else "światło bez wiersza w scene.json", **common)
        elif cls in ("env_fire", "env_torch", "env_sprite"):
            if "glint" in model:
                row("env_sprite glint", i, "missing", "błysk podpowiedzi samouczka", **common)
                continue
            ok = any(math.dist(pos, f) < 3 for f in fires)
            row(cls, i, "drawn" if ok else "missing", "AshenFire" if ok else "brak w fire.json", **common)
        elif cls in ("env_smokestack", "env_physexplosion"):
            ok = cls == "env_smokestack" and smoke.get("count")
            row(cls, i, "conditional" if ok else "missing",
                "AshenSmoke; emitery wyłączone czekają na zdarzenie" if ok else "efekt zdarzenia", **common)
        elif cls in ("env_entity_MM_Fx", "mm_butterflies", "point_spotlight"):
            row(cls, i, "missing", {"mm_butterflies": "ćmy (cząsteczki gry) bez odpowiednika",
                                    "point_spotlight": "stożek światła (addytywny) bez odpowiednika",
                                    "env_entity_MM_Fx": "efekt kryształu/drzwi bez odpowiednika"}[cls], **common)
        elif cls in ("move_rope", "keyframe_rope", "move_ropeserver"):
            row("rope node", i, "drawn" if rope_spans else "missing",
                "L00Ropes/AshenChain (%d wierszy spans.csv; węzły nie porównane pojedynczo)" % rope_spans, **common)
        elif cls == "func_smokevolume":
            row(cls, i, "replaced", "mgła objętościowa -> mgła wysokościowa UE", **common)
        elif cls == "item_crate":
            ok = extras_ready and any(r["kind"] == "item_crate" and r["id"] == i for r in extras.get("rows", []))
            row(cls, i, "drawn" if ok else "missing",
                "L00Extras; rozbicia nie widać (wtyczka nie zgłasza item_)" if ok else "niezaimportowany", **common)
        elif cls.startswith("weapon_"):
            row(cls, i, "drawn", "AshenChest (miecz w skrzyni po otwarciu)", **common)
        elif cls.startswith("npc_"):
            row("npc", i, "conditional", "AshenRig z pakietów gry (z szablonu/AI)", **common)
        elif model.startswith("*"):
            if not any(True for _ in bsp_faces(bsp, int(model[1:]))):
                row(cls, i, "invisible", "brush bez widocznych ścian", **common)
            elif i in slots and slots[i]["mesh"]:
                ok = asset(slots[i]["asset"])
                row(cls, i, "drawn" if ok else "missing", "L00Entities (EN01)" if ok else "brak assetu", **common)
            else:
                why = ignored.get(i, {}).get("reason", "klasa pomijana")
                if "brak widocznych" in why:
                    why = "klocek tools/toolsblack na linie (czarny w grze), pomijany przez eksport encji"
                row(cls, i, "invisible" if "mgły" in why else "missing", why, **common)
        elif model.lower().endswith(".mdl"):
            s = slots.get(i)
            skin = int(float(e.get("skin", 0) or 0))
            if s and s["mesh"]:
                ok = asset(s["asset"])
                status, why = ("drawn", "L00Entities (EN01)") if ok else ("missing", "brak assetu " + s["asset"])
            else:
                why = ignored.get(i, {}).get("reason", "klasa nieobsługiwana")
                if "moving 9" in why:
                    status, why = "missing", "moving 98/99: channel.py szuka stałych id 98/99, gra daje inne"
                elif why.startswith("rysuje"):
                    status = "conditional"
                    why += " (z pakietów gry)"
                else:
                    status = "missing"
            row(cls, i, status, why, skin=skin, **common)
        else:
            row(cls, i, "missing", "klasa bez obsługi", **common)

    table = collections.defaultdict(collections.Counter)
    for r in rows:
        table[r["cls"]][r["status"]] += 1
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "audit.json").write_text(json.dumps(
        dict(extras_ready=extras_ready, summary={k: dict(v) for k, v in sorted(table.items())}, rows=rows),
        ensure_ascii=False, indent=1) + "\n")
    states = ("drawn", "conditional", "replaced", "invisible", "not-emitted", "wrong", "missing")
    print("%-24s %6s " % ("klasa", "mapa") + " ".join("%11s" % s for s in states))
    for cls, c in sorted(table.items()):
        print("%-24s %6d " % (cls, sum(c.values())) + " ".join("%11d" % c[s] for s in states))
    print("->", OUT / "audit.json")


def bsp_faces(bsp, index):
    row = mesh.items(14, "9f4i")[index]
    for face in range(row[11], row[11] + row[12]):
        *_, flags, j = bsp.infos[bsp.faces[face][4]]
        if not flags & (0x80 | 4 | 2) and not bsp.tex[j][0].startswith(("effects/", "decals/", "sprites/", "tools/tooltrigger", "tools/toolstrigger")):
            yield face


if __name__ == "__main__":
    main()
