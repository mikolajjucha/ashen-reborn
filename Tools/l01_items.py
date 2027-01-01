"""Items lying on a map after L00 and the far figures of L01_A (RB_MAP).

Export: Private/<Tag>Items/{Items.glb,items.json} from the marked RB_HOST
copy. ``slots`` follow those of <Tag>Entities/entities.json, in Bridge/
entities.py and in AshenEntities.h: every item_crate, what falls out of it and
the item_* lying loose. The crate and its parts come from L00Extras/L00Items.
``fill`` gives a mesh to slots which entities.json only matches: the flat
soldiers of the battle and the shots in the 3D skybox. Run inside the editor
the same file imports the meshes to /Game/<Tag>Items. Tools/l01_items.sh does
both. RB_ITEMS=0 switches all of it off.
"""
import json
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Tools"))
import maps  # noqa: E402

PRIVATE = ROOT / "Private"
FOLDER = maps.TAG + "Items"
OUT = PRIVATE / FOLDER
# What the item classes of server.dll return as their model; the model key of
# the map does not matter (a scroll of freezing is listed as scroll_rolled).
ITEMS = {
    "item_potion_life": "models/items/provisions/potions/life_potion.mdl",
    "item_potion_full_life": "models/items/provisions/potions/full_life_potion.mdl",
    "item_potion_mana": "models/items/provisions/potions/mana_potion.mdl",
    "item_food_ham": "models/items/provisions/ham_dry/ham_dry.mdl",
    "item_food_pie": "models/items/provisions/pie/pie.mdl",
    "item_food_food_ratio02": "models/items/provisions/food_ratio/food_ratio02.mdl",
    "item_loot_scroll_freeze": "models/items/magic/scroll_water_3/scroll_water_3.mdl",
    "item_bottle_wine03": "models/props/furnitures/humans/bottel/bottel_03.mdl",
    "item_food_banana02": "models/items/provisions/bananas/banana02.mdl",
    "item_food_banana04": "models/items/provisions/bananas/banana04.mdl",
    "item_food_banana_regime": "models/items/provisions/bananas/banana_regime.mdl",
    "item_food_bread01_cooked": "models/items/provisions/bread01/bread01_cooked.mdl",
    "item_food_chicken_roasted": "models/items/provisions/chicken/roasted_chicken.mdl",
    "item_food_fibs_cooked": "models/items/provisions/ribs/ribs_cooked.mdl",
    "item_food_fish01": "models/items/provisions/fish/fish01.mdl",
    "item_food_fish03": "models/items/provisions/fish/fish03.mdl",
    "item_food_fish_hanged": "models/items/provisions/fish/hanged_fishes.mdl",
    "item_food_garlic": "models/items/provisions/garlic/garlic.mdl",
    "item_food_leek01": "models/items/provisions/leeks/leek01.mdl",
    "item_food_magic_toad": "models/items/provisions/magic_toad/magic_toad.mdl",
    "item_food_mushroom": "models/items/provisions/mushroom/mushroom.mdl",
    "item_food_mushroom_verymedium": "models/items/provisions/mushroom/mushroom_verymedium.mdl",
    "item_loot_scroll_charm": "models/items/magic/scroll_water_4/scroll_water_4.mdl",
    "item_loot_scroll_cure": "models/items/magic/scroll_air_2/scroll_air_2.mdl",
    "item_loot_scroll_fire_trap": "models/items/magic/scroll_fire_2/scroll_fire_2.mdl",
    "item_loot_scroll_fireball": "models/items/magic/scroll_fire_3/scroll_fire_3.mdl",
    "item_loot_scroll_lightning": "models/items/magic/scroll_air_3/scroll_air_3.mdl",
    "item_loot_scroll_magic_reflection": "models/items/magic/scroll_earth_2/scroll_earth_2.mdl",
    "item_loot_scroll_shrink": "models/items/magic/scroll_air_4/scroll_air_4.mdl",
    "item_loot_scroll_telekynesis": "models/items/magic/scroll_air_1/scroll_air_1.mdl",
    "item_potion_cure_poison": "models/items/provisions/potions/cure_poison_potion.mdl",
    "item_potion_stone": "models/items/provisions/potions/stone_potion.mdl",
    "weapon_mm_shield_lava": "models/items/armors/shield_lava/shield_lava.mdl",  # not in that member; named after the class
}
CRATE = "models/props/tools/humans/crates/cratea_medium3.mdl"  # the one L00Items has parts for
CRATE_ASSET = "/Game/L00Extras/Extras/StaticMeshes/Crate_00.Crate_00"
SPARE = 4  # the player can also drop what he carries
SKY_SPEED = 800.0  # SetSpeedReal of skybox_boulettraj_1_N, units of the sky room


