"""Export the L00 brush and prop entities which UE does not draw yet.

Writes Private/L00Entities/{Entities.glb,entities.json} from the marked local
RB_HOST copy. Brush models are exported in model space (pivot = entity
origin), props like actors.extras(). The manifest also lists entities that
other UE modules draw: the bridge matches them too, so their Source objects
cannot be mistaken for one of ours.
"""
from __future__ import annotations

import collections
import json
import math
import os
from pathlib import Path
import re
import struct

import numpy as np

import l00_gibs
import actors
import mesh
import model


PROJECT = Path(__file__).resolve().parents[1]
PRIVATE = PROJECT / "Private"
OUT = PRIVATE / "L00Entities"
ASSET = "/Game/L00Entities/Entities/StaticMeshes/{0}.{0}"
# Classes the plugin reports (func_/prop_) and which can carry a visible model.
BRUSH_CLASSES = ("func_breakable", "func_physbox", "func_brush", "func_door",
                 "func_door_rotating", "func_rotating", "func_button",
                 "func_rot_button")
PROP_CLASSES = ("prop_dynamic", "prop_physics", "prop_trap",
                "prop_door_free_rotating")
MATCH_CM = 15.0


def game(p):
    """Source position to UE centimetres (Ashen02.cpp Game())."""
    return ((p[0] - 1408.0) * 2.54, (320.0 - p[1]) * 2.54, (p[2] + 416.0) * 2.54)


def read_entities():
    text = mesh.lump(0).decode("latin1")
    return [dict(re.findall(r'"([^"]*)"\s*"([^"]*)"', block))
            for block in re.findall(r"\{([^{}]*)\}", text)]


def vector(entity, key):
    try:
        value = [float(x) for x in entity.get(key, "0 0 0").split()]
    except ValueError:
        value = []
    return value if len(value) == 3 and all(map(math.isfinite, value)) else [0.0] * 3


def starts_hidden(entity):
    def number(key):
        try:
            return int(float(entity.get(key, "0")))
        except ValueError:
            return 0
    return (number("StartDisabled") == 1 and entity["classname"] == "func_brush"
            or number("rendermode") == 10 or bool(number("effects") & 32))


def owner_module(entity, path):
    """The existing UE module which already draws this entity, or None."""
    name = entity.get("targetname", "")
    parent = entity.get("parentname", "")
    stem = path.rsplit("/", 1)[-1]
    if re.fullmatch(r"tuto_physics\.break\.planks01\.[abcd]", name) \
            or name == "tuto_physics.break.crate":
        return "AshenPlanks"
    if name == "tuto_physics.planks" or stem == "cratea_small4.mdl":
        return "AshenTunnel"
    if entity["classname"] == "prop_door_free_rotating" and name == "chest2":
        return "AshenChest"
    if name in ("Key", "Key_start", "Key_end", "door01.door.MDL", "door04.door.MDL"):
        return "AshenEntrance"
    if parent in ("door02.door", "door02.lever.rot_button"):
        return "AshenGate"
    if stem == "l12_coffin.mdl" and entity["classname"] == "prop_dynamic":
        return "AshenCoffin"
    if parent == "door05.door":
        return "wiersz moving 326 (krata areny)"
    if parent == "door06.door":
        return "ExitGrid"
    return None


def scene_rows():
    """Rows of the base scene: (kind, mesh name, UE position)."""
    path = PRIVATE / "scene.json"
    if not path.is_file():
        raise ValueError("Brak Private/scene.json")
    scene = json.loads(path.read_text())
    rows = [("static", r[0].rsplit(".", 1)[-1], r[1:4]) for r in scene.get("rows", [])]
    rows += [("moving", str(r[0]), r[2:5]) for r in scene.get("moving", [])
             if r[0] in (98, 99, 326)]
    return rows


def static_prop_names():
    """Positions of engine static props (lump 35), drawn by the Details meshes."""
    return [(name, pos) for name, pos, _ in actors.props()]


