"""One private break catalog for the campaign. Preparing selected maps is incremental.

  bash Tools/campaign_gibs.sh --maps L00 L02_B1 L02_B2
  bash Tools/campaign_gibs.sh --audit             # read-only model coverage
  bash Tools/campaign_gibs.sh --maps all           # prepare every campaign map

The catalog keys breakable slots by the entity number from entities.json and
items.json. Separate Source paths remain separate even when SharedProps gives
them the same render asset. Only missing centered fragment meshes are imported.
"""
from __future__ import annotations

import argparse
from collections import Counter
from functools import lru_cache
import hashlib
import json
import os
from pathlib import Path
import re
import struct
import sys

ROOT = Path(__file__).resolve().parents[1]
PRIVATE = ROOT / "Private"
OUT = PRIVATE / "CampaignGibs"
CATALOG = OUT / "catalog.json"
CONTENT = ROOT / "Unreal/Content"
VERSION = 1

MODELED = {"prop_physics", "prop_physics_override", "prop_physics_multiplayer",
           "prop_dynamic", "prop_dynamic_override", "prop_breakable", "item_crate"}
BRUSH = {"func_breakable", "func_breakable_surf", "func_physbox", "func_physbox_multiplayer"}
BRUSH_GROUP = {0: "Glass", 1: "Wood", 2: "Metal", 3: "Flesh", 4: "Stone",
               5: "Stone", 6: "Metal", 7: "Glass", 8: "Stone", 9: "Wood"}
GROUPS = {"Wood": "woodchunks", "Stone": "concretechunks", "Metal": "metalchunks",
          "Glass": "glasschunks"}
ROCKS = [f"models/props/stones/rock_small{i:02}.mdl" for i in range(1, 5)]


def read(path, default=None):
    if not path.is_file():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def write(path, data):
    raw = json.dumps(data, ensure_ascii=False, indent=1) + "\n"
    if path.is_file() and path.read_text(encoding="utf-8") == raw:
        return
    tmp = path.with_suffix(".tmp")
    tmp.write_text(raw, encoding="utf-8")
    tmp.replace(path)


def normal(path):
    return re.sub(r"/+", "/", path.replace("\\", "/").lower()).removeprefix("./").strip("/")


def mdl(path):
    path = normal(path)
    if not path.startswith("models/"):
        path = "models/" + path
    return path if path.endswith(".mdl") else path + ".mdl"


def number(value, default=0.0):
    try:
        n = float(value)
        return n if abs(n) != float("inf") and n == n else default
    except (ValueError, TypeError):
        return default


@lru_cache(maxsize=16384)
def directory(path):
    return {entry.name.lower(): entry for entry in path.iterdir()} if path.is_dir() else {}


def loose_path(root, relative):
    path = root / relative
    if path.is_file():
        return path
    for component in relative.split("/"):
        root = directory(root).get(component)
        if root is None:
            return None
    return root if root.is_file() else None


