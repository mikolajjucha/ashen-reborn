"""Own break parts of the breakable objects of a map after L00 (RB_MAP).

Export: Private/<Tag>Break/{Break.glb,break.json} from the marked RB_HOST
copy: the ``break{}`` section of every breakable model in entities.json that
L00Shards does not cover, plus the models thrown by env_shooter
(<Tag>Bursts). Run inside the editor the same file imports the meshes to
/Game/<Tag>Break. Tools/l01_shards.sh does both.
"""
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Tools"))
import maps  # noqa: E402

PRIVATE = ROOT / "Private"
OUT = PRIVATE / (maps.TAG + "Break")
HARD = ("rock", "stone", "concrete", "pottery", "glass", "brick", "tile", "ceramic", "metal")


def export():
    import actors
    import l00_shards as shards
    import mesh
    import model

    if not (Path(os.environ["RB_HOST"]).expanduser() / ".ashen-l00-sandbox").is_file():
        raise SystemExit("RB_HOST nie wskazuje oznaczonej lokalnej kopii")
    slots = json.loads((PRIVATE / (maps.TAG + "Entities") / "entities.json").read_text())["slots"]
    wanted = {}
    for slot in slots:
        if slot["splinter"] and slot["model"].endswith(".mdl"):
            wanted[slot["model"]] = wanted.get(slot["model"], 0) + 1
    covered = set(shards.FAMILIES.values())
    bursts = PRIVATE / (maps.TAG + "Bursts") / "bursts.json"
    thrown = {}
    if bursts.is_file():
        for row in json.loads(bursts.read_text())["bursts"]:
            if row["kind"] == "shoot":
                thrown[row["model"]] = thrown.get(row["model"], 0) + 1
    table, f, cache = shards.surfaces(), actors.init(), {}
    names, families, shared = {}, {}, {}
    f.keep_names = True
    library = None
    if os.environ.get("RB_SHARED"):
        import shared_skip as library

    def part(path, fade=0., debris=False, centre=True):
        _, _, vertices, meshes, dirs = model.data(path)
        xyz = vertices[:, 4:7]
        middle = (xyz.min(0) + xyz.max(0)) * .5
        if path not in names and library and library.model(path):
            names[path] = "B%03d" % len(names)
            shared[names[path]] = library.model(path)
        if path not in names:
            names[path] = "B%03d" % len(names)
            actors.new(f, names[path])
            for label, faces in meshes:
                material, why = actors.dress(f, label, dirs, path, cache, "Break_")
                if why:
                    print("fallback", path, label, why)
                f.part(mesh.gl(xyz, middle), vertices[:, 10:12], faces, material)
        body = shards.solid(path)
        surface = table.get(body.get("surfaceprop", "default").lower(), table["default"])
        x, y, z = middle if centre else (0., 0., 0.)
        return dict(mesh=names[path], model=path, fade=fade, debris=debris,
                    mass=float(body.get("mass", 0)), friction=float(surface.get("friction", .8)),
                    bounce=float(surface.get("elasticity", .25)), surface=body.get("surfaceprop", ""),
                    at=[round(float(x) * 2.54, 2), round(float(-y) * 2.54, 2), round(float(z) * 2.54, 2)])

    for path, count in sorted(wanted.items()):
        rows = [row for row in shards.breaks(path) if "mm/" + row[0] in mesh.files]
        if path in covered or not rows:
            continue
        parts = [part(piece, fade, debris) for piece, fade, debris, _ in rows]
        surface = (shards.solid(path).get("surfaceprop") or parts[0]["surface"]).lower()
        families[path] = dict(copies=min(count, 2), hard=any(k in surface for k in HARD), parts=parts)
        print(path, count, surface, [(p["fade"], p["mass"]) for p in parts])
    for path, count in sorted(thrown.items()):
        families.setdefault(path, dict(copies=min(count, 4), hard=True, parts=[part(path, centre=False)]))
    OUT.mkdir(exist_ok=True)
    (OUT / "ready.json").unlink(missing_ok=True)
    if f.j["meshes"]:
        f.save(str(OUT / "Break.glb"))
    else:
        (OUT / "Break.glb").unlink(missing_ok=True)
    (OUT / "break.json").write_text(json.dumps(dict(version=1, meshes=sorted(set(names.values()) - set(shared)), families=families,
                                                   **(dict(shared=shared) if shared else {})), indent=1))
    print(maps.TAG, "rodziny", len(families), "siatki", len(names),
          "aktorzy", sum(len(x["parts"]) * x["copies"] for x in families.values()))


def import_assets(u):
    lib = u.EditorAssetLibrary
    folder = "/Game/%sBreak" % maps.TAG
    doc = json.loads((OUT / "break.json").read_text(encoding="utf-8"))
    task = u.AssetImportTask()
    task.filename = str(OUT / "Break.glb")
    task.destination_path = folder
    task.automated = task.replace_existing = task.save = True
    u.AssetToolsHelpers.get_asset_tools().import_asset_tasks([task])
    found = {a.get_name() for a in task.get_objects() if isinstance(a, u.StaticMesh)}
    missing = sorted(set(doc["meshes"]) - found)
    if missing:
        raise RuntimeError("Missing imported meshes: " + repr(missing[:5]))
    fixed = 0
    for path in lib.list_assets(folder, recursive=True, include_folder=False):
        asset = lib.load_asset(path) if "/Materials/" in path else None
        if isinstance(asset, (u.Material, u.MaterialInstanceConstant)):
            if not u.AshenMaterialLibrary.ensure_nanite_usage(asset) or not lib.save_loaded_asset(asset, False):
                raise RuntimeError("material " + path)
            fixed += 1
    tmp = OUT / "ready.json.tmp"
    tmp.write_text(json.dumps(dict(meshes=len(found), materials=fixed)))
    tmp.replace(OUT / "ready.json")


if __name__ == "__main__":
    try:
        import unreal
    except ImportError:
        export()
    else:
        try:
            import_assets(unreal)
        except Exception:
            import traceback
            unreal.log_error(traceback.format_exc())
            raise