class Materials:
    """Exact Source materials shared by every exported brush model."""

    def __init__(self, f):
        self.f = f
        self.brush = {}
        self.substitutes = []

    def surface(self, name):
        name = mesh._cleanpath(name) or name
        if name not in self.brush:
            pair = mesh._exact(name)
            stem = re.sub("[^A-Za-z0-9_]+", "_", mesh.original_name(name))
            label = "Brush_%s_%d" % (stem[-40:], len(self.brush))
            library = None
            if os.environ.get("RB_SHARED"):
                import shared_skip as library
            shared = library and library.material(name)
            if pair:
                material = library.stub(self.f, shared) if shared else \
                    mesh.bake(self.f, label, *pair, n=1024, exact=True)
                real = pair[0]
                scale = real.info.get("ashen_scale")
                size = real.size
            else:
                kind = mesh.matkey(mesh.original_name(name))
                material = mesh.bake(self.f, label, substrate=kind, n=512, exact=True)
                self.substitutes.append(name)
                scale = size = None
            self.brush[name] = (material, scale, size)
        return self.brush[name]


# Brush models Source draws solid black: the block on the tutorial cut rope.
BLACK_BRUSHES = {88}


class Bsp:
    def __init__(self):
        s = mesh.lump(43)
        names = [s[i:].split(b"\0")[0].decode("latin1").lower()
                 for i, in mesh.items(44, "i")]
        self.tex = [(names[i], w, h) for i, w, h in mesh.items(2, "12xiii8x")]
        self.infos = mesh.items(6, "8f56xii")
        vertices = np.frombuffer(mesh.lump(3), "<f4").reshape(-1, 3)
        edges = np.frombuffer(mesh.lump(12), "<u2").reshape(-1, 2)
        se = np.frombuffer(mesh.lump(13), "<i4")
        self.surf = vertices[edges[abs(se), (se < 0).astype(int)]]
        self.planes = np.array(mesh.items(1, "4f4x"))[:, :3]
        self.faces = mesh.items(7, "HBxihhh2x4xif28x")
        self.models = mesh.items(14, "9f4i")

    def bounds(self, index):
        row = self.models[index]
        return list(row[0:3]), list(row[3:6])

    def visible_faces(self, index):
        """Drawable faces of one brush model, grouped by texture name."""
        row = self.models[index]
        first, count = row[11], row[12]
        groups = collections.defaultdict(list)
        for p, side, start, num, tid, di, off, area in self.faces[first:first + count]:
            *uvs, flags, j = self.infos[tid]
            name, w, h = self.tex[j]
            if flags & (0x80 | 4 | 2) or num < 3 or di >= 0 \
                    or name.startswith(("tools/", "effects/", "decals/", "sprites/")) \
                    and not (index in BLACK_BRUSHES and name.startswith("tools/toolsblack")):
                continue
            pts = self.surf[start:start + num].astype(float)
            normal = self.planes[p]  # dface.side must not flip it again
            tri = np.array([(0, k, k + 1) for k in range(1, len(pts) - 1)])
            cross = np.cross(pts[tri[:, 1]] - pts[tri[:, 0]], pts[tri[:, 2]] - pts[tri[:, 0]])
            keep = abs(cross @ normal) > .001
            tri = tri[keep]
            if not len(tri):
                continue
            if (cross[keep][0] @ normal) < 0:
                tri = tri[:, [0, 2, 1]]
            groups[name].append((pts, np.array(uvs).reshape(2, 4), w, h, tri))
        return groups


def add_brush(f, materials, key, groups):
    actors.new(f, key)
    for name, faces in sorted(groups.items()):
        material, scale, size = materials.surface(name)
        pos, uv, inds = [], [], []
        for pts, t, w, h, tri in faces:
            rescale = 1
            if scale is not None:
                rescale = np.array(scale) * [w, h] / size
            coords = (pts @ t[:, :3].T + t[:, 3]) / np.array([max(w, 1), max(h, 1)]) * rescale
            inds.extend((tri + len(pos)).tolist())
            pos.extend(mesh.gl(pts, (0, 0, 0)))
            uv.extend(coords.tolist())
        f.part(pos, uv, inds, material)