def asset(name):
    return "/Game/{1}/Items/StaticMeshes/{0}.{0}".format(name, FOLDER)


def export():
    import actors
    import mesh
    import model
    from entities_export import hull, read_entities, vector
    from l01_entities import map_file

    if not (Path(os.environ["RB_HOST"]).expanduser() / ".ashen-l00-sandbox").is_file():
        raise SystemExit("RB_HOST nie wskazuje oznaczonej lokalnej kopii")
    mesh.b = model.b = map_file().read_bytes()
    mesh._pakcache = (None, {})
    f, cache = actors.init(), {}
    f.j["asset"]["generator"] = "Ashen Reborn %s items (local RB_HOST)" % maps.TAG
    slots, fill, models, wanted = [], [], {}, {}
    entities = read_entities()

    library, shared = None, {}
    if os.environ.get("RB_SHARED"):
        import shared_skip as library

    def place(name):
        return library.asset(shared[name]) if name in shared else asset(name)

    def add(name, path):
        if name in models:
            return
        if library and library.model(path):
            models[name], shared[name] = path, library.model(path)
            return
        _, _, vertices, parts, dirs = model.data(path)
        actors.new(f, name)
        for label, faces in parts:
            material, why = actors.dress(f, label, dirs, path, cache, "Item_")
            if why:
                print("zamiennik", path, label, why)
            f.part(mesh.gl(vertices[:, 4:7], (0, 0, 0)), vertices[:, 10:12], faces, material)
        models[name] = path

    def slot(entity, cls, path, pos, angles, hidden, name, where, crate=False):
        low, high = hull(model.data(path)[0])
        slots.append(dict(entity=entity, cls=cls, name=name, model=path, pos=pos, angles=angles,
                          hidden=hidden, mesh=where.rsplit(".", 1)[-1], splinter=crate,
                          debris="CrateM" if crate else "", mins=low, maxs=high, replaces=[], asset=where))

    def item(cls):
        name = "Item_" + cls.removeprefix("item_")
        add(name, ITEMS[cls])
        return place(name)

    def unknown(kind, what, reason):
        print("brak-poz %s %s %s" % (kind, what, reason))  # listed by map_all.py

    for index, entity in enumerate(entities):
        cls = entity.get("classname", "")
        if cls == "prop_ammo_arrow" and maps.MAP in maps.OTHERS:  # quivers lying about
            path = entity.get("model", "").replace("\\", "/").lower()
            name = "Quiver_" + Path(path).stem
            add(name, path)
            slot(index, cls, path, vector(entity, "origin"), vector(entity, "angles"), False,
                 entity.get("targetname", ""), place(name))
            continue
        if not cls.startswith("item_"):
            continue
        if cls != "item_crate" and cls not in ITEMS:
            unknown("przedmiot", cls, "klasa bez modelu w Tools/l01_items.py")
            continue
        pos, angles = vector(entity, "origin"), vector(entity, "angles")
        if cls != "item_crate":
            slot(index, cls, ITEMS[cls], pos, angles, False, entity.get("targetname", ""), item(cls))
            wanted.setdefault(cls, [pos, 0])
            continue
        path = entity["model"].replace("\\", "/").lower()
        if path == CRATE:
            slot(index, cls, path, pos, angles, False, entity.get("targetname", ""), CRATE_ASSET, True)
        else:  # drawn whole; L00Items has break parts for one crate only
            name = "Crate_" + Path(path).stem
            add(name, path)
            slot(index, cls, path, pos, angles, False, entity.get("targetname", ""), place(name))
            unknown("model", path, "skrzynia stoi, ale bez części do rozbicia")
        for n in range(5):
            inside = entity.get("ItemClass%d" % n)
            if inside:
                wanted.setdefault(inside, [pos, 0])[1] += int(entity.get("ItemCount%d" % n, 1))
    for cls, (pos, count) in sorted(wanted.items()):
        if cls not in ITEMS:
            unknown("przedmiot", cls, "zawartość skrzyni bez modelu w Tools/l01_items.py")
            continue
        for _ in range(count + SPARE):
            slot(None, cls, ITEMS[cls], pos, [0, 0, 0], True, "", item(cls))

    named = {e["targetname"]: e for e in entities if e.get("targetname")}
    camera = next((e for e in entities if e.get("classname") == "sky_camera"), None)
    for index, entity in enumerate(entities):
        path = entity.get("model", "").replace("\\", "/").lower()
        if entity.get("classname") != "prop_dynamic":
            continue
        if "npc/billboards/" in path:
            name = "Far_" + Path(path).stem
            add(name, path)
            fill.append(dict(entity=index, mesh=name, asset=place(name), far=True,
                             fade=float(entity.get("fademaxdist", 0))))
        elif path.endswith("l01_ball_sky.mdl"):
            train = entity["parentname"]
            start = next(e for e in entities if e.get("targetname") == named[train]["target"]) \
                if train in named else None
            if not start or not camera:
                unknown("encja", entity["targetname"], "kula bez toru")
                continue
            scale, eye = float(camera["scale"]), vector(camera, "origin")
            ends = [[round(scale * (p - c), 2) for p, c in zip(vector(e, "origin"), eye)]
                    for e in (start, named[start["target"]])]
            add("Sky_ball", path)
            # Positions as the player sees them: scale * (point - sky_camera).
            fill.append(dict(entity=index, mesh="Sky_ball", asset=place("Sky_ball"), far=True, sky=True,
                             train=train, path=ends, speed=SKY_SPEED * scale))
    OUT.mkdir(exist_ok=True)
    (OUT / "ready.json").unlink(missing_ok=True)
    f.keep_names = True
    if f.j["meshes"]:
        f.save(str(OUT / "Items.glb"))
    else:
        (OUT / "Items.glb").unlink(missing_ok=True)
    fog = {}
    if any(row.get("sky") for row in fill):
        rows = json.loads((PRIVATE / "Sky/sky.json").read_text())["maps"]
        own = rows[1]["sky_fog"] if maps.MAP == "l01_a" else {}
        if own.get("enabled"):
            fog = dict(color=[round((c / 255) ** 2.2, 4) for c in own["color"]], start=own["start"], end=own["end"])
    (OUT / "items.json").write_text(json.dumps(dict(version=1, map=maps.MAP, models=models, fog=fog,
                                                    scale=float(camera["scale"]) if camera else 1,
                                                    slots=slots, fill=fill, **(dict(shared=shared) if shared else {})), indent=1))
    print("%s siatki=%d sloty=%d (skrzynie %d, luźne %d, zapas %d) tło=%d" % (
        FOLDER, len(models), len(slots), sum(s["cls"] == "item_crate" for s in slots),
        sum(s["cls"] != "item_crate" and not s["hidden"] for s in slots), sum(s["hidden"] for s in slots), len(fill)))