class Source:
    def __init__(self):
        sys.path[:0] = [str(ROOT / "Tools/oryginal"), str(ROOT / "Bridge")]
        import dane_lib
        import entlump
        import mesh
        import model

        self.lib, self.entlump, self.mesh, self.model = dane_lib, entlump, mesh, model
        self.folders = tuple(dict.fromkeys(mesh.root / folder for folder in dane_lib.search_paths()))
        self.packed = {}
        self.map_name = None
        self.model._file = self.file
        document = self.kv(self.file("scripts/propdata.txt"))
        self.prop = self.lib.kd(document["propdata.txt"]) if "propdata.txt" in document else document
        self.chunks = {name.lower(): [mdl(path) for path, _ in rows]
                       for name, rows in self.prop.get("breakablemodels", [])}
        self.surfaces = {}
        for file in ("surfaceproperties", "surfaceproperties_arkane", "surfaceproperties_ashen"):
            self.surfaces.update(self.kv(self.file(f"scripts/{file}.txt", missing=b"")))

    def use_map(self, level):
        name = level.name.lower()
        if self.map_name == name:
            return
        path = self.mesh.root / level.bsp
        raw = path.read_bytes() if path.is_file() else self.file(f"maps/{name}.bsp")
        bsp = self.lib.Bsp(raw)
        self.mesh.b = self.model.b = raw
        self.mesh._pakcache = (None, {})
        self.mesh._readmatcache.clear()
        for attr in ("_vmtcache", "_paircache", "_vtfcache"):
            getattr(self.mesh, attr, {}).clear()
        pak = bsp.pak()
        self.packed = {normal(entry): (pak, entry) for entry in pak.namelist()} if pak else {}
        override = self.entlump.override(name)
        if override is None:
            # Kept maps preserve the same entity numbering as their existing exports.
            entities = self.lib.map_entities(name)[0] if name != "l00" else bsp.entities()
        else:
            entities = self.lib.parse_entities(override[0].decode("latin1"))
        self.entities = [self.lib.kd(entity) for entity in entities]
        self.outputs = {parts[0].lower()
                        for entity in entities for _, text in entity
                        if len(parts := re.split(r"[,\x1b]", text, maxsplit=2)) >= 2
                        and parts[1].lower() == "break"}
        self.map_name = name

    @lru_cache(maxsize=4096)
    def loose(self, relative):
        for folder in self.folders:
            if (path := loose_path(folder, relative)) is not None:
                return path
        return None

    def file(self, path, *, missing=None):
        relative = normal(path).removeprefix("mm/")
        if relative in self.packed:
            pak, entry = self.packed[relative]
            return pak.read(entry)
        if (file := self.loose(relative)) is not None:
            return file.read_bytes()
        for key in ("mm/" + relative, relative):
            if key in self.mesh.files:
                return self.mesh.get(key)
        if missing is not None:
            return missing
        raise KeyError(relative)

    def kv(self, raw):
        return self.lib.kd(self.lib.keyvalues(raw.decode("latin1").split("\0", 1)[0]))

    def inherited(self, table, row):
        result = {}
        lineage, seen = [], set()
        while row:
            lineage.append(row)
            base = row.get("base", "").lower()
            if not base or base in seen:
                break
            seen.add(base)
            row = self.lib.kd(table.get(base, []))
        for entry in reversed(lineage):
            result.update(entry)
        return result

    @staticmethod
    def blocks(raw, name):
        return re.findall(rb"\b" + name + rb'"?\s*\{([^{}]*)\}', raw, re.I)

    @lru_cache(maxsize=4096)
    def info(self, path, map_variant=None):
        raw = self.file(path, missing=b"")
        phy = self.file(path[:-4] + ".phy", missing=b"")
        data = b""
        if len(raw) >= 320 and raw.startswith(b"IDST"):
            start, size = struct.unpack_from("<ii", raw, 312)
            if 0 < start < len(raw) and 0 < size <= len(raw) - start:
                data = raw[start:start + size]
        prop = self.blocks(data, b"prop_data")
        values = self.inherited(self.prop, self.kv(prop[0])) if prop else {}
        solids = self.blocks(phy, b"solid")
        solid = self.kv(solids[0]) if solids else {}
        breaks = [self.kv(row) for row in (self.blocks(phy, b"break") or self.blocks(data, b"break"))]
        fragments = [(mdl(row["model"]), row) for row in breaks if row.get("model")]
        return values, solid, fragments

    def model_info(self, path):
        # BSP-packed models can have the same path and different physics on another map.
        variant = self.map_name if path in self.packed or path[:-4] + ".phy" in self.packed else None
        return self.info(path, variant)

    def material(self, path, solid, prop):
        surface = solid.get("surfaceprop", "").lower()
        group = prop.get("breakable_model", "").lower()
        keys = (surface, group, Path(path).stem)
        if "/skeleton/" in path:
            return "Bone"
        if "/provisions/" in path and "flesh" in surface + group:
            return "Produce"
        for material, pattern in (
            ("Metal", r"metal|iron|steel|bronze|copper"),
            ("Glass", r"glass"),
            ("Ceramic", r"pottery|ceramic|porcelain|terracotta|(?:^|_)vase"),
            ("Stone", r"rock|stone|concrete|plaster|brick|rubble|tile"),
            ("Flesh", r"flesh|bloody|meat"),
        ):
            if any(re.search(pattern, key) for key in keys):
                return material
        return "Wood"

    def recipe(self, slot, ent):
        cls = slot.get("cls", "")
        path = normal(slot.get("model") or "")
        legacy = slot.get("splinter", False)
        scripted = (any(key.startswith("onbreak") for key in ent)
                    or (slot.get("name") or "").lower() in self.outputs)
        if cls in BRUSH and path.startswith("*"):
            if not (legacy or scripted or cls.startswith("func_breakable") or number(ent.get("health")) > 0):
                return None
            material = BRUSH_GROUP.get(int(number(ent.get("material"), 1)), "Wood")
            return material, [], "", 0
        if not (cls in MODELED and path.endswith(".mdl")):
            return ("Wood", [], "", 0) if legacy else None
        prop, solid, fragments = self.model_info(path)
        force = cls == "item_crate" or scripted or legacy or number(ent.get("health")) > 0
        if not (force or number(prop.get("health")) > 0 or fragments):
            return None
        material = self.material(path, solid, prop)
        group = prop.get("breakable_model", "").lower()
        return material, fragments, group, int(number(prop.get("breakable_count")))

    def physics(self, path):
        _, solid, _ = self.model_info(path)
        name = solid.get("surfaceprop", "default").lower()
        surface = {**self.lib.kd(self.surfaces.get("default", [])),
                   **self.inherited(self.surfaces, self.lib.kd(self.surfaces.get(name, [])))}
        return dict(mass=number(solid.get("mass")), friction=number(surface.get("friction"), .8),
                    bounce=number(surface.get("elasticity"), .25))


