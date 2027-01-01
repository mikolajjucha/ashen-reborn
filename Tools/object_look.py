"""ObjLook: the look of the world materials for everything that is not the world.

Brush and prop entities, break parts, gibs and crates keep the flat materials
of their import: their names (M_Brush_*, M_Entity_*, M_Break_*) never match an
instance of <Tag>Look. This tool finds the game material behind each of them
and writes one look per game material, shared by all maps:

  Private/ObjLook/spec.json    instances for map_look_mats_import.py (RB_OBJECTS=1)
  Private/ObjLook/table.json   imported material -> instance, read by AshenLookMats.h
  Private/ObjLook/SharedTex, SharedLook   pictures the shared library lacks

Masks and relief come from the code of the shared library (shared_lib.py), so
what the library already has is only referred to. No floor grime: the objects
move. See-through and glowing materials are left alone. To replace a texture
everywhere, name the game material in Tools/look_swap.json.

  bash Tools/object_look.sh [project dir]     (RB_OBJ_MAPS=l00,l01_a limits it)
"""
import collections
import io
import json
import math
import os
import re
import struct
import sys
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("RB_MAP", "l01_a")
import shared_lib as S  # noqa: E402
import mesh  # noqa: E402
import l00_look_mats as base  # noqa: E402
import map_look_mats as look_maps  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
PRIVATE = ROOT / "Private"
OUT = PRIVATE / "ObjLook"
SWAP = {k: v for k, v in json.loads((ROOT / "Tools/look_swap.json").read_text()).items() if k[0] != "_"}
# Painted, soft, glowing or see-through: these keep the material they have.
SKIP = re.compile(r"water|M_Hide|bush|shrub|leaves|_web_|flag(?!stone)|cloth|ashes|logs01|_ball|flour|"
                  r"^dev_|^tools_tools|toolsblack|glass|crystal|potion|^effects_|^decals_|scroll|arkane", re.I)
# Black in the game, or 64 px: pictures made here (art()).
BURNT, BREAK = "generic/l01/l01_burntslates", "generic/l01/l01_stonebreak"
CAGE = "models/l10_hangingcage/l10_hangingcage"
SLATES = "generic/l01/l01_roofrecslate_a"
NAME = re.compile(r"^M_(Brush|Entity|Break|Gib|Shard|Extra|Item|Gate|Entrance)_(.+)_(\d+)$")
# GLB of Private/ -> folder of its materials in /Game. {t} is the map's tag.
GROUPS = (("{t}Entities/Entities.glb", "{t}Entities/Entities/Materials"),
          ("{t}Break/Break.glb", "{t}Break/Break/Materials"))
L00 = (("L00Gibs/Gibs.glb", "L00Gibs/Gibs/Materials"), ("L00Shards/Shards.glb", "L00Shards/Shards/Materials"),
       ("L00Items/Items.glb", "L00Items/Items/Materials"), ("L00Extras/Extras.glb", "L00Extras/Extras/Materials"),
       ("L00Gate/Gate.glb", "L00Gate/Gate/Materials"))
plain = lambda text: re.sub("[^A-Za-z0-9_]+", "_", text)


def read_glb(path):
    """(JSON, function giving the picture of a texture index)."""
    f = open(path, "rb")
    head = f.read(20)
    doc = json.loads(f.read(struct.unpack_from("<I", head, 12)[0]))
    start = f.tell() + 8

    def picture(index):
        view = doc["bufferViews"][doc["images"][doc["textures"][index]["source"]]["bufferView"]]
        f.seek(start + view.get("byteOffset", 0))
        return Image.open(io.BytesIO(f.read(view["byteLength"])))
    return doc, picture


def accessor(doc, blob, index):
    a = doc["accessors"][index]
    view = doc["bufferViews"][a["bufferView"]]
    kind, parts = np.dtype({5121: "u1", 5123: "<u2", 5125: "<u4", 5126: "<f4"}[a["componentType"]]), \
        {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}[a["type"]]
    step = view.get("byteStride") or kind.itemsize * parts
    start = view.get("byteOffset", 0) + a.get("byteOffset", 0)
    return np.ndarray((a["count"], parts), kind, blob, start, (step, kind.itemsize))


