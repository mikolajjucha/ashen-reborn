"""Export the breakable item_crate of L00 and what falls out of it.

Writes Private/L00Items/{Items.glb,items.json} from the marked RB_HOST copy:
the original break pieces of each item_crate model, the models of the items
the crates spawn, and extra EN01 slots. The slots follow those of
L00Entities/entities.json, in the plugin's bridge (Bridge/entities.py) and in
UE (AshenEntities.h). The whole crate keeps the mesh of L00Extras.

  RB_HOST=<marked copy> RB_PBR=<dir> python3 Tools/l00_items.py
"""
import json
import os
from pathlib import Path

import actors
import l00_gibs
import mesh
import model
from entities_export import game, hull, read_entities, vector

PRIVATE = Path(__file__).resolve().parents[1] / "Private"
OUT = PRIVATE / "L00Items"
ASSET = "/Game/L00Items/Items/StaticMeshes/{0}.{0}"
# Set by the game's code, not by any data file (server.dll strings).
ITEMS = {"item_potion_life": "models/items/provisions/potions/life_potion.mdl"}
GROUP = {"cratea_medium3": "CrateM"}  # FEntities::Names
# More than the crate holds: the player can also drop what he carries.
SPARE = 4


def export():
    if not (Path(os.environ["RB_HOST"]).expanduser() / ".ashen-l00-sandbox").is_file():
        raise SystemExit("RB_HOST nie wskazuje oznaczonej lokalnej kopii")
    whole = {tuple(round(v, 1) for v in r["pos"]): r["mesh"] for r in
             json.loads((PRIVATE / "L00Extras/extras.json").read_text())["instances"]}
    f, cache = actors.init(), {}
    slots, models, pieces, wanted = [], {}, {}, {}

    def add(name, path, centred):
        _, _, vertices, parts, dirs = model.data(path)
        xyz = vertices[:, 4:7]
        origin = (xyz.min(0) + xyz.max(0)) * .5 if centred else (0, 0, 0)
        actors.new(f, name)
        for label, faces in parts:
            material, why = actors.dress(f, label, dirs, path, cache, "Item_")
            if why:
                print("fallback", path, label, why)
            f.part(mesh.gl(xyz, origin), vertices[:, 10:12], faces, material)
        models[name] = path
        return origin

    for index, entity in enumerate(read_entities()):
        if entity.get("classname") != "item_crate":
            continue
        path = entity["model"].replace("\\", "/").lower()
        group = GROUP[Path(path).stem]
        pos = vector(entity, "origin")
        here = [round(v, 1) for v in game(pos)]
        low, high = hull(model.data(path)[0])
        copy = whole[tuple(here)]
        slots.append(dict(entity=index, cls="item_crate", name=entity.get("targetname", ""), model=path,
                          pos=pos, angles=vector(entity, "angles"), hidden=False, mesh=copy, splinter=True,
                          debris=group, mins=low, maxs=high, replaces=[[copy, list(game(pos))]],
                          asset="/Game/L00Extras/Extras/StaticMeshes/{0}.{0}".format(copy)))
        if group + "0" not in pieces:
            for i, piece in enumerate(l00_gibs.prop_info(path)[1]):
                x, y, z = add(group + str(i), piece, True)
                pieces[group + str(i)] = [round(float(x) * 2.54, 2), round(float(-y) * 2.54, 2),
                                          round(float(z) * 2.54, 2), 0]
        for n in range(5):
            item = entity.get("ItemClass%d" % n)
            if item:
                wanted.setdefault(item, [pos, 0])[1] += int(entity.get("ItemCount%d" % n, 1))
    for item, (pos, count) in wanted.items():
        path = ITEMS[item]
        name = "Item_" + item[5:]
        add(name, path, False)
        low, high = hull(model.data(path)[0])
        for _ in range(count + SPARE):
            slots.append(dict(entity=None, cls=item, name="", model=path, pos=pos, angles=[0, 0, 0],
                              hidden=True, mesh=name, splinter=False, debris="", mins=low, maxs=high,
                              replaces=[], asset=ASSET.format(name)))
    OUT.mkdir(exist_ok=True)
    f.save(str(OUT / "Items.glb"))
    (OUT / "items.json").write_text(json.dumps(dict(version=1, models=models, pieces=pieces, slots=slots), indent=1))
    print("L00Items models=%d slots=%d" % (len(models), len(slots)), pieces)


if __name__ == "__main__":
    export()