def slots(level):
    entities = read(PRIVATE / f"{level.tag}Entities/entities.json", {}) or {}
    items = read(PRIVATE / f"{level.tag}Items/items.json", {}) or {}
    return [*entities.get("slots", []), *items.get("slots", [])]


def available(asset):
    package, _, _ = asset.partition(".")
    return package.startswith("/Game/") and (CONTENT / (package[6:] + ".uasset")).is_file()


def package(folder, filename, name):
    return f"/Game/{folder}/{filename}/StaticMeshes/{name}.{name}"


def imported_parts():
    """Only reuse packages known to contain centered meshes."""
    assets = {}

    def add(source, asset):
        if source and available(asset):
            assets.setdefault(source, asset)

    for folder, filename, metadata in (
        ("L00Gibs", "Gibs", "gibs.json"),
        ("L00Shards", "Shards", "shards.json"),
        ("L00Items", "Items", "items.json"),
    ):
        for name, path in read(PRIVATE / folder / metadata, {}).get("models", {}).items():
            if folder != "L00Items" or name.startswith("CrateM"):
                add(path, package(folder, filename, name))
    for metadata in sorted(PRIVATE.glob("*Break/break.json")):
        old = read(metadata)
        for family in old.get("families", {}).values():
            for part in family["parts"]:
                if part["mesh"] not in old.get("shared", {}) and any(part["at"]):
                    add(part["model"], package(metadata.parent.name, "Break", part["mesh"]))
    return assets


def scan(source, levels):
    families, maps, invisible = {}, {}, Counter()
    for level in levels:
        source.use_map(level)
        mapping = {}
        for slot in slots(level):
            entity = slot.get("entity")
            if not isinstance(entity, int):
                continue
            ent = source.entities[entity] if 0 <= entity < len(source.entities) else {}
            # Some kept manifests use the BSP without the active override. Never
            # apply script/health metadata from a different classname at that index.
            if ent.get("classname") != slot["cls"]:
                ent = {}
            recipe = source.recipe(slot, ent)
            if recipe is None:
                continue
            path = normal(slot.get("model") or "")
            key = path if path.endswith(".mdl") else f"{level.tag}/{path or entity}"
            if path in source.packed or path[:-4] + ".phy" in source.packed:
                key = f"{level.tag}/{path}"
            if not available(slot.get("asset") or ""):
                invisible[key] += 1
                continue
            mapping[str(entity)] = key
            if key not in families:
                families[key] = (level, path, recipe)
        maps[level.tag] = mapping
    return families, maps, invisible