def laid_sizes(path, doc, samples):
    """Add to samples {material name: [(cm per repeat along u, v, area)]}: how
    large the mapper really laid each texture. Nodes only move and turn."""
    with open(path, "rb") as f:
        head = f.read(20)
        f.seek(struct.unpack_from("<I", head, 12)[0] + 8, 1)
        blob = f.read()
    for one in doc["meshes"]:
        for part in one["primitives"]:
            if part.get("mode", 4) != 4 or "TEXCOORD_0" not in part["attributes"] or "material" not in part:
                continue
            at = accessor(doc, blob, part["attributes"]["POSITION"]).astype(float) * 100
            uv = accessor(doc, blob, part["attributes"]["TEXCOORD_0"]).astype(float)
            tri = accessor(doc, blob, part["indices"]).reshape(-1, 3) if "indices" in part else np.arange(len(at)).reshape(-1, 3)
            a, b = at[tri[:, 1]] - at[tri[:, 0]], at[tri[:, 2]] - at[tri[:, 0]]
            p, q = uv[tri[:, 1]] - uv[tri[:, 0]], uv[tri[:, 2]] - uv[tri[:, 0]]
            det = p[:, 0] * q[:, 1] - p[:, 1] * q[:, 0]
            area = np.linalg.norm(np.cross(a, b), axis=1) / 2
            ok = (np.abs(det) > 1e-9) & (area > 1e-3)
            if ok.any():
                a, b, p, q, det = a[ok], b[ok], p[ok], q[ok], det[ok, None]
                u = np.linalg.norm((a * q[:, 1:] - b * p[:, 1:]) / det, axis=1)
                v = np.linalg.norm((b * p[:, :1] - a * q[:, :1]) / det, axis=1)
                samples.setdefault(doc["materials"][part["material"]]["name"], []).append(np.stack([u, v, area[ok]], 1))


def middle(rows):
    """Area-weighted medians of (u, v)."""
    rows = np.concatenate(rows)
    out = []
    for k in (0, 1):
        order = np.argsort(rows[:, k])
        total = np.cumsum(rows[order, 2])
        out.append(float(rows[order[np.searchsorted(total, total[-1] / 2)], k]))
    return out


def small(im):
    return np.asarray(im.convert("RGB").resize((32, 32), Image.Resampling.BOX), float)


_folders = {}


def anywhere(label):
    """Every models/ material of the game files with this name."""
    if not _folders:
        names = [k.split("materials/", 1)[1] for k in mesh.files if k.endswith(".vmt") and "materials/models/" in k]
        for folder in S.search_folders():
            top = S.GAME / folder / "materials"
            names += [str(p.relative_to(top)).lower() for p in (top / "models").rglob("*.vmt")] if top.is_dir() else []
        for n in dict.fromkeys(names):
            _folders.setdefault(plain(Path(n).stem.lower()), []).append(n[:-4])
    return _folders.get(label.lower(), [])


def find_source(name, picture, paths):
    """(game material path, picture difference) of an imported material."""
    kind, stem, _ = NAME.match(name).groups()
    if kind == "Brush":
        found = [p for p in paths if plain(p)[-40:] == stem]
    else:
        squeeze = lambda p: re.sub("[^A-Za-z0-9]+", "_", p.rsplit("/", 1)[-1])
        found = [p for p in paths if p.startswith("models/") and squeeze(p) == stem.lower()]
        found = found or [p for p in anywhere(stem)]
    best = None
    for path in dict.fromkeys(found):
        pair = mesh.vmt_pair(path)
        if not pair:
            continue
        gap = float(np.abs(small(pair[0]) - picture).mean())
        if (S.shader_of(path) or "").startswith("unlit"):
            gap += 1        # an unlit copy of the same picture: only without a lit one
        if best is None or gap < best[1]:
            best = path, gap
    return best


