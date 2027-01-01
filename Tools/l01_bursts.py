"""One-shot effects of a later map: explosions, dust bursts, thrown debris.

Writes Private/<TAG>Bursts/bursts.json for RB_MAP (Tools/maps.py) from the
entities of the marked RB_HOST copy. Bridge/bursts.py matches the rows with
the console echo of their input and sends XP01; AshenBursts.h draws them. No
UE import: the pictures are those of <TAG>Smoke.

``trails``: smoke emitters which ride on a moving parent (ballista shots,
falling masonry): ``emitter`` in smoke.json, drawn ``slot`` of entities.json and
the values of the env_smokestack.

  RB_HOST=<marked copy> RB_MAP=l01_a python3 Tools/l01_bursts.py
"""
import json
import os
from pathlib import Path

import mesh
import model
from entities_export import read_entities, vector
from l01_entities import map_file
from maps import MAP, TAG

PRIVATE = Path(__file__).resolve().parents[1] / "Private"
OUT = PRIVATE / (TAG + "Bursts")
# class -> (kind, input that fires it). env_physexplosion only pushes and
# env_shake only moves the view: neither draws anything.
KINDS = {
    "env_explosion": ("blast", "Explode"),
    "env_ar2explosion": ("cloud", "Explode"),
    "env_dustpuff": ("puff", "SpawnDust"),
    "env_shooter": ("shoot", "Shoot"),
}
NO_FIREBALL, NO_SMOKE = 4, 8  # env_explosion spawnflags


def number(entity, key, default=0.0):
    try:
        return float(entity.get(key, default))
    except ValueError:
        return float(default)


def colour(entity, key):
    return [round(min(max(c, 0), 255) / 255, 3) for c in vector(entity, key)] if key in entity else [1, 1, 1]


def material(path):
    """Break family of FEntities for a thrown model."""
    if any(word in path for word in ("stone", "boulder", "rock")):
        return "Stone"
    return "Wood"


def row(entity, slots):
    kind, fire = KINDS[entity["classname"]]
    out = dict(name=entity.get("targetname", ""), input=fire, kind=kind,
               origin=[round(v, 2) for v in vector(entity, "origin")],
               angles=[round(v, 2) for v in vector(entity, "angles")])
    parent = entity.get("parentname")
    if parent in slots:
        out["parent"] = slots[parent]
    if kind == "blast":
        flags = int(number(entity, "spawnflags"))
        out.update(size=number(entity, "iMagnitude", 100), fire=not flags & NO_FIREBALL, smoke=not flags & NO_SMOKE)
    elif kind == "cloud":
        out.update(count=int(number(entity, "particlesnumber", 32)), radius=number(entity, "dustradius", 32),
                   start=number(entity, "duststartsize", 8), end=number(entity, "dustendsize", 32),
                   life=number(entity, "dustlifetime", 4), spread=number(entity, "dustlifetimedelta", 6),
                   fade=number(entity, "dustfadeintime", .25), alpha=number(entity, "dustalpha", .3),
                   color=colour(entity, "dustcolor"))
    elif kind == "puff":
        out.update(size=number(entity, "scale", 8), speed=number(entity, "speed", 16), color=colour(entity, "color"))
    else:
        path = "models/" + entity["shootmodel"].lower().replace("\\", "/").removeprefix("models/")
        xyz = model.data(path)[2][:, 4:7]
        out.update(model=path, material=material(path), size=round(float((xyz.max(0) - xyz.min(0)).max()), 1),
                   count=int(number(entity, "m_iGibs", 1)), speed=number(entity, "m_flVelocity", 200),
                   variance=number(entity, "m_flVariance", .15), life=number(entity, "m_flGibLife", 4),
                   turn=vector(entity, "gibangles"))
    return out


def trails(entities, rows):
    """An emitter and a drawn prop with the same moving parent."""
    path = PRIVATE / (TAG + "Smoke/smoke.json")
    if not path.is_file():
        return []
    # Far things of l01_items.py have their mesh there; those in the 3D skybox
    # leave smoke of apparent size, tinted by the fog of the sky.
    items = PRIVATE / (TAG + "Items/items.json")
    items = json.loads(items.read_text()) if items.is_file() else dict(fill=[], fog={}, scale=1)
    fill = {row["entity"]: row for row in items["fill"]}
    rows = [{**slot, **fill.get(slot["entity"], {})} for slot in rows]
    drawn = {}
    for index, slot in enumerate(rows):
        parent = entities[slot["entity"]].get("parentname")
        if slot["mesh"] and parent:
            drawn.setdefault(parent, index)
        if slot["mesh"] and slot["name"]:
            drawn.setdefault(slot["name"], index)
    stacks = {}
    for entity in entities:
        if entity["classname"] == "env_smokestack" and entity.get("parentname") in drawn:
            stacks[(entity.get("targetname", ""), tuple(round(v) for v in vector(entity, "origin")))] = \
                drawn[entity["parentname"]]
    out = []
    for index, emitter in enumerate(json.loads(path.read_text())["emitters"]):
        slot = stacks.get((emitter["name"], tuple(round(v) for v in emitter["origin"])))
        if slot is not None:
            out.append(dict(emitter=index, slot=slot, color=[round(v / 255, 3) for v in emitter["rendercolor"]],
                            alpha=round(emitter["renderamt"] / 255, 3), rate=emitter["rate"],
                            spread=emitter["base_spread"], start=emitter["start_size"], end=emitter["end_size"],
                            life=round(emitter["jet_length"] / max(emitter["speed"], 1), 2)))
            if rows[slot].get("sky"):
                out[-1].update(sky=True, fog=items["fog"])
                for key in ("spread", "start", "end"):
                    out[-1][key] *= items["scale"]
    return out


def export():
    if not (Path(os.environ["RB_HOST"]).expanduser() / ".ashen-l00-sandbox").is_file():
        raise SystemExit("RB_HOST nie wskazuje oznaczonej lokalnej kopii")
    mesh.b = model.b = map_file().read_bytes()
    mesh._pakcache = (None, {})
    entities = read_entities()
    slots = json.loads((PRIVATE / (TAG + "Entities/entities.json")).read_text())["slots"]
    # The entity manifest matches slots, also undrawn trains, by position.
    named = {}
    for index, slot in enumerate(slots):
        if slot["name"]:
            named.setdefault(slot["name"], index)
    rows = [row(e, named) for e in entities if e.get("classname") in KINDS and e.get("targetname")]
    OUT.mkdir(exist_ok=True)
    doc = dict(version=1, map=MAP, bursts=rows, trails=trails(entities, slots))
    (OUT / "bursts.json").write_text(json.dumps(doc, indent=1))
    kinds = {}
    for r in rows:
        kinds[r["kind"]] = kinds.get(r["kind"], 0) + 1
    print("%sBursts %s, z rodzicem=%d, smugi=%s" % (TAG, kinds, sum("parent" in r for r in rows), len(doc["trails"])))


if __name__ == "__main__":
    export()
