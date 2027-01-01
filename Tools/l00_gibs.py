"""Private L00 break models, grouped by the parent PHY break records."""
import json
import os
import re
from pathlib import Path

import actors
import mesh
import model

OUT = Path(__file__).resolve().parents[1] / "Private/L00Gibs"
PARENTS = {"barrel01": "Barrel", "crated_new": "CrateD",
           "cratea_small3": "CrateA", "plank01": "Plank"}


def prop_info(path):
    base = "mm/" + path[:-4]
    data = mesh.get(base + ".mdl").split(b"mdlkeyvalue", 1)[-1].split(b"\0", 1)[0]
    prop = re.search(rb'prop_data\s*\{([^}]*)', data, re.I)
    values = dict(re.findall(rb'"([^"]+)"\s*"([^"]*)"', prop[1])) if prop else {}
    phy = mesh.get(base + ".phy") if base + ".phy" in mesh.files else b""
    pieces = ["models/" + p.decode().lower().replace("\\", "/").strip("/") + ".mdl"
              for p in re.findall(rb'break\s*\{[^}]*?"model"\s*"([^"]+)"', phy, re.I)]
    return int(float(values.get(b"health", 0))), pieces  # l07 has health "0.8"


def export():
    if not (Path(os.environ["RB_HOST"]) / ".ashen-l00-sandbox").is_file():
        raise ValueError("Brak oznaczenia RB_HOST")
    slots = json.loads((OUT.parent / "L00Entities/entities.json").read_text())["slots"]
    groups = {}
    for row in slots:
        name = PARENTS.get(Path(row["model"]).stem)
        if name and name not in groups:
            groups[name] = prop_info(row["model"])[1]
    groups["Stave"] = [f"models/props/furnitures/humans/barrel01_douellegib0{i}.mdl" for i in (1, 2)]
    script = mesh.get("mm/scripts/propdata.txt").decode("latin1").lower().replace("\\", "/")
    for group in ("Wood", "Metal"):
        groups[group] = sorted(set(re.findall(r'models/gibs/' + group.lower() + r'_gib\w+\.mdl', script)))
    groups["Stone"] = [f"models/props/stones/rock_small0{i}.mdl" for i in range(1, 5)]
    f, cache, models = actors.init(), {}, {}
    for group, paths in groups.items():
        if not paths:
            raise ValueError(group)
        for i, path in enumerate(paths):
            name = group + str(i)
            _, _, vertices, parts, dirs = model.data(path)
            actors.new(f, name)
            xyz = vertices[:, 4:7]
            # Rotate around each fragment's own centre, including offset MDL pivots.
            origin = (xyz.min(0) + xyz.max(0)) * .5
            for label, faces in parts:
                material, why = actors.dress(f, label, dirs, path, cache, "Gib_")
                if why:
                    print("fallback", path, label, why)
                f.part(mesh.gl(xyz, origin), vertices[:, 10:12], faces, material)
            models[name] = path
            print(name, path)
    OUT.mkdir(exist_ok=True)
    f.save(str(OUT / "Gibs.glb"))
    (OUT / "gibs.json").write_text(json.dumps(dict(models=models), indent=2))


if __name__ == "__main__":
    export()