def collect(scans, entries):
    """Materials drawn by objects: ({imported path: content}, {content: entry}, notes, library, sizes)."""
    table, wanted, notes, laid = {}, {}, collections.defaultdict(list), {}
    shared = json.loads((PRIVATE / "SharedMeta/manifest.json").read_text())
    by_asset = {e["asset"]: (k, e) for k, e in entries.items()}
    # Crates and the like with sharper pictures of their own (AshenPropTex.h).
    sharper = {p.stem for p in (ROOT / "Unreal/Content").glob("L*PropTex/Instances/*.uasset")}
    limit = [m for m in os.environ.get("RB_OBJ_MAPS", "").lower().split(",") if m]
    for level in look_maps_levels():
        name, tag = level
        if limit and name not in limit:
            continue
        S.use_map(name)
        paths = {p: k for k, e in scans[name]["materials"].items() for p in e["paths"]}
        groups = [(a.format(t=tag), b.format(t=tag)) for a, b in GROUPS] + (list(L00) if name == "l00" else [])
        assets = set()
        for glb, folder in groups:
            if not (PRIVATE / glb).is_file():
                continue
            doc, picture = read_glb(PRIVATE / glb)
            sizes = {}
            laid_sizes(PRIVATE / glb, doc, sizes)
            for label, rows in sizes.items():
                laid.setdefault("/Game/%s/%s" % ("SharedMats" if label.startswith("MI_") else folder, label), []).extend(rows)
            for m in doc["materials"]:
                label = m["name"]
                if label.startswith("MI_"):
                    assets.add(label)
                    continue
                if not NAME.match(label):
                    notes["bez nazwy gry"].append(folder + "/" + label)
                    continue
                if (folder + "/" + label).replace("/", "_") in sharper:
                    notes["pominięte"].append(folder + "/" + label + " (PropTex)")
                    continue
                if SKIP.search(NAME.match(label)[2]) or "emissiveTexture" in m:
                    notes["pominięte"].append(folder + "/" + label)
                    continue
                found = find_source(label, small(picture(m["pbrMetallicRoughness"]["baseColorTexture"]["index"])), paths)
                if not found:
                    notes["brak materiału gry"].append(folder + "/" + label)
                    continue
                path, gap = found
                real, content, record = S.describe(path)
                if not content:
                    notes["brak materiału gry"].append("%s/%s (%s)" % (folder, label, record))
                    continue
                if gap > 12:
                    notes["inny obraz niż w imporcie"].append("%s/%s %s %.0f" % (folder, label, real, gap))
                    continue
                e = entries.get(content)
                if not e:
                    e = entries[content] = dict(asset="MI_" + S.slug(real)[-80:] + "_o" + content[:5], content=content,
                                                maps={name}, paths={real: {name}}, primary=real, record=record,
                                                rep=name, size=None, area=0.)
                wanted[content] = e
                table["/Game/%s/%s" % (folder, label)] = content
        # Entities drawn with models or materials of the shared library.
        manifest = PRIVATE / (tag + "Entities/entities.json")
        for row in json.loads(manifest.read_text())["slots"] if manifest.is_file() else ():
            model = re.match("/Game/SharedProps/([^.]+)", row.get("asset") or "")
            if model:
                one = shared["assets"].get(model[1]) or shared["assets"].get(model[1].removesuffix("_smooth"), {})
                assets.update(one.get("slots", ()))
        for label in assets:
            if label in by_asset:
                key, e = by_asset[label]
                if not SKIP.search(label[3:]) and shared["assets"].get(label, {}).get("class") in ("opaque", "masked"):
                    wanted[key] = e
                    table["/Game/SharedMats/" + label] = key
        print("%-7s obiekty: %d" % (name, sum(v in wanted for v in table.values())), flush=True)
    return table, wanted, notes, shared, laid


def look_maps_levels():
    from levels import LEVELS
    return [(level.name.lower(), level.tag) for level in LEVELS]


# --- pictures the game does not have -----------------------------------

def linear(c):
    return (c / 255.) ** 2.2