def hull(header):
    """Model-space bounds from the MDL header (hull, else view box)."""
    values = struct.unpack_from("<12f", header, 104)
    low, high = list(values[0:3]), list(values[3:6])
    if not any(low) and not any(high):
        low, high = list(values[6:9]), list(values[9:12])
    return low, high


def configure_breaks(slots):
    """Use MDL health/PHY pieces and BSP break inputs, including zero-health traps."""
    entities = read_entities()
    scripted = {value.split(",")[0].lower() for ent in entities for value in ent.values()
                if ",break," in value.lower()}
    for row in slots:
        ent = entities[row["entity"]]
        path = row["model"]
        group = ""
        if row["cls"] in ("func_physbox", "func_breakable"):
            if (float(ent.get("health", 0)) > 0 or int(ent.get("propdata", 0))
                    or row["name"].lower() in scripted or row["name"].startswith("func_physbox_trap_planks_")):
                group = {"8": "Stone", "2": "Metal"}.get(ent.get("material"), "Wood")
        elif row["cls"] in ("prop_physics", "prop_dynamic") and "mm/" + path in mesh.files:
            health, pieces = l00_gibs.prop_info(path)
            if health or pieces or "OnBreak" in ent:
                group = l00_gibs.PARENTS.get(Path(path).stem, "Wood")
        row.update(splinter=bool(group), debris=group)