def model_present(source, path):
    return all(source.file(path[:-4] + ext, missing=b"") for ext in (".mdl", ".vvd", ".dx90.vtx"))


def fallback(source, material, group):
    if material == "Stone" and not group:
        return ROCKS
    if material == "Ceramic" and not group:
        for vessel in ("pottery01", "pottery02"):
            path = f"models/props/tools/humans/{vessel}.mdl"
            parts = source.model_info(path)[2]
            if parts:
                return [part for part, _ in parts]
    if material == "Bone":
        return [path for path, _ in source.model_info("models/props/debris/skeleton/cr_skel_crane.mdl")[2]]
    if material == "Produce":
        return [path for path, _ in source.model_info("models/items/provisions/fruits/red_apple.mdl")[2]]
    if material == "Flesh" and not group:
        return ["models/gibs/hgibs.mdl"]
    # The generic glass shards also fit brittle glazed props.
    return source.chunks.get(group) or source.chunks.get(GROUPS.get(material, "glasschunks"), [])


def asset_key(source, level, path):
    variant = f"{level.tag}/" if any(path[:-4] + ext in source.packed
                                     for ext in (".mdl", ".vvd", ".dx90.vtx", ".phy")) else ""
    shader = "glass-reflect/" if path.startswith("models/gibs/glass_shard") else ""
    return variant + shader + path


def settings(catalog=None):
    if catalog is None:
        catalog = read(CATALOG, {})
    return catalog if catalog.get("version") == VERSION else dict(version=VERSION, maps={}, models={}, assets={})


def audit(source, levels):
    families, maps, invisible = scan(source, levels)
    catalog = settings()
    total, modeled, needs_import = Counter(), Counter(), set()
    prepared = set()
    have_assets = {**imported_parts(), **{p: a for p, a in catalog["assets"].items() if available(a)}}
    for key, (level, parent, (material, fragments, group, _count)) in sorted(families.items(), key=lambda pair: pair[1][0].tag):
        source.use_map(level)
        authored = bool(fragments) and all(model_present(source, path) for path, _ in fragments)
        generic = any(model_present(source, path) for path in fallback(source, material, group))
        kind = "authored" if authored else "generic" if generic else "missing"
        total[kind] += 1
        if parent.endswith(".mdl"):
            modeled[kind] += 1
        loaded = catalog["models"].get(key, {})
        if loaded.get("parts") and all(available(p["asset"]) for p in loaded["parts"]):
            prepared.add(key)
            total["prepared"] += 1
            if parent.endswith(".mdl"):
                modeled["prepared"] += 1
        candidates = [path for path, _ in fragments] if authored else fallback(source, material, group)
        for part in candidates:
            token = asset_key(source, level, part)
            if token not in have_assets and model_present(source, part):
                needs_import.add(token)
        if kind == "missing":
            print("missing", key, material, fragments)
    brushes = {key for key, (_, path, _) in families.items() if not path.endswith(".mdl")}
    prepared_slots = sum(1 for tag, rows in maps.items() for slot, key in rows.items()
                         if key in prepared and catalog["maps"].get(tag, {}).get(slot) == key)
    print(json.dumps(dict(maps=len(maps), slots=sum(map(len, maps.values())),
                          prepared_maps=len(catalog["maps"]), prepared_slots=prepared_slots,
                          meshes_to_import=len(needs_import),
                          mdl_families=len(families) - len(brushes), brush_families=len(brushes),
                          modeled=dict(modeled), unavailable_families=len(invisible),
                          unavailable_mdl=sum(key.endswith(".mdl") for key in invisible),
                          **total), sort_keys=True))