def srgb(c):
    return np.uint8(np.clip(c, 0, 1) ** (1 / 2.2) * 255 + .5)


def burnt_roof(alpha):
    """Charred slates: the intact roof of the same street, same rows, without
    its colour; the silhouette of the black original. 15.6 m per repeat."""
    size, times = 2048, 5
    pair = mesh.vmt_pair(SLATES)
    step = size // times + 1
    sheet = lambda im: Image.fromarray(np.tile(np.asarray(
        im.convert("RGB").resize((step, step), Image.Resampling.LANCZOS)), (times, times, 1))).resize((size, size))
    lum = linear(np.asarray(sheet(pair[0]), float)) @ [.2126, .7152, .0722]
    lum = lum / lum.mean()
    wide = np.asarray(Image.fromarray(np.float32(base.noise(512, 1.5, 71, low=3))).resize((size, size), Image.Resampling.BICUBIC))
    spot = np.asarray(Image.fromarray(np.float32(base.noise(1024, 1.0, 72, low=18))).resize((size, size), Image.Resampling.BICUBIC))
    ash, soot = base.step(wide + .35 * spot, .5, 1.9), base.step(-wide + .3 * spot, .3, 1.7)
    tone = .034 * np.clip(lum, .25, 2.6) ** .8 * (1 - .55 * soot) * (1 + 1.1 * ash) * (1 + .12 * spot)
    colour = tone[..., None] * (np.array([1.04, 1., .95]) * (1 - ash[..., None]) + np.array([.98, 1., 1.03]) * ash[..., None])
    picture = Image.fromarray(srgb(colour)).convert("RGBA")
    picture.putalpha(alpha.resize((size, size), Image.Resampling.BICUBIC))
    r, g, b = sheet(pair[1]).split()
    return picture, Image.merge("RGB", (r, g.point(lambda v: 255 - v), b))


def black_iron(alpha):
    """Forged iron for a picture that is plain black; its own relief stays."""
    size = alpha.size[0]
    rust = base.step(base.noise(size, 1.3, 91, low=4), .4, 2.)[..., None]
    tone = np.clip(.045 * (1 + .25 * base.noise(size, .8, 92, low=20)), .01, .1)[..., None]
    colour = tone * (np.array([1., .97, .93]) * (1 - rust) + np.array([1.35, .9, .62]) * rust)
    picture = Image.fromarray(srgb(colour)).convert("RGBA")
    picture.putalpha(alpha)
    return picture


def lit_gain(path, row):
    """Lift for materials so dark that no lamp shows them: Source draws such
    iron with reflections of its own (envmap), which are not ported."""
    with Image.open(path) as im:
        im.thumbnail((256, 256))
        a = np.asarray(im.convert("RGBA"), float)
    light = linear(a[..., :3]) @ [.2126, .7152, .0722]
    used = light[(light > 5e-4) & ((a[..., 3] > 80) | (row["cutoff"] is None))]
    light = float(used.mean()) if used.size else 1.
    return min(max((.04 / light) ** .75, 1.), 3.) if row["metal"] else min(max((.02 / light) ** .5, 1.), 1.4)


def broken_stone(original):
    """Fracture face: the tones and moss of the 64 px original, new grain."""
    size = 512
    soft = np.asarray(original.convert("RGB"), float)
    soft = np.stack([base.blur(linear(soft[..., k]), 1.2) for k in range(3)], -1)
    wide = np.stack([np.asarray(Image.fromarray(np.float32(np.tile(soft[..., k], (3, 3)))).resize(
        (size * 3, size * 3), Image.Resampling.BICUBIC))[size:2 * size, size:2 * size] for k in range(3)], -1)
    chips = base.noise(size, 1.5, 81, low=3)
    facet = np.abs(base.noise(size, 1.7, 82, low=4)) - .8      # ridges between broken planes
    grain = base.noise(size, .7, 83, low=30)
    pits = base.step(base.noise(size, .9, 84, low=14), 1.3, 2.4)
    h = .9 * chips - .7 * facet + .18 * grain - 1.1 * pits
    shade = np.clip(1 + .24 * chips - .2 * facet + .2 * grain - .5 * pits, .3, 1.9)[..., None]
    colour = wide * shade
    colour *= linear(np.asarray(original.convert("RGB"), float)).mean((0, 1)) / colour.mean((0, 1))
    h = base.blur(h, .8)
    gx, gy = ((np.roll(h, -1, a) - np.roll(h, 1, a)) / 2 for a in (1, 0))
    gain = .30 / max(np.sqrt(gx * gx + gy * gy).mean(), 1e-6)
    n = np.stack([-gx * gain, gy * gain, np.ones_like(h)], -1)
    n /= np.linalg.norm(n, axis=-1, keepdims=True)
    return Image.fromarray(srgb(colour)), Image.fromarray(np.uint8((n * .5 + .5) * 255 + .5))


