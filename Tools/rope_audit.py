#!/usr/bin/env python3
"""Spis F6 z lokalnej kopii RB_HOST i obecnych eksportów UE.

python3 -B -I Tools/rope_audit.py --out KATALOG_RUN
Wyniki zawierają dane gry. Trzymać lokalnie.
"""

import argparse
import csv
import fnmatch
import json
import math
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / subdir) for subdir in ("Tools", "Tools/oryginal", "Bridge")]
from dane_lib import HOST, map_entities, parse_entities, static_props
from entlump import loaded
from levels import LEVELS

CLIENT_ROPE = {"move_rope", "keyframe_rope"}
SERVER_ROPE = {"move_ropeserver", "keyframe_ropeserver"}
ROPES = CLIENT_ROPE | SERVER_ROPE
JOINTS = {"phys_hinge", "phys_ballsocket"}
FIXTURE = re.compile(
    r"lustre|chandelier|lamp|lantern|spiderlight|cens[eo]|enscensoir|applique|"
    r"luminaire|torch|candle|brazier",
    re.IGNORECASE,
)


def point(value):
    return tuple(map(float, value.split())) if value else (0., 0., 0.)


def read_json(path):
    return json.loads(path.read_text()) if path.is_file() else {}


def detail_lamps(level, bsp):
    directory = ROOT / "Private"
    if level != LEVELS[0]:
        directory /= level.name
    manifest = read_json(directory / "props.json")
    scene = read_json(directory / "scene.json")
    aliases = manifest.get("paths", {})
    shared = manifest.get("shared", {})
    scene_points = defaultdict(list)
    for path, x, y, z, *_ in scene.get("rows", []):
        scene_points[path.rsplit(".", 1)[-1]].append((x, y, z))

    for index, (model, pos, _, _, solid, _) in enumerate(static_props(bsp)[0], 1):
        if not FIXTURE.search(Path(model).stem):
            continue
        alias = aliases.get(model, "")
        key = shared.get(alias, alias)
        ue = ((pos[0] - 1408) * 2.54, (320 - pos[1]) * 2.54, (pos[2] + 416) * 2.54)
        matched = any(math.dist(ue, at) < 2.54 for at in scene_points[key])
        yield dict(id=f"sprp:{index}", model=model, origin=pos, solid=solid,
                   dec="oprawa stała", ue="sztywna siatka" if matched else "brak dopasowania w scenie")


def classify_ropes(raw, entities, by_name, joint_ends):
    nodes = {index for index, row in enumerate(entities) if row["classname"] in ROPES}
    links = defaultdict(set)
    problems = defaultdict(set)
    choices = {}

    for index in nodes:
        row = entities[index]
        name = row.get("targetname", "").casefold()
        if row["classname"] in SERVER_ROPE:
            problems[index].add("lina serwerowa")
        for key in ("collide", "breakable", "barbed", "trapsecret", "spawnflags",
                    "parentname", "startdisabled", "effects"):
            if row.get(key, "0") not in ("", "0", "0.0"):
                problems[index].add(key)
        if row.get("rendermode") == "10":
            problems[index].add("ukryta")
        if any(key.lower().startswith("on") for key, _ in raw[index]):
            problems[index].add("wyjście I/O")
        if name and (len(by_name[name]) != 1 or name in joint_ends):
            problems[index].add("niejednoznaczna nazwa lub zaczep więzu")
        target = row.get("nextkey", "").casefold()
        if not target:
            continue
        options = [end for end in by_name[target] if end != index]
        if len(options) != 1 or options[0] not in nodes:
            problems[index].add("niejednoznaczny lub obcy NextKey")
        for end in options:
            if end in nodes:
                links[index].add(end)
                links[end].add(index)
        if options:
            start = point(row.get("origin"))
            choices[index] = min(options, key=lambda end: math.dist(start, point(entities[end].get("origin"))))

    rope_names = {entities[index].get("targetname", "").casefold() for index in nodes} - {""}
    for owner, pairs in enumerate(raw):
        for key, value in pairs:
            key = key.casefold()
            if key == "targetname" or (owner in nodes and key == "nextkey"):
                continue
            targets = []
            if key.startswith("on"):
                destination = re.split("[,\x1b]", value, maxsplit=1)[0].casefold()
                targets = (fnmatch.filter(rope_names, destination) if "*" in destination
                           else [destination])
            elif key == "parentname":
                targets = [value.split(",", 1)[0].casefold()]
            elif value.casefold() in rope_names:
                targets = [value.casefold()]
            for target in targets:
                if target not in rope_names:
                    continue
                for index in by_name[target]:
                    problems[index].add("odwołanie innej encji lub I/O")

    reasons = {}
    while nodes:
        component = set()
        stack = [min(nodes)]
        while stack:
            index = stack.pop()
            if index not in component:
                component.add(index)
                stack.extend(links[index] - component)
        nodes -= component
        cause = sorted(set().union(*(problems[index] for index in component)))
        if not cause and not any(index in choices for index in component):
            cause = ["brak odcinka z określoną długością"]
        for index in component:
            reasons[index] = cause
    return reasons, choices