def export():
    marker = Path(os.environ["RB_HOST"]).expanduser().resolve() / ".ashen-l00-sandbox"
    if not marker.is_file():
        raise ValueError("RB_HOST nie wskazuje oznaczonej lokalnej kopii")
    OUT.mkdir(parents=True, exist_ok=True)
    bsp = Bsp()
    rows = scene_rows()
    statics = static_prop_names()
    f = actors.init()
    f.j["asset"]["generator"] = "Ashen Reborn L00 entities (local RB_HOST)"
    materials = Materials(f)
    prop_cache, models, slots, ignored = {}, {}, [], []

    for index, entity in enumerate(read_entities()):
        kind = entity.get("classname", "")
        value = re.sub(r"^\./", "", entity.get("model", "").replace("\\", "/"))
        is_brush = value.startswith("*") and kind in BRUSH_CLASSES
        is_prop = value.lower().endswith(".mdl") and kind in PROP_CLASSES
        if not is_brush and not is_prop:
            if value:
                reason = ("plugin nie wysyła tej klasy" if not kind.startswith(("func_", "prop_", "trigger_", "npc_"))
                          else "klasa pomijana")
                if not kind.startswith(("trigger_", "npc_")):
                    ignored.append(dict(entity=index, cls=kind, name=entity.get("targetname", ""),
                                        model=value, reason=reason))
            continue
        path = value.lower()
        row = dict(entity=index, cls=kind, name=entity.get("targetname", ""), model=path,
                   pos=vector(entity, "origin"), angles=vector(entity, "angles"),
                   hidden=starts_hidden(entity), mesh=None, splinter=False, replaces=[])
        here = game(row["pos"])
        reason = owner_module(entity, path)
        if reason:
            reason = "rysuje " + reason
        elif is_prop:
            for scene_kind, label, position in rows:
                if math.dist(here, position) <= MATCH_CM:
                    if scene_kind == "moving" and label not in ("98", "99"):
                        reason = "rysuje wiersz moving %s" % label
                    elif scene_kind == "static" and label.startswith("Scene"):
                        row["replaces"].append([label, list(position)])
            if not reason and any(n == path and math.dist(row["pos"], p) <= 4 for n, p in statics):
                reason = "rysuje prop statyczny (Details)"

        if is_brush:
            number = int(path[1:])
            row["mins"], row["maxs"] = bsp.bounds(number)
            groups = bsp.visible_faces(number)
            if not reason and not groups:
                reason = "brak widocznych ścian"
            elif not reason and all("fog" in name.rsplit("/", 1)[-1] for name in groups):
                reason = "karta mgły"
            if not reason:
                key = "B%03d" % number
                if key not in models:
                    add_brush(f, materials, key, groups)
                    models[key] = path
                row["mesh"] = key
        else:
            try:
                if path not in prop_cache:
                    prop_cache[path] = model.data(path)
                header, _, vertices, parts, dirs = prop_cache[path]
                row["mins"], row["maxs"] = hull(header)
                assert parts and all(len(faces) > 0 for _, faces in parts)
            except Exception as error:
                row.setdefault("mins", [0.0] * 3)
                row.setdefault("maxs", [0.0] * 3)
                reason = reason or "nie wczytano modelu: " + (str(error) or type(error).__name__)
            if not reason and "models/fx/" in path:
                reason = "efekt addytywny"
            if not reason:
                key = next((k for k, v in models.items() if v == path), None)
                library = None
                if os.environ.get("RB_SHARED"):
                    import shared_skip as library
                if library and library.model(path):
                    row["shared"] = library.model(path)
                    if key is None:
                        key = "P%03d" % sum(k.startswith("P") for k in models)
                        models[key] = path
                elif key is None:
                    key = "P%03d" % sum(k.startswith("P") for k in models)
                    actors.new(f, key)
                    cache = materials.__dict__.setdefault("props", {})
                    for label, faces in parts:
                        material, why = actors.dress(f, label, dirs, path, cache, "Entity_")
                        if why:
                            materials.substitutes.append(label)
                        f.part(mesh.gl(vertices[:, 4:7], (0, 0, 0)), vertices[:, 10:12],
                               faces, material)
                    models[key] = path
                row["mesh"] = key

        if row["mesh"] is None:
            row["replaces"] = []
            ignored.append(dict(entity=index, cls=kind, name=row["name"], model=path, reason=reason))
        row["asset"] = ASSET.format(row["mesh"]) if row["mesh"] else None
        if row["mesh"] and row.get("shared"):
            row["asset"] = "/Game/SharedProps/{0}.{0}".format(row["shared"])
        slots.append(row)

    if not models:
        raise ValueError("Brak modeli do eksportu")
    glb = OUT / "Entities.glb"
    f.keep_names = True  # File.save would name a single mesh after the path stem
    if f.j["meshes"]:
        f.save(str(glb) + ".part")
        os.replace(str(glb) + ".part", glb)
    else:  # every model comes from the shared library
        glb.unlink(missing_ok=True)
    configure_breaks(slots)
    manifest = dict(version=1, models=sorted(models), slots=slots, ignored=ignored)
    part = OUT / "entities.json.part"
    part.write_text(json.dumps(manifest, ensure_ascii=False, indent=1))
    os.replace(part, OUT / "entities.json")

    drawn = [r for r in slots if r["mesh"]]
    print("L00Entities modele=%d sloty=%d rysowane=%d zamienniki=%d" %
          (len(models), len(slots), len(drawn), len(materials.substitutes)))
    for r in drawn:
        print("  + %4d %-18s %-44s %s%s%s" % (
            r["entity"], r["cls"], r["name"] or "-", r["model"].rsplit("/", 1)[-1],
            " [start ukryta]" if r["hidden"] else "",
            " [zastępuje aktora sceny]" if r["replaces"] else ""))
    for r in ignored:
        print("  - %4d %-18s %-44s %s: %s" % (
            r["entity"], r["cls"], r["name"] or "-", r["model"].rsplit("/", 1)[-1], r["reason"]))


if __name__ == "__main__":
    export()