def art(path):
    """(colour, glTF normal, size in cm or None, class) instead of the game's pictures, or None."""
    row = SWAP.get(path)
    if row:
        load = lambda k: Image.open(PRIVATE / row[k]) if row.get(k) else None
        return load("D"), load("N"), row.get("size"), row.get("class")
    if path == BURNT:
        return *burnt_roof(mesh.vmt_pair(path)[0].convert("RGBA").getchannel("A")), None, "masked"
    if path == CAGE:
        return black_iron(mesh.vmt_pair(path)[0].convert("RGBA").getchannel("A")), None, None, "masked"
    if path == BREAK:
        return *broken_stone(mesh.vmt_pair(path)[0]), None, "opaque"
    return None


_export = S.export_material


def export_material(e):
    record = e["record"]
    # Some crates and barrels are unlit in the game files; here the lamps light them.
    if record["cls"] == "unlit" and re.search("barrel|crate", e["primary"]) and "$additive" not in record["params"]:
        e["record"] = dict(record, cls="opaque")
    row, files = _export(e)
    made = art(e["primary"])
    if made:
        colour, normal, size, cls = made
        stem = "T_obj_" + S.slug(e["primary"])[-50:]
        for slot, im, kind in (("D", colour, "DA" if cls == "masked" else "D"), ("N", normal, "N")):
            if im:
                name, facts = S.save_picture("%s_%s" % (stem, kind), mesh.enc(im))
                files[name] = dict(facts, kind=kind[0])
                row["textures"][slot] = name
        row["class"] = cls or row["class"]
        row["cutoff"] = (row["cutoff"] or .25) if row["class"] == "masked" else None
        e["size"] = size or e["size"]
    return row, files