def export(source, levels):
    os.environ.pop("RB_SHARED", None)  # glTF material stubs need a different importer.
    import actors

    families, maps, invisible = scan(source, levels)
    catalog = settings()
    assets = {**imported_parts(), **{p: a for p, a in catalog["assets"].items() if available(a)}}
    out = actors.init()
    out.keep_names = True
    materials, geometry, pending = {}, {}, {}

    def part(path, metadata, key):
        glass = path.startswith("models/gibs/glass_shard")
        if key not in geometry:
            _, _, vertices, pieces, dirs = source.model.data(path)
            xyz = vertices[:, 4:7]
            middle = (xyz.min(0) + xyz.max(0)) * .5
            size = xyz.max(0) - xyz.min(0)
            if key not in assets and key not in pending:
                name = "G_" + hashlib.sha256(key.encode()).hexdigest()[:16]
                actors.new(out, name)
                for label, faces in pieces:
                    if glass:
                        # The Source VMT has only an environment map, no albedo.
                        # Keep a bright specular edge and a translucent interior.
                        if "Glass" not in materials:
                            materials["Glass"] = out.material("Gib_glass", None,
                                                               color=(.52, .70, .72, .52), metal=.08)
                            shader = out.j["materials"][materials["Glass"]]
                            shader["alphaMode"] = "BLEND"
                            shader["pbrMetallicRoughness"]["roughnessFactor"] = .16
                        material = materials["Glass"]
                    else:
                        material, why = actors.dress(out, label, dirs, path, materials, "Gib_")
                        if why:
                            print("fallback", path, label, why)
                    out.part(source.mesh.gl(xyz, middle), vertices[:, 10:12], faces, material)
                if not out.j["meshes"][-1]["primitives"]:
                    raise ValueError(f"{path}: empty mesh")
                pending[key] = name
            geometry[key] = (middle, size, source.physics(path))
        (x, y, z), size, physics = geometry[key]
        return dict(source=key, at=[round(float(i) * 2.54, 2) for i in (x, -y, z)],
                    **physics, debris=metadata.get("debris") == "1"), size

    # Generic gibs can share a pool across different parent brushes and props.
    for key, (level, parent, (material, fragments, group, count)) in sorted(
        families.items(), key=lambda pair: (pair[1][0].tag, pair[0])
    ):
        source.use_map(level)
        parts = []
        exact = bool(fragments) and all(model_present(source, path) for path, _ in fragments)
        rows = fragments if exact else [(path, {}) for path in fallback(source, material, group)]
        # Repeated runs reuse the last complete recipe as well as the meshes.
        signature = hashlib.sha256(json.dumps([2, parent, material, group, count, rows],
                                               sort_keys=True).encode()).hexdigest()
        previous = catalog["models"].get(key, {})
        if (previous.get("signature") == signature and previous.get("parts")
                and all(available(p["asset"]) for p in previous["parts"])):
            continue
        # Repeated gib names in propdata are weights for a random draw.
        for path, metadata in rows:
            if not model_present(source, path):
                print("missing part", key, path)
                continue
            try:
                record, size = part(path, metadata, asset_key(source, level, path))
            except (AssertionError, KeyError, ValueError, struct.error) as error:
                print("bad part", key, path, repr(error))
                continue
            if exact and "plank" in Path(parent).stem:
                raw = source.file(parent)
                hull = struct.unpack_from("<6f", raw, 104)
                long_y = hull[4] - hull[1] > hull[3] - hull[0]
                if (size[1] > size[0]) != long_y:
                    x, y, z = record["at"]
                    record.update(at=[y, -x, z], yaw=-90)
            parts.append(record)
        if exact and len(parts) != len(fragments):
            print("incomplete", key, len(parts), "/", len(fragments))
        pool = "" if exact else f"@{material}.{group}.{count or 4}"
        catalog["models"][key] = dict(material=material, generic=not exact, count=count or 4,
                                      pool=pool, signature=signature, parts=parts)

    OUT.mkdir(exist_ok=True)
    (OUT / "pending.json").unlink(missing_ok=True)
    if pending:
        batch = hashlib.sha256("\0".join(sorted(pending)).encode()).hexdigest()[:16]
        folder = "CampaignGibs/B_" + batch
        out.save(str(OUT / "Pending.glb"))
        assets.update({key: package(folder, "Pending", name) for key, name in pending.items()})
    for key in families:
        for row in catalog["models"][key]["parts"]:
            if "source" in row:
                row["asset"] = assets[row.pop("source")]
    catalog["maps"].update(maps)
    used = {key for mapping in catalog["maps"].values() for key in mapping.values()}
    catalog["models"] = {key: recipe for key, recipe in catalog["models"].items() if key in used}
    catalog["assets"] = assets
    if pending:
        write(OUT / "pending.json", dict(folder=folder, meshes=[assets[key] for key in pending],
                                         translucent=[assets[key] for key in pending if "glass-reflect/" in key],
                                         catalog=catalog))
    else:
        write(CATALOG, catalog)
    result = Counter("generic" if catalog["models"][key]["generic"] else "authored"
                     for key in families if catalog["models"][key]["parts"])
    print("maps", len(maps), "slots", sum(map(len, maps.values())), "new meshes", len(pending),
          "families", len(families), "unavailable", len(invisible), dict(result))