def span_signature(row, target):
    start, end = point(row.get("origin")), point(target.get("origin"))
    slack = float(row.get("slack", "100"))
    length = max(0, int(math.dist(start, end)) + slack - 100)
    if row.get("dangling") == "1":
        end = (start[0], start[1], start[2] - length)
    return start, end, float(row.get("width", "2"))


def rope_export(level, candidates):
    directory = ROOT / "Private" / f"{level.tag}Ropes"
    assets = ROOT / "Unreal/Content" / directory.name
    source = directory / "spans.csv"
    span_rows = []
    sway = (ROOT / "Unreal/Content/L00Ambient/M_Chain.uasset").is_file()
    if source.is_file():
        with source.open(newline="") as stream:
            for index, (group, shape, width, *coords) in enumerate(csv.reader(stream), 1):
                start, end = tuple(map(float, coords[:3])), tuple(map(float, coords[-3:]))
                matches = [
                    key for key, (a, b, w) in candidates.items()
                    if abs(float(width) - w) < .001 and math.dist(start, a) < .01
                    and math.dist(end, b) < .01
                ]
                if not (assets / shape / "StaticMeshes" / f"{shape}.uasset").is_file():
                    state = "brak siatki"
                elif level == LEVELS[0] and group == "static" and shape == "ChainLink" and sway:
                    state = "objęty shaderem kołysania"
                elif group != "static":
                    state = "sztywny, widoczność z Source"
                else:
                    state = "sztywny"
                span_rows.append(dict(csv=index, group=group, shape=shape, origin=start,
                                      end=end, matches=matches, ue=state))
    if level == LEVELS[0] and (assets / "ChainLink/StaticMeshes/ChainLink.uasset").is_file():
        for group, state in (("do wspinania", "sztywny"),
                             ("po zerwaniu", "sztywny, widoczność z Source")):
            span_rows.append(dict(group=group, shape="ChainLink", matches=[], ue=state,
                                  dodatkowy=True))
    return span_rows


