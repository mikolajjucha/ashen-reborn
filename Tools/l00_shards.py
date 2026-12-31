"""Break parts of L00 as the game data describes them, and their physics.

Writes Private/L00Shards/{Shards.glb,shards.json} from the marked RB_HOST
copy. For every family of FEntities (AshenEntities.h) with a ``break{}``
section: where each part sits inside its parent, ``fadetime``, ``debris``,
mass and the friction/bounce of its surface. Meshes are exported only for
the parts no other module imports (plank12, the skeleton bones).

  RB_HOST=<marked copy> RB_PBR=<dir> python3 Tools/l00_shards.py
"""
import json
import os
import re
from pathlib import Path

import actors
import l00_gibs
import mesh
import model

PRIVATE = Path(__file__).resolve().parents[1] / "Private"
OUT = PRIVATE / "L00Shards"
# family of FEntities::Names -> parent model (the .phy that holds break{})
FAMILIES = {
    "Barrel": "models/props/furnitures/humans/barrel01.mdl",
    "CrateD": "models/props/tools/humans/crates/crated_new.mdl",
    "CrateA": "models/props/tools/humans/crates/cratea_small3.mdl",
    "CrateM": "models/props/tools/humans/crates/cratea_medium3.mdl",
    "Plank": "models/props/debris/planks/plank01.mdl",
    "Long": "models/props/debris/planks/plank12.mdl",
    "Skel": "models/props/debris/skeleton/cr_skel_crane.mdl",
}
NEW = ("Long", "Skel")  # meshes this script exports


def pairs(block):
    return {k.lower(): v for k, v in re.findall(r'"([^"]+)"\s*"([^"]*)"', block)}


def phy(path):
    name = "mm/" + path[:-4] + ".phy"
    return mesh.get(name).decode("latin1") if name in mesh.files else ""


def solid(path):
    found = re.search(r"solid\s*\{([^}]*)\}", phy(path), re.I)
    return pairs(found[1]) if found else {}


def breaks(path):
    out = []
    for block in re.findall(r"break\s*\{([^}]*)\}", phy(path), re.I):
        row = pairs(block)
        piece = "models/" + row["model"].lower().replace("\\", "/").strip("/")
        piece = piece.replace("models/models/", "models/") + ".mdl"
        out.append((piece, float(row.get("fadetime", 0)), row.get("debris") == "1",
                    float(row.get("burst", 0))))
    return out


def surfaces():
    """{surface name: keys with the base chain applied}."""
    table = {}
    for script in ("surfaceproperties", "surfaceproperties_arkane"):
        text = mesh.get("mm/scripts/%s.txt" % script).decode("latin1")
        text = re.sub(r"//[^\n]*", "", text)
        for name, body in re.findall(r'"?([A-Za-z_0-9]+)"?\s*\{([^{}]*)\}', text):
            table[name.lower()] = pairs(body)

    def resolve(name, depth=0):
        row = table.get(name, {})
        base = row.get("base", "").lower()
        out = resolve(base, depth + 1) if base and base != name and depth < 8 else dict(table.get("default", {}))
        out.update(row)
        return out

    return {name: resolve(name) for name in table}


def bounds(path):
    xyz = model.data(path)[2][:, 4:7]
    return xyz.min(0), xyz.max(0)


def export():
    if not (Path(os.environ["RB_HOST"]).expanduser() / ".ashen-l00-sandbox").is_file():
        raise SystemExit("RB_HOST nie wskazuje oznaczonej lokalnej kopii")
    table = surfaces()
    f, cache, families, models = actors.init(), {}, {}, {}
    for family, parent in FAMILIES.items():
        low, high = bounds(parent)
        long_axis = int((high - low)[1] > (high - low)[0])
        parts = []
        for index, (path, fade, debris, burst) in enumerate(breaks(parent)):
            name = family + str(index)
            _, _, vertices, meshes, dirs = model.data(path)
            xyz = vertices[:, 4:7]
            a, b = xyz.min(0), xyz.max(0)
            x, y, z = (a + b) * .5
            yaw = 0
            size = b - a
            # Plank chunks are authored a quarter turn away from their parent.
            if family in ("Plank", "Long") and int(size[1] > size[0]) != long_axis:
                x, y, yaw = -y, x, 90
            if family in NEW:
                actors.new(f, name)
                for label, faces in meshes:
                    material, why = actors.dress(f, label, dirs, path, cache, "Shard_")
                    if why:
                        print("fallback", path, label, why)
                    f.part(mesh.gl(xyz, (a + b) * .5), vertices[:, 10:12], faces, material)
                models[name] = path
            body = solid(path)
            surface = table.get(body.get("surfaceprop", "default").lower(), table["default"])
            row = dict(model=path, fade=fade, debris=debris, burst=burst,
                       mass=float(body.get("mass", 0)),
                       friction=float(surface.get("friction", .8)),
                       bounce=float(surface.get("elasticity", .25)),
                       surface=body.get("surfaceprop", ""))
            # Bone chips are shared by six bones: they start inside the bone.
            if family != "Skel":
                row["at"] = [round(float(x) * 2.54, 2), round(float(-y) * 2.54, 2),
                             round(float(z) * 2.54, 2), -yaw]
            parts.append(row)
        if not parts:
            raise SystemExit("brak break{} w " + parent)
        families[family] = parts
    # Stave and generic gibs: physics only.
    generic = {"Stave": "models/props/furnitures/humans/barrel01_douellegib01.mdl",
               "Wood": "models/gibs/wood_gib01a.mdl", "Metal": "models/gibs/metal_gib1.mdl",
               "Stone": "models/props/stones/rock_small01.mdl"}
    loose = {}
    for family, path in generic.items():
        body = solid(path)
        surface = table.get(body.get("surfaceprop", "default").lower(), table["default"])
        loose[family] = dict(friction=float(surface.get("friction", .8)),
                             bounce=float(surface.get("elasticity", .25)))
    OUT.mkdir(exist_ok=True)
    f.save(str(OUT / "Shards.glb"))
    (OUT / "shards.json").write_text(json.dumps(
        dict(version=1, models=models, families=families, loose=loose), indent=1))
    for family, parts in families.items():
        print(family, len(parts), [(p["fade"], int(p["debris"]), p["mass"], p["friction"], p["bounce"]) for p in parts])


if __name__ == "__main__":
    export()