def disable_nanite(u, mesh):
    subsystem = u.get_editor_subsystem(u.StaticMeshEditorSubsystem)
    settings = subsystem.get_nanite_settings(mesh)
    if settings.enabled:
        settings.enabled = False
        subsystem.set_nanite_settings(mesh, settings, True)
        if subsystem.get_nanite_settings(mesh).enabled or not u.EditorAssetLibrary.save_loaded_asset(mesh, False):
            raise RuntimeError("could not save translucent mesh " + mesh.get_path_name())


def import_pending(u):
    job = read(OUT / "pending.json")
    project = Path(u.Paths.convert_relative_path_to_full(u.Paths.project_dir())).resolve()
    if project != ROOT / "Unreal":
        raise RuntimeError("wrong project")
    task = u.AssetImportTask()
    task.filename = str(OUT / "Pending.glb")
    task.destination_path = "/Game/" + job["folder"]
    task.automated = task.save = True
    task.replace_existing = False
    u.AssetToolsHelpers.get_asset_tools().import_asset_tasks([task])
    lib = u.EditorAssetLibrary
    materials = set()
    translucent = set(job.get("translucent", []))
    for path in job["meshes"]:
        asset = lib.load_asset(path)
        if not isinstance(asset, u.StaticMesh) or not available(path):
            raise RuntimeError("missing fragment " + path)
        if path in translucent:
            disable_nanite(u, asset)
            continue
        for slot in asset.get_editor_property("static_materials"):
            material = slot.get_editor_property("material_interface")
            if material:
                materials.add(material)
    for material in materials:
        if not u.AshenMaterialLibrary.ensure_nanite_usage(material) or not lib.save_loaded_asset(material, False):
            raise RuntimeError("could not save " + material.get_path_name())
    write(CATALOG, job["catalog"])
    (OUT / "pending.json").unlink()
    (OUT / "Pending.glb").unlink()
    u.log(f"CampaignGibs imported meshes={len(job['meshes'])} materials={len(materials)}")
    u.SystemLibrary.quit_editor()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--audit", action="store_true")
    mode.add_argument("--maps", nargs="+", metavar="MAP")
    args = parser.parse_args()
    host = Path(os.environ["RB_HOST"]).expanduser()
    if not (host / ".ashen-l00-sandbox").is_file():
        parser.error("RB_HOST must be the marked local copy")
    source = Source()
    from levels import LEVELS

    if args.audit or args.maps == ["all"]:
        selected = LEVELS
    else:
        names = {name.upper() for name in args.maps}
        selected = [level for level in LEVELS if level.name in names]
        if len(selected) != len(args.maps):
            parser.error("use distinct campaign map names or 'all'")
    (audit if args.audit else export)(source, selected)


if __name__ == "__main__":
    try:
        import unreal
    except ImportError:
        main()
    else:
        import_pending(unreal)