def main():
    scans, entries, _ = S.load_index()
    table, wanted, notes, shared, laid = collect(scans, entries)
    world = {}
    for path in (BURNT, *SWAP):
        for key, e in entries.items():
            if path in e["paths"] and e.get("record"):
                wanted[key] = e
                world["/Game/SharedMats/" + e["asset"]] = key
                if "l01_a" in e["maps"]:
                    world["/Game/L01Materials/L01Stone/L01Stone/Materials/M_" + plain(path)] = key
    own = {}
    for key, e in wanted.items():
        known = shared["assets"].get(e["asset"], {})
        if not known.get("look") or e["primary"] in (BURNT, BREAK, CAGE) or e["primary"] in SWAP:
            own[key] = e
    # The library's own steps, pointed at this folder and these materials.
    S.PRIVATE, S.META, S.TEX, S.LOOK = OUT, OUT / "Meta", OUT / "SharedTex", OUT / "SharedLook"
    S.load_index = lambda: (scans, own, {})
    S.shared_order = lambda rows: list(rows.items())
    S.export_material = export_material
    look_maps.SKIP = re.compile("^$")
    S.TEX.mkdir(parents=True, exist_ok=True)
    (OUT / "Meta/look.json").unlink(missing_ok=True)
    (OUT / "Meta/materials.json").unlink(missing_ok=True)
    S.materials()
    S.look()
    made = json.loads((OUT / "Meta/materials.json").read_text())["assets"]
    looks = json.loads((OUT / "Meta/look.json").read_text())
    rows, lost = [], {}
    for key, e in wanted.items():
        mine = key in own
        row = made.get(e["asset"]) if mine else shared["assets"][e["asset"]]
        spec = looks.get(e["asset"]) if mine else row["look"]
        if not row or not spec or row["class"] not in ("opaque", "masked") or "E" in row["textures"]:
            lost[key] = "świeci" if row and "E" in row["textures"] else row["class"] if row else "brak tekstury"
            continue
        rows.append(dict({k: spec[k] for k in ("kind", "size", "angle", "metal", "gain", "depth", "ao", "wet", "detail",
                                               "detail_normal", "detail_tone", "tile", "detail_scale")},
                         name=e["asset"], source=e["primary"], own=mine, colour=row["textures"]["D"],
                         mask=spec["mask"], relief=spec["relief"], tint=row["tint"],
                         cutoff=row["cutoff"] if row["class"] == "masked" else None, soft=spec.get("soft", False)))
    good = {key: e["asset"] for key, e in wanted.items() if key not in lost}
    for path, key in table.items():
        if key in lost:
            notes["pominięte"].append("%s (%s)" % (path, lost[key]))
    # Grain and parallax are in cm, so a texture laid much larger or smaller than
    # the usual 4 texels per unit needs an instance that knows it.
    names, by_name, turned = {p: good[k] for p, k in table.items() if k in good}, {r["name"]: r for r in rows}, 0
    for path, asset in names.items():
        row = by_name[asset]
        if path not in laid or row["detail_scale"]:
            continue
        steps = [int(round(2 * math.log2(max(real, 1.) / usual))) for real, usual in zip(middle(laid[path]), row["size"])]
        if max(map(abs, steps)) < 2:
            continue
        name = asset + "_x" + "_".join(str(n).replace("-", "m") for n in steps)
        by_name.setdefault(name, dict(row, name=name, size=[usual * 2 ** (n / 2) for n, usual in zip(steps, row["size"])]))
        names[path] = name
        turned += 1
    rows = list(by_name.values())
    lifted = 0
    for r in rows:
        file = r["colour"] + ".png"
        with Image.open(S.TEX / file if (S.TEX / file).is_file() and r["own"] else PRIVATE / "SharedTex" / file) as im:
            r["texels"] = im.width * im.height
        lift = lit_gain(im.filename, r)
        lifted += lift > 1.05
        r["gain"] *= lift
        if lift > 1.05 and r["metal"]:
            r["metal"] *= .6        # metal has no diffuse light of its own
    (OUT / "spec.json").write_text(json.dumps(dict(materials=sorted(rows, key=lambda r: r["name"])), indent=1))
    # "left" tells the game which misses are meant; the rest is logged there.
    (OUT / "table.json").write_text(json.dumps(dict(
        objects=dict(sorted(names.items())),
        world={p: good[k] for p, k in sorted(world.items()) if k in good},
        left=sorted("/Game/" + n.split(" ")[0].removeprefix("/Game/") for n in notes["pominięte"])), indent=1))
    lines = ["%s (%d)\n  %s" % (k, len(v), "\n  ".join(sorted(v))) for k, v in notes.items()]
    kinds = collections.defaultdict(list)
    for r in rows:
        kinds[r["kind"]].append(r["source"].rsplit("/", 1)[-1])
    lines += ["%s (%d) %s" % (k, len(v), " ".join(sorted(v))) for k, v in kinds.items()]
    (OUT / "raport.txt").write_text("\n".join(lines) + "\n")
    print("Inny rozmiar tekstury niż zwykle: %d z %d" % (turned, len(names)))
    print("Rozjaśnione ciemne materiały: %d" % lifted)
    print("ObjLook materiały=%d (własne tekstury %d) podmiany=%d świat=%d %s" % (
        len(rows), sum(r["own"] for r in rows), sum(k in good for k in table.values()), len(world),
        {k: len(v) for k, v in notes.items()}), flush=True)


if __name__ == "__main__":
    main()