def sky_material(u, texture, fog):
    """Unlit, with the fog of the sky room (M_SkyRoom of sky_import.py)."""
    lib, edit = u.EditorAssetLibrary, u.MaterialEditingLibrary
    m = u.AssetToolsHelpers.get_asset_tools().create_asset(
        "M_SkyBall", "/Game/" + FOLDER, u.Material, u.MaterialFactoryNew())
    m.set_editor_property("shading_model", u.MaterialShadingModel.MSM_UNLIT)

    def node(name, **props):
        e = edit.create_material_expression(m, getattr(u, "MaterialExpression" + name), -600, 0)
        for k, v in props.items():
            e.set_editor_property(k, v)
        return e

    color, start, end = fog.get("color", [0, 0, 0]), fog.get("start", 0), fog.get("end", 1e9)
    code = node("Custom", output_type=u.CustomMaterialOutputType.CMOT_FLOAT3, code=(
        "float f=saturate((length(World-Eye)/(50.*2.54)-%f)/%f);\n"
        "return lerp(Tex*.8,float3(%f,%f,%f),f);" % (start, max(end - start, 1), *color)))
    pins = []
    for name in ("Tex", "World", "Eye"):
        pin = u.CustomInput()
        pin.set_editor_property("input_name", name)
        pins.append(pin)
    code.set_editor_property("inputs", pins)
    for name, source, out in (("Tex", node("TextureSample", texture=texture), "RGB"),
                              ("World", node("WorldPosition"), ""), ("Eye", node("CameraPositionWS"), "")):
        if not edit.connect_material_expressions(source, out, code, name):
            raise RuntimeError("wire " + name)
    if not edit.connect_material_property(code, "", u.MaterialProperty.MP_EMISSIVE_COLOR):
        raise RuntimeError("wire emissive")
    if not lib.save_loaded_asset(m, False):
        raise RuntimeError("M_SkyBall")
    return m


