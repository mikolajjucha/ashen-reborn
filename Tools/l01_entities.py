"""Brush and prop entities of RB_MAP (L01_A by default): export, then
(inside the editor) UE import.

Outside UE (Tools/l01_entities.sh) writes Private/L01Entities/
{Entities.glb,entities.json} with the exporter of L00 (entities_export.py)
pointed at the L01_A BSP. Run by the editor, the same file imports that GLB
into /Game/L01Entities.

The static L01_A scene holds only world faces and static props (lump 35), so
these entities are otherwise missing from it.

Props that move by an MDL animation (RIGS, driven by PA01 of the bridge) also
get RIG1 files in Private/L01Entities/Rig; no UE import. Only those (and the
slots killed at the map start): l01_entities.py --rigs, next to an existing Entities.glb.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import sys

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT / "Tools"))
import entlump  # noqa: E402
from maps import MAP, NAME, TAG  # noqa: E402

OUT = PROJECT / f"Private/{TAG}Entities"
CHAPTER = PROJECT / "Private" / NAME
# The same list as propRecord() in Bridge/bridge.cpp. The statue and the whole
# ballista do not animate: PA01 only says when Source removes or hides them.
RIGS = [
    "models/props/furnitures/doors/door_tw01_anim.mdl",
    "models/props/archi/kr/kr_drawbridge/kr_drawbridge.mdl",
    "models/props/archi/kr/kr_doors/kr_door_baricade.mdl",
    "models/props/archi/l01/l01_brk_wall/l01_brk_wall.mdl",
    "models/props/archi/kr/l11_dragonstatue1.mdl",
    "models/props/tools/humans/balistanose.mdl",
    "models/props/tools/humans/balista.mdl",
    "models/props/archi/l01/l01_chimney_animated.mdl",
] if MAP == "l01_a" else []


def map_file():
    host = Path(os.environ["RB_HOST"]).expanduser().resolve()
    return host / "game" / json.loads((CHAPTER / "manifest.json").read_text())["source_bsp"]


def hide_killed(bsp):
    """Slots a logic_auto kills right after the map start. The player is too far
    away for the bridge to see that, so without this they stay drawn: the plain
    deck under the raised drawbridge."""
    import re
    import struct

    lump = entlump.text(bsp)
    killed = set()
    for block in re.findall(r"\{[^{}]*\}", lump.decode("latin-1")):
        if re.search(r'"classname"\s+"logic_auto"', block, re.I):
            killed |= {n.lower() for n in re.findall(r'"OnMapSpawn"\s+"([^",]+),Kill,', block, re.I)}
    path = OUT / "entities.json"
    doc = json.loads(path.read_text(encoding="utf-8"))
    rows = [row for row in doc["slots"] if row["name"].lower() in killed]
    if any(not row["hidden"] for row in rows):
        for row in rows:
            row["hidden"] = True
        part = OUT / "entities.json.part"
        part.write_text(json.dumps(doc, ensure_ascii=False, indent=1))
        os.replace(part, path)
    print("%sEntities usuwane_na_starcie=%s" % (TAG, sorted({row["name"] for row in rows})))


def export_rigs():
    """RIG1 files and a manifest naming the materials already in /Game/L01Entities."""
    import re
    import shutil
    import struct
    import rig_export as R

    with open(OUT / "Entities.glb", "rb") as f:
        head = f.read(20)
        glb = json.loads(f.read(struct.unpack_from("<I", head, 12)[0]))
    names = [m["name"] for m in glb["materials"]]
    used = {m["name"]: [names[p["material"]] for p in m["primitives"]] for m in glb["meshes"]}
    slots = json.loads((OUT / "entities.json").read_text(encoding="utf-8"))["slots"]
    mesh_of = {row["model"]: row["mesh"] for row in slots if row["mesh"]}

    def material(path, name):
        # Two models can share a texture name: first the prop's own static mesh.
        for group in (used.get(mesh_of.get(path), []), names):
            for label in group:
                if re.fullmatch("M_Entity_%s_[0-9]+" % re.escape(name), label):
                    return "/Game/{1}Entities/Entities/Materials/{0}.{0}".format(label, TAG)
        raise ValueError("%s: brak materiału %s" % (path, name))

    final, part = OUT / "Rig", OUT / "Rig.part"
    shutil.rmtree(part, ignore_errors=True)
    R.OUT = part
    R.L01_MODELS = RIGS  # material keys with the model name
    entries = {}
    for path in RIGS:
        done = R.export_model(path)
        plan = done["plan"]
        check = R.verify_model(path, done["file"])
        if check["errors"] or check["max_err"] > .01 or any(s["clip"] < 0 for s in plan["sequences"]):
            raise ValueError("%s: %s" % (path, check))
        entries[path] = dict(
            file=done["file"], bones=len(plan["bones"]), clips=len(plan["clips"]),
            poseParameters=plan["poseParameters"], sequences=plan["sequences"],
            bindPose=[[*map(float, b["pos"]), *map(float, b["quat"])] for b in plan["bones"]],
            assets={R.material_key(path, n): material(path, n) for n, _ in plan["obj"][3]})
        print("  rig %-24s kości=%d sekwencje=%s błąd=%.5f" % (
            done["file"], len(plan["bones"]), [s["label"] for s in plan["sequences"]], check["max_err"]))
    (part / "manifest.json").write_text(json.dumps(dict(models=entries), ensure_ascii=False, indent=1))
    shutil.rmtree(final, ignore_errors=True)
    os.replace(part, final)
    print("%sEntities rigi=%d" % (TAG, len(entries)))


def import_assets(u):
    base = OUT
    if Path(u.Paths.convert_relative_path_to_full(u.Paths.project_dir())).resolve() != PROJECT / "Unreal":
        raise RuntimeError("wrong project")
    ready = base / "ready.json"
    ready.unlink(missing_ok=True)
    doc = json.loads((base / "entities.json").read_text(encoding="utf-8"))
    # "models" also names those which come from the shared library: not in this GLB.
    data = (base / "Entities.glb").read_bytes()
    own = {n.get("name") for n in json.loads(data[20:20 + int.from_bytes(data[12:16], "little")])["nodes"]}
    expected = {"/Game/{1}Entities/Entities/StaticMeshes/{0}.{0}".format(name, TAG)
                for name in doc["models"] if name in own}
    task = u.AssetImportTask()
    task.filename = str(base / "Entities.glb")
    task.destination_path = "/Game/%sEntities" % TAG
    task.automated = True
    task.replace_existing = True
    task.save = True
    u.AssetToolsHelpers.get_asset_tools().import_asset_tasks([task])
    imported = {a.get_path_name() for a in task.get_objects() if isinstance(a, u.StaticMesh)}
    missing = sorted(expected - imported)
    # A GLB with a single mesh gets the file name, not the node name.
    if len(imported) == 1 and len(missing) == 1 and len(expected) == 1:
        old, new = next(iter(imported)).split(".")[0], missing[0].split(".")[0]
        if u.EditorAssetLibrary.rename_asset(old, new) and u.EditorAssetLibrary.save_asset(new):
            missing = []
    if missing:
        raise RuntimeError("Missing imported meshes: " + repr(missing[:5]))
    library = u.EditorAssetLibrary
    fixed = 0
    for path in library.list_assets("/Game/%sEntities" % TAG, recursive=True, include_folder=False):
        if "/Materials/" not in path:
            continue
        asset = library.load_asset(path)
        if isinstance(asset, (u.Material, u.MaterialInstanceConstant)):
            if not u.AshenMaterialLibrary.ensure_nanite_usage(asset):
                raise RuntimeError("Could not set Nanite usage: " + path)
            if not library.save_loaded_asset(asset, True):
                raise RuntimeError("Could not save material: " + path)
            fixed += 1
    if not fixed:
        raise RuntimeError("No materials imported")
    tmp = base / "ready.json.tmp"
    tmp.write_text(json.dumps(dict(meshes=len(expected), materials=fixed)))
    tmp.replace(ready)
    u.log("%sEntities imported meshes=%d materials=%d" % (TAG, len(expected), fixed))


def export():
    import entities_export as E
    import mesh
    import model

    bsp = map_file()
    # entities_export reads the map through mesh.b; static props through model.b.
    mesh.b = model.b = bsp.read_bytes()
    mesh._pakcache = (None, {})

    E.OUT = OUT
    E.ASSET = "/Game/" + TAG + "Entities/Entities/StaticMeshes/{0}.{0}"
    if MAP != "l01_a":
        E.BLACK_BRUSHES = set()  # a brush number of L00
        E.PROP_CLASSES = E.PROP_CLASSES + ("prop_lockpick",)
    E.BRUSH_CLASSES = E.BRUSH_CLASSES + ("func_illusionary", "func_tracktrain",
                                         "func_movelinear", "func_tank",
                                         "momentary_rot_button")
    E.PROP_CLASSES = E.PROP_CLASSES + ("prop_dynamic_ornament",)

    def owner_module(entity, path):
        # No other UE module draws L01_A entities. Cinematic far scenery stays
        # out: Source hides it at runtime and the bridge cannot see that.
        if "npc/billboards/" in path:
            return "nikt: płaska postać tła"
        if "skybox" in path or path.endswith("_sky.mdl") \
                or entity.get("targetname", "").lower().startswith("sky"):
            return "nikt: obiekt 3D-skyboxa"
        return None
    E.owner_module = owner_module

    def scene_rows():
        scene = json.loads((CHAPTER / "scene.json").read_text())
        return [("static", r[0].rsplit(".", 1)[-1], r[1:4]) for r in scene["rows"]]
    E.scene_rows = scene_rows

    E.export()

    # Objects Source starts disabled: hidden until an Enable/TurnOn input.
    entities = E.read_entities()
    path = OUT / "entities.json"
    doc = json.loads(path.read_text(encoding="utf-8"))
    doc["toggles"] = True
    off = 0
    for row in doc["slots"]:
        ent = entities[row["entity"]]
        if row["cls"] in ("func_brush", "prop_dynamic") and ent.get("StartDisabled") == "1":
            row["hidden"] = row["toggle"] = True
            off += bool(row["mesh"])
    part = OUT / "entities.json.part"
    part.write_text(json.dumps(doc, ensure_ascii=False, indent=1))
    os.replace(part, path)
    print("%sEntities sloty=%d rysowane=%d wyłączone_na_starcie=%d" %
          (TAG, len(doc["slots"]), sum(bool(r["mesh"]) for r in doc["slots"]), off))
    hide_killed(mesh.b)
    if RIGS:
        export_rigs()


if __name__ == "__main__":
    try:
        import unreal
    except ImportError:
        if "--rigs" in sys.argv:
            hide_killed(map_file().read_bytes())
            export_rigs()
        else:
            export()
    else:
        try:
            import_assets(unreal)
        except Exception:
            import traceback
            unreal.log_error(traceback.format_exc())
            raise
