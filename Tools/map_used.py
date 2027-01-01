"""What a map uses: world materials and models -> Private/<MAP>/used.json.

Names only, nothing is converted. The list is what a shared library of models
and materials has to cover for this map.
"""
import collections
import json
import re

import chapter
import chapter_props
import mesh
import model
from maps import NAME


def main():
    chosen, _ = chapter.select_maps(chapter.ROOT / "mm/gameinfo.txt")
    statics = chapter_props.read_props()  # points mesh.b and model.b at this map
    strings = mesh.lump(43)
    names = [strings[i:].split(b"\0")[0].decode("latin1").lower() for i, in mesh.items(44, "i")]
    world = sorted({mesh.original_name(names[i]) for i, _, _ in mesh.items(2, "12xiii8x")})
    models = collections.defaultdict(lambda: dict(static=0, entity=0))
    items = collections.Counter()
    for name, _, _ in statics:
        models[name]["static"] += 1
    for entity in chapter.parse_entities(mesh.lump(0)):
        path = re.sub(r"^\./", "", entity.get("model", "").replace("\\", "/").lower())
        if path.endswith(".mdl"):
            models[path]["entity"] += 1
        cls = entity.get("classname", "")
        if cls.startswith("item_"):
            items[cls] += 1
        for n in range(5):
            if entity.get("ItemClass%d" % n):
                items[entity["ItemClass%d" % n]] += int(entity.get("ItemCount%d" % n, 1))
    materials, missing = {}, []
    for path in sorted(models):
        try:
            _, _, _, parts, dirs = model.data(path)
        except Exception as error:  # a model the reader cannot open is listed, not hidden
            missing.append([path, "%s: %s" % (type(error).__name__, error)])
            continue
        materials[path] = [dict(name=label, dirs=[d.replace("\\", "/").strip("/").lower() for d in dirs])
                           for label in sorted({label for label, _ in parts})]
    out = chapter.OUT / "used.json"
    out.write_text(json.dumps(dict(map=NAME, source_bsp=str(chosen.relative_to(chapter.ROOT)),
                                   world_materials=world, models=models, model_materials=materials,
                                   items=items, missing_models=missing), indent=1) + "\n")
    print("%s materiały świata=%d modele=%d przedmioty=%d nieczytelne=%d" %
          (NAME, len(world), len(models), len(items), len(missing)))


if __name__ == "__main__":
    main()