def inspect(level):
    name = level.name.lower()
    raw, source, bsp = map_entities(name)
    if override := loaded(name):
        lump, source = override
        raw = parse_entities(lump.decode("latin1"))
    entities = [{key.casefold(): value for key, value in row} for row in raw]
    by_name = defaultdict(list)
    joints = {}
    joint_ends = set()
    for index, entity in enumerate(entities):
        entity.setdefault("classname", "")
        if target := entity.get("targetname"):
            by_name[target.casefold()].append(index)
        if entity["classname"] in JOINTS:
            ends = [entity[key].casefold() for key in ("attach1", "attach2") if entity.get(key)]
            joints[index] = ends
            joint_ends.update(ends)

    def label(index):
        row = entities[index]
        return dict(n=index + 1, id=row.get("id"), name=row.get("targetname", ""),
                    cls=row["classname"], origin=point(row.get("origin")))

    reasons, choices = classify_ropes(raw, entities, by_name, joint_ends)
    spans = rope_export(level, {index + 1: span_signature(entities[index], entities[end])
                              for index, end in choices.items()})
    ropes = []
    for index, why in sorted(reasons.items()):
        row = entities[index]
        item = label(index)
        item.update(next=row.get("nextkey"), material=row.get("ropematerial"),
                    slack=row.get("slack"), width=row.get("width"),
                    dangling=row.get("dangling"), reasons=why)
        item["dec"] = ("Source" if why else "ozdoba") if index in choices else (
            "węzeł Source" if why else "węzeł ozdoby")
        ropes.append(item)

    lamps = list(detail_lamps(level, bsp))
    for index, row in enumerate(entities):
        model = row.get("model", "")
        if not model.casefold().endswith(".mdl") or not FIXTURE.search(Path(model).stem):
            continue
        attached = row.get("targetname", "").casefold() in joint_ends
        dec = "Source: więzy" if attached else (
            "Source: bryła fizyczna" if row["classname"].startswith("prop_physics") else "oprawa bez dowodu zawieszenia")
        # Położenie encji modelowej może przychodzić z Source. Sam spis
        # encji nie pozwala liczyć jej jako nieruchomej siatki UE.
        lamps.append(dict(label(index), model=model, solid=row.get("solid"),
                          parent=row.get("parentname"), dec=dec))
    constraints = []
    for index, ends in joints.items():
        bodies = [dict(label(end), model=entities[end].get("model"),
                       solid=entities[end].get("solid"))
                  for name in ends for end in by_name[name]]
        constraints.append(dict(label(index), attach=ends, bodies=bodies,
                                dec="Source: brak dowodu dekoracyjnej, niekolidującej bryły"))
    return dict(lump=source, ropes=ropes, spans_ue=spans, joints=constraints, lamps=lamps)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if not (HOST / ".ashen-l00-sandbox").is_file():
        parser.error("Wymagana oznaczona kopia RB_HOST")
    args.out.mkdir(parents=True, exist_ok=True)
    result = {level.name: inspect(level) for level in LEVELS}
    with (args.out / "spis.json").open("w") as stream:
        json.dump(result, stream, ensure_ascii=False, indent=1)
    with (args.out / "mapy.csv").open("w", newline="") as stream:
        out = csv.writer(stream)
        out.writerow(["mapa", "encje_lin", "odcinki_ozdobne", "odcinki_Source",
                      "węzły_bez_odcinka", "ozdobne_w_UE", "sztywne_ozdobne_w_UE",
                      "odcinki_UE", "sztywne_w_UE", "shader_kołysania", "włączane_z_Source",
                      "brak_siatki", "zawiasy_Source", "kulowe_Source",
                      "oprawy", "oprawy_na_więzach", "oprawy_sztywne_w_UE"])
        for name, result_map in result.items():
            ropes, spans, joints, lamps = (result_map[key] for key in ("ropes", "spans_ue", "joints", "lamps"))
            dec = Counter(row["dec"] for row in ropes)
            ornaments = {row["n"] for row in ropes if row["dec"] == "ozdoba"}
            measured = [row for row in spans if len(row["matches"]) == 1
                        and row["matches"][0] in ornaments and row["group"] == "static"]
            state = Counter(row["ue"] for row in spans)
            out.writerow([name, len(ropes), dec["ozdoba"], dec["Source"], len(ropes) - dec["ozdoba"] - dec["Source"],
                          sum(row["ue"] != "brak siatki" for row in measured),
                          sum(row["ue"] == "sztywny" for row in measured),
                          len(spans), state["sztywny"], state["objęty shaderem kołysania"],
                          state["sztywny, widoczność z Source"], state["brak siatki"],
                          sum(row["cls"] == "phys_hinge" for row in joints),
                          sum(row["cls"] == "phys_ballsocket" for row in joints),
                          len(lamps), sum(row["dec"] == "Source: więzy" for row in lamps),
                          sum(row.get("ue") == "sztywna siatka" for row in lamps)])


if __name__ == "__main__":
    main()
