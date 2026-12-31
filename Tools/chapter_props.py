"""Export static props from the same RB_HOST BSP as the chapter world."""
from collections import Counter
import hashlib
import json
import struct

import actors
import chapter
import mesh
import model
from maps import NAME, TAG


def read_props():
    if not (chapter.ROOT.parent / ".ashen-l00-sandbox").is_file():
        raise ValueError("Brak oznaczenia kopii RB_HOST")
    manifest = json.loads((chapter.OUT / "manifest.json").read_text())
    path = chapter.ROOT / manifest["source_bsp"]
    if path != chapter.SCENERY or path != chapter.select_maps(chapter.ROOT / "mm/gameinfo.txt")[0]:
        raise ValueError(f"Manifest nie odpowiada aktywnemu BSP {NAME}")
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != manifest["source_sha256"]:
        raise ValueError(f"BSP zmieniony od eksportu świata {NAME}")
    # model.props reads offsets through mesh.lump, but records through model.b.
    model.b = mesh.b = raw
    lump = mesh.lump(35)
    if lump[8:12] != b"prps" or struct.unpack_from("<H", lump, 14)[0] != 6:
        raise ValueError("Nieobsługiwany format static props")
    return list(model.props())


def main():
    source = read_props()
    scene = actors.init()
    scene.j["asset"]["generator"] = f"Ashen Reborn {NAME} static props"
    paths, materials, instances = {}, {}, []
    skipped = Counter()
    for name, position, angles in source:
        if name.startswith("models/fx/"):
            skipped[name] += 1
            continue
        if name not in paths:
            _, _, vertices, parts, _ = model.data(name)
            key = f"{TAG}Detail{len(paths):03d}"
            actors.new(scene, key)
            xyz = mesh.gl(vertices[:, 4:7], (0, 0, 0))
            for label, faces in parts:
                substrate = mesh.matkey(label + " " + name)
                if substrate not in materials:
                    materials[substrate] = mesh.bake(scene, f"{TAG}Prop{len(materials)}",
                                                     n=512, substrate=substrate)
                scene.part(xyz, vertices[:, 10:12], faces, materials[substrate])
            if not scene.j["meshes"][-1]["primitives"]:
                raise ValueError(f"Brak geometrii {name}")
            paths[name] = key
        instances.append([paths[name], position, angles])
    scene.save(chapter.OUT / f"assets/{TAG}Details.glb")
    props = dict(inst=instances, paths=paths, errors=[], skipped_fx=skipped, source_count=len(source))
    (chapter.OUT / "props.json").write_text(json.dumps(props) + "\n")
    print(f"{NAME} static props • {len(paths)} modeli • {len(instances)}/{len(source)} instancji "
          f"• {len(materials)} materiałów • pominięto {sum(skipped.values())} efektów")


if __name__ == "__main__":
    main()