def import_assets(u):
    lib, folder = u.EditorAssetLibrary, "/Game/" + FOLDER
    if Path(u.Paths.convert_relative_path_to_full(u.Paths.project_dir())).resolve() != ROOT / "Unreal":
        raise RuntimeError("wrong project")
    doc = json.loads((OUT / "items.json").read_text(encoding="utf-8"))
    task = u.AssetImportTask()
    task.filename = str(OUT / "Items.glb")
    task.destination_path = folder
    task.automated = task.replace_existing = task.save = True
    u.AssetToolsHelpers.get_asset_tools().import_asset_tasks([task])
    found = {a.get_name(): a for a in task.get_objects() if isinstance(a, u.StaticMesh)}
    # "models" also names those which come from the shared library: not in this GLB.
    data = (OUT / "Items.glb").read_bytes()
    own = {n.get("name") for n in json.loads(data[20:20 + int.from_bytes(data[12:16], "little")])["nodes"]}
    # A GLB with a single mesh gets the file name, not the node name.
    wanted = set(doc["models"]) & own
    if len(found) == 1 and len(wanted) == 1 and set(found) != wanted:
        mesh, name = next(iter(found.values())), next(iter(wanted))
        old = mesh.get_path_name().rsplit(".", 1)[0]
        new = old.rsplit("/", 1)[0] + "/" + name
        if not lib.rename_asset(old, new) or not lib.save_asset(new):
            raise RuntimeError("Cannot rename " + old)
        found = {name: lib.load_asset(new)}
    missing = sorted((set(doc["models"]) & own) - set(found))
    if missing:
        raise RuntimeError("Missing imported meshes: " + repr(missing[:5]))
    fixed = 0
    for path in lib.list_assets(folder, recursive=True, include_folder=False):
        a = lib.load_asset(path) if "/Materials/" in path else None
        if isinstance(a, (u.Material, u.MaterialInstanceConstant)):
            if not u.AshenMaterialLibrary.ensure_nanite_usage(a) or not lib.save_loaded_asset(a, False):
                raise RuntimeError("material " + path)
            fixed += 1
    # Flat cards and the ball: no Nanite, they are a handful of triangles.
    for name, item in found.items():
        if not name.startswith(("Far_", "Sky_")):
            continue
        nanite = item.get_editor_property("nanite_settings")
        nanite.enabled = False
        item.set_editor_property("nanite_settings", nanite)
        if name == "Sky_ball":
            label = str(item.static_materials[0].material_interface.get_name())
            stem = re.sub("^M_", "", label)
            picture = [p for p in lib.list_assets(folder + "/Items/Textures", recursive=True, include_folder=False)
                       if stem in p and p.endswith("_D")]
            if not picture:
                raise RuntimeError("brak tekstury kuli " + label)
            item.set_material(0, sky_material(u, lib.load_asset(picture[0]), doc["fog"]))
        if not lib.save_loaded_asset(item, False):
            raise RuntimeError("mesh " + name)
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
