"""Shared library of the materials and models used on two or more campaign maps.

  bash Tools/shared_lib.sh [scan|materials|look|models|sheet|report|leaves ...]

Format of the manifest: Runs/mapy-wspolne/MANIFEST.md. Reads RB_HOST only,
writes Private/Shared{Meta,Tex,Look,Props}. Resumable: a map already scanned,
a material already exported and a model batch with the same content are
skipped (scan --force rereads the maps). Uses mesh.py, model.py, actors.py and
map_look_mats.py by import; none of them is changed.
"""
from __future__ import annotations

import collections
import hashlib
import io
import json
import os
import re
import shutil
import struct
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("RB_MAP", "l01_a")
import mesh  # noqa: E402
import model  # noqa: E402
import actors  # noqa: E402
import codec  # noqa: E402
import map_look_mats as look_maps  # noqa: E402
import l00_look_mats as look_base  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
PRIVATE = ROOT / "Private"
META, TEX, LOOK, PROPS = (PRIVATE / ("Shared" + n) for n in ("Meta", "Tex", "Look", "Props"))
GAME = Path(os.environ["RB_HOST"]).expanduser().resolve() / "game"
MIN_FREE = 300 * 10 ** 9
BATCH_BYTES = 120 * 10 ** 6
SIZE_CAP = 2048
SIDES = ("rt", "lf", "bk", "ft", "up", "dn")


def check_disk():
    free = shutil.disk_usage(PRIVATE).free
    if free < MIN_FREE:
        raise SystemExit("Za mało miejsca: %.0f GB wolne" % (free / 1e9))


def sha(*parts):
    h = hashlib.sha1()
    for p in parts:
        h.update(p if isinstance(p, bytes) else str(p).encode())
        h.update(b"\0")
    return h.hexdigest()


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(path.name + ".part")
    part.write_text(json.dumps(data, ensure_ascii=False, indent=1))
    os.replace(part, path)


# --- game files ---------------------------------------------------------

def search_folders():
    text = re.sub(r"//[^\n]*", "", (GAME / "mm/gameinfo.txt").read_text("latin1"))
    paths = re.search(r'(?i)"?SearchPaths"?\s*\{([^{}]*)\}', text)
    found = [x.replace("\\", "/").replace("|gameinfo_path|", "mm/")
             for x in re.findall(r'(?im)^\s*"?Game"?[ \t]+"?([^"\s]+)', paths[1])]
    return list(dict.fromkeys(found))


def map_names():
    return sorted(p.stem.lower() for p in (GAME / "ashen_campaign/maps").glob("*.bsp"))


def find_file(rel):
    for folder in search_folders():
        p = GAME / folder / rel
        if p.is_file():
            return p
    return None


_model_get = model.get


def _loose_model_get(key):
    """Unpacked models of the mod folders win over the VPK, as in Source."""
    p = find_file(key[3:] if key.startswith("mm/") else key)
    return p.read_bytes() if p else _model_get(key)


model.get = _loose_model_get


def use_map(name):
    """Point mesh.py at the active BSP of one map and drop what depended on it."""
    path = find_file("maps/%s.bsp" % name)
    if mesh.__dict__.get("_shared_map") != name:
        mesh.b = model.b = path.read_bytes()
        mesh._pakcache = (None, {})
        mesh._readmatcache, mesh._problems = {}, {}
        mesh._vmtcache, mesh._paircache, mesh._vtfcache = {}, {}, {}
        mesh._shared_map = name
    return path


# --- materials ----------------------------------------------------------

_hashes = {}


def texture_info(path):
    """(sha1, width, height, frames, from the map package) of a VTF, or None."""
    path = mesh._cleanpath(path if isinstance(path, str) else None)
    if not path:
        return None
    packed = ("materials/%s.vtf" % path) in mesh._pak()
    if not packed and path in _hashes:
        return _hashes[path]
    raw = mesh._material_file(path + ".vtf")
    found = None
    if raw is not None and raw[:4] == b"VTF\0":
        w, h = struct.unpack_from("<HH", raw, 16)
        frames = max(1, struct.unpack_from("<H", raw, 24)[0])
        found = (sha(raw), w, h, frames, packed)
    if not packed:
        _hashes[path] = found
    return found


def shader_of(name, depth=0):
    raw = mesh._material_file(name + ".vmt") if depth < 8 else None
    if raw is None:
        return None
    shader, params = mesh._parse_vmt(raw.decode("latin1"))
    if shader == "patch":
        include = mesh._cleanpath(params.get("include")) if isinstance(params.get("include"), str) else None
        return shader_of(include, depth + 1) if include else None
    return shader


def number(value, default=0.):
    try:
        return float(str(value).strip().strip("[]{}").split()[0])
    except (ValueError, IndexError):
        return default


def triple(value):
    v = [float(x) for x in re.findall(r"[-0-9.]+", str(value or ""))]
    return v if len(v) == 3 and max(v) <= 2 else [1., 1., 1.]


def classify_material(shader, params):
    shader = shader or ""
    on = lambda key: mesh._switch(params, key)
    if "water" in shader:
        return "water"
    if "refract" in shader:
        return "refract"
    if shader.startswith("sky"):
        return "sky"
    if shader == "cable":
        return "cable"
    if "sprite" in shader:
        return "sprite"
    if shader in ("decalmodulate", "modulate") or on("$decal"):
        return "decal"
    if on("$additive"):
        return "additive"
    if shader.startswith("eye"):
        return "eyes"
    if shader.startswith("unlit"):
        return "unlit"
    if on("$translucent"):
        return "translucent"
    if on("$alphatest"):
        return "masked"
    if "$basetexture2" in params:
        return "blend"
    return "opaque"


RECIPES = dict(
    water="Water: brak albedo; normalna N (animowana), $fogcolor/$fogstart/$fogend, $reflectamount/$refractamount; "
          "materiał wody jak Tools/l01_water.py",
    refract="Refract: tylko zniekształcenie, N + $refractamount; w UE translucent z refrakcją",
    sky="Sky: 6 ścian LDR; kubemapa nieba jak Tools/sky_export.py",
    cable="Cable: tekstura D na pasku liny (Tools/l01_ropes.py)",
    sprite="Sprite: billboard unlit, additive/translucent wg parametrów",
    decal="Decal: rzutowanie; DecalModulate = mnożenie (2×D), inaczej alfa; rozmiar = tekstura × $decalscale",
    additive="Additive: unlit, blend additive, D",
    unlit="Unlit: emissive = D, alfa wg $translucent/$alphatest",
    translucent="Translucent: D z alfą; na siatkach Nanite maska z progiem 0.25 (jak mesh.py), inaczej blend translucent",
    eyes="Eyes: D twardówka, $iris osobno; w UE na razie zwykły materiał",
    blend="WorldVertexTransition: D/N i D2/N2 mieszane alfą koloru wierzchołka",
)
# Proxies that move or swap a texture; the rest only change numbers.
MOVING = ("animatedtexture", "texturescroll", "texturetransform", "sine", "linearramp", "gaussiannoise",
          "playerproximity", "waterlod")
IGNORED = ("$envmap", "$reflecttexture", "$refracttexture", "%keywords", "%tooltexture")


def describe(raw_name):
    """A material as this map sees it: (path, content hash, record) or (path, None, reason)."""
    raw = mesh._cleanpath(raw_name)
    if not raw:
        return raw_name.lower(), None, "pusta nazwa"
    path = mesh.original_name(raw)
    params, source = None, path
    for source in dict.fromkeys((path, raw)):
        params = mesh._vmt_params(source)
        if params is not None:
            break
    ash = Path(path).name
    modded = None
    if ash in mesh._ASHENR1 and ash not in mesh._VMTFIRST and find_file("materials/ashenr1/%s.vtf" % ash):
        modded = ash
    if params is None and not modded:
        return path, None, "brak pliku VMT"
    params = dict(params or {})
    shader = shader_of(source) or "lightmappedgeneric"
    cls = classify_material(shader, params)
    default = None if cls in ("water", "refract") else path
    wanted = dict(D=params.get("$refracttinttexture") if cls == "refract" else params.get("$basetexture", default),
                  # On water and glass $bumpmap is often the old du/dv map.
                  N=(params.get("$normalmap") or params.get("$bumpmap")) if cls in ("water", "refract")
                  else params.get("$bumpmap") or params.get("$normalmap"),
                  D2=params.get("$basetexture2"), N2=params.get("$bumpmap2"),
                  detail=params.get("$detail"))
    if modded:
        wanted.update(D="ashenr1/" + modded, N="ashenr1/%s_n" % modded)
    textures, frames = {}, 1
    for key, value in wanted.items():
        info = texture_info(value)
        if info:
            textures[key] = dict(path=mesh._cleanpath(value), sha=info[0], size=list(info[1:3]))
            frames = max(frames, info[3])
    if "D" not in textures and "N" not in textures:
        return path, None, "brak tekstury (%s, shader %s)" % (mesh._cleanpath(str(wanted["D"])), shader)
    if cls not in ("water", "refract") and "D" not in textures:
        return path, None, "brak tekstury bazowej " + str(wanted["D"])
    proxies = params.pop("proxies", None)
    animated = []
    if isinstance(proxies, dict):
        for kind, values in proxies.items():
            if kind in MOVING and kind != "waterlod":
                values = values if isinstance(values, dict) else {}
                animated.append([kind, str(values.get("animatedtexturevar") or values.get("texturescrollvar")
                                           or values.get("resultvar") or ""),
                                 number(values.get("animatedtextureframerate") or
                                        values.get("texturescrollrate")), frames])
    used = {k: v for k, v in params.items()
            if k not in IGNORED and k not in ("$basetexture", "$bumpmap", "$normalmap", "$basetexture2",
                                              "$bumpmap2", "$detail")}
    content = sha(shader, json.dumps(used, sort_keys=True), "$envmap" in params,
                  json.dumps(proxies, sort_keys=True), *sorted("%s=%s" % (k, v["sha"]) for k, v in textures.items()))
    packed = any(("materials/%s" % n) in mesh._pak() for n in
                 [path + ".vmt"] + [t["path"] + ".vtf" for t in textures.values()])
    record = dict(source=raw, shader=shader, cls=cls, textures=textures, animated=animated or None,
                  proxies={k: v for k, v in (proxies or {}).items() if isinstance(v, dict)},
                  modded=modded, packed=packed,
                  params={k: v for k, v in used.items() if isinstance(v, str)})
    return path, content, record


# --- scan ---------------------------------------------------------------

def entity_lump(name):
    """Entities of a map; maps/<map>_l_0.lmp replaces lump 0, as in Source."""
    override = find_file("maps/%s_l_0.lmp" % name)
    text = None
    if override:
        raw = override.read_bytes()
        offset, _, _, length, _ = struct.unpack_from("<5i", raw)
        text = raw[offset:offset + length]
    if text is None:
        text = mesh.lump(0)
    return [{k.lower(): v for k, v in re.findall(r'"([^"]*)"\s*"([^"]*)"', block)}
            for block in re.findall(r"\{[^{}]*\}", text.decode("latin1"))]


def world_materials():
    """{raw name: [area in units², faces, median cm per repeat u, v]} of lump 7 and overlays."""
    table = mesh.lump(43)
    names = [table[i:table.index(b"\0", i)].decode("latin1").lower() for i, in mesh.items(44, "i")]
    tex = [(names[i], w, h) for i, w, h in mesh.items(2, "12xiii8x")]
    infos = mesh.items(6, "8f56xii")
    found = {}
    for row in mesh.items(7, "HBxihhh2x4xif28x"):
        _, _, _, num, tid, _, _, area = row
        if tid < 0:
            continue
        *vec, flags, j = infos[tid]
        name, w, h = tex[j]
        if flags & (0x80 | 4 | 2) or num < 3 or name.startswith("tools/"):
            continue
        u, v = np.linalg.norm(vec[0:3]), np.linalg.norm(vec[4:7])
        found.setdefault(name, []).append(
            (area, w / u * 2.54 if u > 1e-6 else 300., h / v * 2.54 if v > 1e-6 else 300.))
    out = {}
    for name, rows in found.items():
        a = np.array(rows)
        a[:, 0] = np.maximum(a[:, 0], 1e-3)

        def middle(column):
            order = np.argsort(a[:, column])
            total = np.cumsum(a[order, 0])
            return float(a[order, column][np.searchsorted(total, total[-1] / 2)])
        out[name] = [float(a[:, 0].sum()), len(rows), middle(1), middle(2)]
    raw = mesh.lump(45)
    for at in range(0, len(raw) - 351, 352):
        tid = struct.unpack_from("<h", raw, at + 4)[0]
        if 0 <= tid < len(infos):
            out.setdefault(tex[infos[tid][-1]][0], [0., 0, 0., 0.])
    return out


def static_names():
    """[(model path, instances)] of the prop_static entries of game lump 35."""
    g = mesh.lump(35)
    if not g:
        return []
    # This engine writes 20 bytes per game lump entry (one extra leading int),
    # as model.props and map_grass.dprp read it.
    for i in range(struct.unpack_from("<i", g)[0]):
        _, ident, _, version, offset, length = struct.unpack_from("<I4sHHii", g, 4 + 20 * i)
        if ident != b"prps":
            continue
        if version != 6:
            raise ValueError("Nieobsługiwana wersja prps: %d" % version)
        data = mesh.b[offset:offset + length]
        count = struct.unpack_from("<i", data)[0]
        names = [data[4 + 128 * k:132 + 128 * k].split(b"\0")[0].decode("latin1") for k in range(count)]
        at = 4 + 128 * count
        at += 4 + 2 * struct.unpack_from("<i", data, at)[0]
        instances = struct.unpack_from("<i", data, at)[0]
        if len(data) - at - 4 != 136 * instances:
            raise ValueError("Nieobsługiwany rekord prps")
        used = collections.Counter(struct.unpack_from("<H", data, at + 4 + 136 * k + 24)[0]
                                   for k in range(instances))
        return [(game_path(names[k]), n) for k, n in used.items()]
    raise ValueError("Lump 35 bez wpisu prps")


def model_header(path):
    """Material candidates and the facts the library records about an MDL."""
    m = model.get("mm/" + path)
    I, st = model.I, model.st
    if m[:4] != b"IDST":
        raise ValueError("to nie jest MDL")
    names = [st(m, k + I(m, k)).lower().replace("\\", "/")
             for k in range(I(m, 208), I(m, 208) + I(m, 204) * 64, 64)]
    dirs = [st(m, I(m, I(m, 216) + i * 4)).lower().replace("\\", "/").strip("/") for i in range(I(m, 212))]
    return m, names, dirs, dict(sequences=I(m, 188), bones=I(m, 156), bodyparts=I(m, 232), skins=I(m, 224),
                                version=I(m, 4))


def game_path(value):
    return re.sub(r"^(\./|/)+", "", re.sub("/+", "/", value.lower().replace("\\", "/")))


def scan_map(name):
    use_map(name)
    entities = entity_lump(name)
    materials, models = {}, {}

    def material(raw, use, row=None):
        raw = mesh._cleanpath(raw)
        if not raw or raw.startswith("tools/"):
            return None
        path, content, record = describe(raw)
        key = content or "missing:" + path
        entry = materials.setdefault(key, dict(path=path, content=content, uses=[], paths=[]))
        if content:
            entry.setdefault("record", record)
        else:
            entry["reason"] = record
        if use not in entry["uses"]:
            entry["uses"].append(use)
        if path not in entry["paths"]:
            entry["paths"].append(path)
        if row:
            entry["area"] = entry.get("area", 0) + row[0]
            if row[2] > 0:
                entry["size"] = [row[2], row[3]]
        return key

    for raw, row in world_materials().items():
        material(raw, "world", row)
    wanted = collections.defaultdict(lambda: dict(static=0, entity=0))
    for path, count in static_names():
        wanted[path]["static"] += count
    for e in entities:
        cls = e.get("classname", "").lower()
        value = game_path(e.get("model", ""))
        if value.endswith(".mdl"):
            wanted[value]["entity"] += 1
        elif value.endswith((".vmt", ".spr")) and ("sprite" in cls or "glow" in cls):
            material(value[:-4], "sprite")
        for key in ("gibmodel", "shootmodel"):
            if e.get(key, "").lower().endswith(".mdl"):
                wanted[game_path(e[key])]["entity"] += 1
        if cls == "infodecal" and e.get("texture"):
            material(e["texture"], "decal")
        for key in ("ropematerial", "smokematerial", "detailmaterial", "texture"):
            if key in e and (key != "texture" or cls in ("env_beam", "env_laser")):
                value = e[key].lower()
                material(value[:-4] if value.endswith((".vmt", ".spr")) else value,
                         dict(ropematerial="cable", smokematerial="smoke", detailmaterial="detail").get(key, "beam"))
        if cls == "worldspawn" and e.get("skyname"):
            for side in SIDES:
                material("skybox/%s%s" % (e["skyname"], side), "sky")
    for path, counts in wanted.items():
        if path.startswith("models/npc/"):
            continue
        try:
            m, names, dirs, info = model_header(path)
        except Exception as error:
            models["missing:" + path] = dict(path=path, content=None, reason="brak MDL w grze: %s" % error,
                                             **counts)
            continue
        slots = {}
        for label in names:
            for d in dirs:
                full = d + "/" + label if d else label
                if mesh._vmt_params(mesh._cleanpath(full)) is not None:
                    slots[label] = material(full, "prop")
                    break
            else:
                slots[label] = None
        # The MDL bytes carry their own name, so copies of one mesh under two
        # paths are told apart by geometry, rig sizes and materials only.
        shape = [json.dumps(info, sort_keys=True), json.dumps([slots.get(n) for n in names])]
        try:
            _, bones, vertices, parts, _ = model.data(path)
            shape += [vertices[:, 4:12].tobytes(), json.dumps([n for n, _ in bones])]
            for label, faces in parts:
                shape += [str(slots.get(label)), np.asarray(faces, "<i4").tobytes()]
            size = vertices.nbytes
        except Exception:
            shape.append(path)   # no geometry: the export reports why
            size = 0
        content = sha(*shape)
        entry = models.setdefault(content, dict(path=path, content=content, slots=slots, info=info,
                                                bytes=size, static=0, entity=0, paths=[]))
        entry["paths"].append(path)
        entry["static"] += counts["static"]
        entry["entity"] += counts["entity"]
    return dict(map=name, bsp=str(find_file("maps/%s.bsp" % name).relative_to(GAME)),
                materials=materials, models=models)


def scan(force=False):
    for name in map_names():
        out = META / "scan" / (name + ".json")
        if out.is_file() and not force:
            continue
        found = scan_map(name)
        write_json(out, found)
        print("scan %-7s materiały=%d modele=%d (%s)" % (
            name, len(found["materials"]), len(found["models"]), found["bsp"]), flush=True)
    index()


def slug(text):
    return re.sub("[^A-Za-z0-9]+", "_", text).strip("_").lower()


def merge(scans, kind):
    """{content key: asset data} over all maps."""
    out = {}
    for name, found in scans.items():
        for key, row in found[kind].items():
            entry = out.setdefault(key, dict(content=row["content"], maps=set(), paths={}, uses=set(),
                                             area=0., static=0, entity=0))
            entry["maps"].add(name)
            for path in row.get("paths", [row["path"]]):
                entry["paths"].setdefault(path, set()).add(name)
            entry["uses"].update(row.get("uses", []))
            entry["area"] += row.get("area", 0.)
            entry["static"] += row.get("static", 0)
            entry["entity"] += row.get("entity", 0)
            if row.get("record"):
                # Prefer the map where it covers the most area as the one to export from.
                if "record" not in entry or row.get("area", 0) > entry["from_area"]:
                    entry.update(record=row["record"], rep=name, from_area=row.get("area", 0))
                entry.setdefault("size", row.get("size"))
                entry["size"] = entry["size"] or row.get("size")
            if row.get("info"):
                entry.setdefault("rep", name)
                entry.update(info=row["info"], slots=row["slots"], bytes=row["bytes"])
            if row.get("reason"):
                entry["reason"] = row["reason"]
    return out


def frozen_names():
    path = META / "names.json"
    return json.loads(path.read_text()) if path.is_file() else {}


def name_assets(entries, prefix):
    """Stable asset names: the path, plus the content hash for other variants.
    Names already given (names.json) never change."""
    by_path = collections.defaultdict(list)
    for key, e in entries.items():
        e["primary"] = min(e["paths"], key=lambda p: (-len(e["paths"][p]), p))
        by_path[e["primary"]].append(key)
    for path, keys in by_path.items():
        stem = path[7:-4] if path.startswith("models/") else path
        keys.sort(key=lambda k: (entries[k].get("record", {}).get("packed", False), -len(entries[k]["maps"]), k))
        for i, key in enumerate(keys):
            name = prefix + slug(stem)[-90:]
            if i:
                name += "_h" + key[-6:] if key.startswith("missing:") else "_h" + key[:6]
            entries[key]["asset"] = name
    old = frozen_names()
    taken = set(old.values())
    for key, e in entries.items():
        if key in old:
            e["asset"] = old[key]
    # Long paths cut to the same tail, or a name an earlier run gave away.
    seen = collections.Counter(e["asset"] for k, e in entries.items() if k not in old)
    for key, e in entries.items():
        if key not in old and (seen[e["asset"]] > 1 or e["asset"] in taken):
            e["asset"] += "_h" + sha(key)[:6]


def load_index():
    scans = {p.stem: json.loads(p.read_text()) for p in sorted((META / "scan").glob("*.json"))}
    materials, models = merge(scans, "materials"), merge(scans, "models")
    name_assets(materials, "MI_")
    name_assets(models, "SM_")
    return scans, materials, models


def index():
    scans, materials, models = load_index()
    write_json(META / "names.json", dict(frozen_names(), **{
        k: e["asset"] for t in (materials, models) for k, e in t.items()}))
    shared = lambda t: sum(len(e["maps"]) >= 2 for e in t.values())
    print("mapy=%d materiały=%d (wspólne %d) modele=%d (wspólne %d)" % (
        len(scans), len(materials), shared(materials), len(models), shared(models)))


def shared_order(entries):
    rows = [(k, e) for k, e in entries.items() if len(e["maps"]) >= 2]
    return sorted(rows, key=lambda r: (-len(r[1]["maps"]), -r[1]["area"], r[1]["asset"]))


# --- textures and materials --------------------------------------------

class Capture:
    """Stands in for glb.File so mesh.bake hands over its three pictures."""

    def __init__(self):
        self.j = dict(materials=[])

    def material(self, name, albedo, normal=None, orm=None, color=(1, 1, 1, 1), metal=0):
        self.j["materials"].append({})
        self.pictures = albedo, normal, orm
        return 0


_pictures = None


def save_picture(name, data):
    """(name, facts); the same PNG bytes keep the name they got first."""
    global _pictures
    if _pictures is None:
        _pictures = {(p.stem.rsplit("_", 1)[-1], sha(p.read_bytes())): p.stem for p in TEX.glob("*.png")}
    name = _pictures.setdefault((name.rsplit("_", 1)[-1].replace("E", "D"), sha(data)), name)
    path = TEX / (name + ".png")
    if not path.is_file():
        TEX.mkdir(parents=True, exist_ok=True)
        part = path.with_suffix(".part")
        part.write_bytes(data)
        os.replace(part, path)
    size = struct.unpack_from(">2I", path.read_bytes()[:24], 16)
    return name, dict(file="SharedTex/" + path.name, size=list(size))


_stems = {}


def texture_name(info, kind):
    """One name per content: identical pictures under two paths are one asset."""
    stem = _stems.get(info["sha"]) or slug(Path(info["path"]).name)
    return "T_%s_%s_%s" % (stem[-50:], info["sha"][:8], kind)


def plain(path, cap=SIZE_CAP):
    image, why = mesh._tex(path)
    if image is None:
        raise ValueError(why)
    image = image.copy()
    image.thumbnail((cap, cap), Image.Resampling.LANCZOS)
    return image


def frame_image(raw, k):
    """Frame k of the largest mip (codec.decode gives frame 0 only)."""
    w, h, fmt, _ = codec.info(raw)
    frames = max(1, struct.unpack_from("<H", raw, 24)[0])
    size = codec._size(w, h, fmt)
    data = raw[len(raw) - size * (frames - k):][:size]
    if fmt in codec._BLOCK:
        return Image.frombytes("RGBA", (w, h), data, "bcn", (codec._BLOCK[fmt][1],))
    _, mode, order = codec._RAW[fmt]
    return Image.frombytes(mode, (w, h), data, "raw", order).convert("RGBA")


def flipbook(path, normal):
    """All frames of a VTF in one power-of-two atlas of at most 4096 px."""
    raw = mesh._material_file(path + ".vtf")
    w, h = struct.unpack_from("<HH", raw, 16)
    frames = max(1, struct.unpack_from("<H", raw, 24)[0])
    cols = 1
    while cols * cols < frames:
        cols *= 2
    rows = cols
    while rows // 2 * cols >= frames:
        rows //= 2
    cw, ch = min(w, 4096 // cols), min(h, 4096 // rows)
    atlas = Image.new("RGBA", (cols * cw, rows * ch))
    for k in range(frames):
        atlas.paste(frame_image(raw, k).resize((cw, ch), Image.Resampling.LANCZOS), (k % cols * cw, k // cols * ch))
    if normal:
        r, g, b = atlas.convert("RGB").split()
        atlas = Image.merge("RGB", (r, g.point(lambda v: 255 - v), b))
    return atlas, dict(cols=cols, rows=rows, frames=frames)


def motion(record, row):
    """scroll (UV per second) and pulse (a Sine proxy) from the VMT proxies."""
    for kind, values in record.get("proxies", {}).items():
        if kind == "texturescroll":
            rate = number(values.get("texturescrollrate"))
            angle = np.radians(number(values.get("texturescrollangle")))
            row["scroll"] = [round(float(rate * np.cos(angle)), 4), round(float(rate * np.sin(angle)), 4),
                             str(values.get("texturescrollvar", "")).lower()]
        elif kind == "sine":
            row["pulse"] = dict(var=str(values.get("resultvar", "")).lower(),
                                min=number(values.get("sinemin"), 0.), max=number(values.get("sinemax"), 1.),
                                period=number(values.get("sineperiod"), 1.) or 1.)


def export_material(e):
    record = e["record"]
    cls, textures = record["cls"], record["textures"]
    params = record["params"]
    row = dict(type="material", recipe=RECIPES.get(cls), cutoff=None, roughness=.88, metallic=0.,
               tint=triple(params.get("$color2") or params.get("$color")),
               animated=record["animated"], textures={}, look=None, params=params, shader=record["shader"])
    row["class"] = cls
    files = {}

    def put(slot, info, kind, data):
        name, facts = save_picture(texture_name(info, kind), data)
        files[name] = dict(facts, kind=kind[0])
        row["textures"][slot] = name

    if cls in ("opaque", "masked", "translucent", "blend", "eyes"):
        pair = mesh._exact(record["source"]) if record["modded"] else mesh.vmt_pair(record["source"])
        if not pair:
            # The loader could not follow the VMT; the textures found by the scan.
            pair = [plain(textures["D"]["path"]).copy(), plain(textures["N"]["path"]) if "N" in textures else None]
            pair[0].info.update(ashen_alpha=None, ashen_surface=None, ashen_blend=None)
        sets = [("", pair)]
        if "D2" in textures and pair[0].info.get("ashen_blend"):
            second, why = mesh.blend_pair(pair)
            if second:
                sets.append(("2", second))
            else:
                row["recipe"] = "druga tekstura terenu: " + str(why)
        for suffix, one in sets:
            capture = Capture()
            mesh.bake(capture, e["asset"], *one, n=SIZE_CAP, exact=True)
            albedo, normal, orm = capture.pictures
            cutoff = one[0].info.get("ashen_alpha")
            put("D" + suffix, textures["D" + suffix], "DA" if cutoff is not None else "D", albedo)
            if one[1] is not None:
                put("N" + suffix, textures.get("N" + suffix) or textures["D" + suffix], "N", normal)
            if not suffix:
                values = Image.open(io.BytesIO(orm)).convert("RGB").getpixel((0, 0))
                row.update(cutoff=cutoff, roughness=round(values[1] / 255, 3), metallic=round(values[2] / 255, 3))
        if mesh._switch(params, "$selfillum"):
            rgba = pair[0].convert("RGBA")
            glow = Image.new("RGB", rgba.size, (0, 0, 0))
            glow.paste(rgba.convert("RGB"), mask=rgba.getchannel("A"))
            glow.thumbnail((SIZE_CAP, SIZE_CAP))
            put("E", textures["D"], "E", mesh.enc(glow))
    else:
        if "D" in textures:
            picture = plain(textures["D"]["path"])
            put("D", textures["D"], "DA", mesh.enc(picture))
            opaque = picture.convert("RGBA").getchannel("A").getextrema()[0] > 250
            row["blend"] = "additive" if mesh._switch(params, "$additive") or cls == "sprite" and opaque \
                else "translucent"
        if "N" in textures:
            r, g, b = plain(textures["N"]["path"]).convert("RGB").split()
            put("N", textures["N"], "N", mesh.enc(Image.merge("RGB", (r, g.point(lambda v: 255 - v), b))))
        # Cables mark their holes with either key.
        if mesh._switch(params, "$alphatest") or cls == "cable" and mesh._switch(params, "$translucent"):
            row["cutoff"] = .5
    motion(record, row)
    for kind, var, fps, frames in record["animated"] or []:
        if kind != "animatedtexture" or frames < 2:
            continue
        var = var.lower()
        slot = "D" if var == "$basetexture" else "N" if var in ("$bumpmap", "$normalmap") else None
        if slot is None and var in ("$dudvmap", ""):
            slot = "N"
        if slot not in row["textures"] or slot not in textures:
            continue
        # The VTF with the frames: the du/dv map of a refraction has none we read.
        if textures[slot]["path"] is None:
            continue
        atlas, grid = flipbook(textures[slot]["path"], slot == "N")
        if grid["frames"] < 2:
            continue
        put(slot, dict(textures[slot], sha=sha(textures[slot]["sha"], "atlas")),
            "N" if slot == "N" else "DA", mesh.enc(atlas))
        row.setdefault("flipbook", {})[slot] = dict(grid, fps=fps or 15.)
    return row, files


def materials():
    check_disk()
    _, entries, _ = load_index()
    rows = shared_order(entries)
    for _, e in rows:
        for info in e.get("record", {}).get("textures", {}).values():
            stem = slug(Path(info["path"]).name)
            _stems[info["sha"]] = min(stem, _stems.get(info["sha"], stem))
    state = META / "materials.json"
    done = json.loads(state.read_text()) if state.is_file() else dict(assets={}, textures={}, missing={})
    todo = [(k, e) for k, e in rows if e["content"] and done["assets"].get(e["asset"], {}).get("content") != k]
    # Most maps first, but one BSP is read once per group.
    todo.sort(key=lambda r: (-(len(r[1]["maps"]) // 4), r[1]["rep"], -len(r[1]["maps"])))
    for i, (key, e) in enumerate(todo):
        use_map(e["rep"])
        try:
            row, files = export_material(e)
        except Exception as error:
            done["missing"][e["asset"]] = str(error) or type(error).__name__
            continue
        row["content"] = key
        done["assets"][e["asset"]] = row
        done["textures"].update(files)
        done["missing"].pop(e["asset"], None)
        if i % 100 == 99:
            check_disk()
            mesh._vmtcache, mesh._paircache, mesh._vtfcache = {}, {}, {}
            write_json(state, done)
            print("materiały %d/%d" % (i + 1, len(todo)), flush=True)
        elif len(mesh._vtfcache) > 60:
            mesh._vmtcache, mesh._paircache, mesh._vtfcache = {}, {}, {}
    write_json(state, done)
    print("materiały gotowe=%d braki=%d tekstury=%d" % (len(done["assets"]), len(done["missing"]),
                                                       len(done["textures"])), flush=True)


# --- Look masks ---------------------------------------------------------

LIT = ("opaque", "masked", "blend")


def look():
    """Masks and relief normals as map_look_mats.layer makes them."""
    check_disk()
    _, entries, _ = load_index()
    state = META / "materials.json"
    done = json.loads(state.read_text())
    out = LOOK / "textures"
    out.mkdir(parents=True, exist_ok=True)
    made = META / "look.json"
    looks = json.loads(made.read_text()) if made.is_file() else {}
    pictures = {}

    def keep(image, kind):
        data = mesh.enc(image)
        name = "T_look_%s_%s" % (sha(data)[:12], kind)
        path = out / (name + ".png")
        if not path.is_file():
            path.write_bytes(data)
        return name

    def open_tex(name):
        return Image.open(PRIVATE / done["textures"][name]["file"])

    count = 0
    for key, e in shared_order(entries):
        row = done["assets"].get(e["asset"])
        if not row or e["asset"] in looks or row["class"] not in LIT:
            continue
        short = e["asset"][3:]
        if look_maps.SKIP.search(e["primary"].replace("/", "_")) or "E" in row["textures"]:
            looks[e["asset"]] = None
            continue
        use_map(e["rep"])
        params = row["params"]
        layers = {}
        for suffix in ("", "2"):
            if "D" + suffix not in row["textures"]:
                continue
            diffuse = open_tex(row["textures"]["D" + suffix])
            diffuse.load()
            own = row["textures"].get("N" + suffix)
            normal = open_tex(own) if own else Image.new("RGB", (16, 16), (128, 128, 255))
            orm = np.zeros((16, 16, 3), np.uint8)
            orm[...] = (255, int(row["roughness"] * 255 + .5), int(row["metallic"] * 255 + .5))
            terrain = "_blend_" if suffix or row["class"] == "blend" else ""
            kind = look_maps.classify(slug(e["primary"]) + terrain, orm, normal)
            cls = look_maps.CLASSES[kind]
            relief, height, lum = look_maps.relieve(diffuse, normal, cls, cls["micro"] * (.5 if own else 1))
            packed = np.asarray(look_base.mask(diffuse, relief, orm, cls["mask"])).copy()
            cavity = packed[..., 0] / 255
            if not suffix and own and params.get("$envmap") and mesh._switch(params, "$normalmapalphaenvmapmask"):
                source, _ = mesh._tex(params.get("$bumpmap"))
                if source is not None:
                    gloss = np.asarray(source.convert("RGBA").getchannel("A").resize(
                        packed.shape[1::-1], Image.Resampling.BOX), float) / 255
                    envmap = float(np.mean(triple(params.get("$envmaptint"))))
                    packed[..., 1] = np.clip(packed[..., 1] - 110 * gloss * envmap, 70, 255)
            if suffix and kind == "earth":
                height = height * .5
            packed[..., 3] = np.asarray(Image.fromarray(np.uint8(height * 255 + .5)).resize(
                packed.shape[1::-1], Image.Resampling.BOX))
            gain = 1 / float((1 - .45 * cls["ao"] * cavity).mean())
            angle = look_maps.grain_angle(lum) if cls["detail"] == "wood" else 0.
            if angle is None:
                cls, angle = dict(cls, detail="stone", detail_normal=.25), 0.
            spec = dict(kind=kind, mask=keep(Image.fromarray(packed, "RGBA"), "M"), relief=keep(relief, "N"),
                        angle=angle, metal=.6 if kind == "metal" else 0., gain=gain, size=e.get("size") or [300, 300],
                        detail_scale=0.,
                        **{k: cls[k] for k in ("depth", "ao", "wet", "detail", "detail_normal",
                                               "detail_tone", "tile")})
            detail = mesh._cleanpath(params.get("$detail")) if params.get("$detail") else None
            if detail and not suffix:
                if detail not in pictures:
                    image, _ = mesh._tex(detail)
                    if image is None:
                        pictures[detail] = None
                    else:
                        name = "%s_%s" % (slug(Path(detail).name), sha(detail)[:4])
                        turned = image.transpose(Image.Transpose.ROTATE_90)
                        look_maps.picture_detail(image).save(LOOK / ("detail_%s.png" % name))
                        look_maps.picture_detail(turned).save(LOOK / ("detail_%s_turned.png" % name))
                        pictures[detail] = name, look_maps.grain_angle(
                            np.asarray(image.convert("L"), np.float32) / 255)
                if pictures[detail]:
                    name, along = pictures[detail]
                    mine = look_maps.grain_angle(lum)
                    across = along is not None and mine is not None and abs(np.cos(along - mine)) < .7
                    spec.update(detail=name + ("_turned" if across else ""),
                                detail_scale=number(params.get("$detailscale"), 4.) or 4.)
            layers[suffix] = spec
        result = layers.get("")
        if result:
            result["second"] = layers.get("2")
            if row["class"] == "masked":
                a = np.asarray(open_tex(row["textures"]["D"]).convert("RGBA"))
                seen = a[a[..., 3] > 64][:, :3]
                result["soft"] = bool(len(seen) and seen.mean() < 4)
        looks[e["asset"]] = result
        count += 1
        if count % 100 == 0:
            check_disk()
            write_json(made, looks)
            print("maski %d" % count, flush=True)
        if len(mesh._vtfcache) > 60:
            mesh._vmtcache, mesh._paircache, mesh._vtfcache = {}, {}, {}
    for kind in ("stone", "wood", "metal"):
        look_base.detail(kind).save(LOOK / ("detail_%s.png" % kind))
    look_base.macro().save(LOOK / "macro.png")
    write_json(made, looks)
    print("maski gotowe=%d pominięte=%d" % (sum(map(bool, looks.values())),
                                           sum(v is None for v in looks.values())), flush=True)


# --- models -------------------------------------------------------------

def write_glb(f, path):
    """glb.File.save renames a lone mesh after the file; asset names must stay."""
    f.bin.extend(b"\0" * (-len(f.bin) % 4))
    f.j["buffers"] = [dict(byteLength=len(f.bin))]
    for key in ("textures", "images"):
        if not f.j[key]:
            del f.j[key]
    j = json.dumps(f.j, separators=(",", ":")).encode()
    j += b" " * (-len(j) % 4)
    part = path.with_name(path.name + ".part")
    with part.open("wb") as stream:
        stream.write(struct.pack("<4sIII4s", b"glTF", 2, 28 + len(j) + len(f.bin), len(j), b"JSON"))
        stream.write(j)
        stream.write(struct.pack("<I4s", len(f.bin), b"BIN\0"))
        stream.write(f.bin)
    os.replace(part, path)


def models():
    check_disk()
    _, mats, entries = load_index()
    by_content = {k: e["asset"] for k, e in mats.items() if e["content"]}
    state = META / "models.json"
    old = json.loads(state.read_text()) if state.is_file() else dict(assets={}, missing={})
    done = dict(assets={}, missing={})
    rows = [(k, e) for k, e in shared_order(entries) if e["content"]]
    PROPS.mkdir(parents=True, exist_ok=True)
    # Fixed batches of the sorted list, so a second run can skip finished files.
    batches, batch, size = [], [], 0
    for key, e in rows:
        batch.append((key, e))
        size += e["bytes"]
        if size > BATCH_BYTES or len(batch) == 100:
            batches.append(batch)
            batch, size = [], 0
    if batch:
        batches.append(batch)
    for number_, batch in enumerate(batches):
        filename = "props_%03d.glb" % number_
        signature = sha(*(k + e["asset"] + json.dumps({n: by_content.get(c) for n, c in e["slots"].items()},
                                                      sort_keys=True) for k, e in batch))
        kept = {e["asset"]: old["assets"].get(e["asset"]) for _, e in batch}
        if (PROPS / filename).is_file() and all(
                (kept[e["asset"]] or {}).get("batch") == signature or e["asset"] in old["missing"]
                for _, e in batch):
            done["assets"].update({k: v for k, v in kept.items() if v})
            done["missing"].update({e["asset"]: old["missing"][e["asset"]] for _, e in batch
                                    if e["asset"] in old["missing"]})
            continue
        check_disk()
        f = actors.init()
        f.j["asset"]["generator"] = "Ashen Reborn shared props (local RB_HOST)"
        stubs = {}

        def stub(name):
            if name not in stubs:
                stubs[name] = len(f.j["materials"])
                f.j["materials"].append(dict(name=name, doubleSided=True, pbrMetallicRoughness=dict(
                    baseColorFactor=[.5, .5, .5, 1], metallicFactor=0, roughnessFactor=.9)))
            return stubs[name]

        for key, e in batch:
            use_map(e["rep"])
            try:
                _, _, vertices, parts, _ = model.data(e["primary"])
                if not parts:
                    raise ValueError("brak geometrii w pierwszym bodypart")
                xyz = mesh.gl(vertices[:, 4:7], (0, 0, 0))
                before = len(f.j["meshes"]), len(f.j["nodes"])
                actors.new(f, e["asset"])
                slots = []
                for label, faces in parts:
                    content = e["slots"].get(label)
                    name = by_content.get(content) or "MI_missing"
                    slots.append(name)
                    f.part(xyz, vertices[:, 10:12], faces, stub(name))
                if not f.j["meshes"][-1]["primitives"]:
                    del f.j["meshes"][before[0]:], f.j["nodes"][before[1]:], f.j["scenes"][0]["nodes"][before[1]:]
                    raise ValueError("tylko zdegenerowane trójkąty")
            except Exception as error:
                done["missing"][e["asset"]] = "eksport: %s %s" % (type(error).__name__, error)
                continue
            low, high = vertices[:, 4:7].min(0), vertices[:, 4:7].max(0)
            done["assets"][e["asset"]] = dict(
                type="model", glb="SharedProps/" + filename, slots=slots, batch=signature,
                bounds_units=[low.tolist(), high.tolist()],
                triangles=int(sum(len(p) for _, p in parts)), **e["info"])
        if f.j["meshes"]:
            write_glb(f, PROPS / filename)
        write_json(state, dict(assets=dict(old["assets"], **done["assets"]),
                               missing=dict(old["missing"], **done["missing"])))
        print("modele partia %d/%d (%d)" % (number_ + 1, len(batches), len(batch)), flush=True)
    write_json(state, done)
    for stale in PROPS.glob("props_*.glb"):
        if int(stale.stem[6:]) >= len(batches):
            stale.unlink()
    print("modele gotowe=%d braki=%d" % (len(done["assets"]), len(done["missing"])), flush=True)


# --- smoothing ----------------------------------------------------------

ROUND = re.compile(r"barrel|bott?el|bottle|potion|jar|urne?(?![a-z])|stone|rock|skull|skel|crane|bone|femur|"
                   r"humerus|thorax|rope|ring|wheel|manivelle|bread|mushroom|^pot|_pot|vase|jug|bowl|cup|goblet|"
                   r"candle|ham_|apple|cheese|sausage|hemp|chain|boulder|cliff|stalac|f_urne|bucket|censer|enscensoir|"
                   r"pitcher|carafe|tumbler|mn_mug|plate01|banana|garlic|leek|fish|pie$|pig_head|stewpan")
# Trees and plants keep their cards and trunks as they are.
STRAIGHT = re.compile(r"plank|planche|crate|chest|table|bench|stool|chair|door|cupboard|beam(?!rope)|spike|"
                      r"lock|key|stair|shovel|wall|arch|pillar|support|spring|barrow|armor|burn|log|"
                      r"tree|trunk|bush|plant|leaf|leaves|grass|ivy|root|branch|vine|palm|flower|fern|web")
ROCKS = re.compile(r"stone|rock|boulder|cliff|stalac")
LEVEL = 4


def round_kind(path):
    """Crease angle in degrees for an organic or turned object, else None."""
    name = Path(path).stem.lower()
    if STRAIGHT.search(name) or not ROUND.search(name):
        return None
    return 72. if ROCKS.search(name) else 55.


def weld(points):
    _, ids = np.unique(np.round(points, 3), axis=0, return_inverse=True)
    return ids.ravel()


def open_edges(points, faces):
    ids = weld(points)[faces]
    edges = np.sort(np.concatenate([ids[:, [0, 1]], ids[:, [1, 2]], ids[:, [2, 0]]]), axis=1)
    edges = edges[edges[:, 0] != edges[:, 1]]
    _, count = np.unique(edges, axis=0, return_counts=True)
    return int((count == 1).sum())


def smooth_mesh(points, faces, crease, level=LEVEL):
    """PN triangles on the welded mesh: (points, corner normals, source face,
    barycentrics, triangles). Original vertices do not move; an edge's curve
    depends on the edge alone, so faces and UV seams stay closed."""
    ids = weld(points)
    where = np.zeros((ids.max() + 1, 3))
    where[ids] = points
    tri = ids[faces]
    p = where[tri]
    face_normal = np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0])
    face_normal /= np.maximum(np.linalg.norm(face_normal, axis=1, keepdims=True), 1e-12)
    edges = collections.defaultdict(list)
    for f, t in enumerate(tri):
        for k in range(3):
            a, b = int(t[k]), int(t[(k + 1) % 3])
            edges[(min(a, b), max(a, b))].append((f, a < b))
    manifold, sharp = {}, {}
    limit = np.cos(np.radians(crease))
    for key, use in edges.items():
        manifold[key] = len(use) == 2 and use[0][1] != use[1][1] and key[0] != key[1]
        sharp[key] = not manifold[key] or face_normal[use[0][0]] @ face_normal[use[1][0]] < limit
    parent = {}

    def root(x):
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for (a, b), use in edges.items():
        if not sharp[(a, b)]:
            for v in (a, b):
                parent[root((use[0][0], v))] = root((use[1][0], v))
    total = collections.defaultdict(lambda: np.zeros(3))
    for f, t in enumerate(tri):
        for k in range(3):
            u, v = p[f][(k + 1) % 3] - p[f][k], p[f][(k + 2) % 3] - p[f][k]
            angle = np.arccos(np.clip(u @ v / max(np.linalg.norm(u) * np.linalg.norm(v), 1e-12), -1, 1))
            total[root((f, int(t[k])))] += face_normal[f] * angle
    normal = np.zeros(p.shape)
    for f, t in enumerate(tri):
        for k in range(3):
            n = total[root((f, int(t[k])))]
            normal[f, k] = n / max(np.linalg.norm(n), 1e-12)
    # A rim: a vertex on exactly two sharp edges that go on almost straight.
    hard = collections.defaultdict(list)
    for (a, b), is_sharp in sharp.items():
        if is_sharp:
            hard[a].append((b, (a, b)))
            hard[b].append((a, (a, b)))
    rim = {}
    for v, others in hard.items():
        if len(others) != 2 or not all(manifold[key] for _, key in others):
            continue
        a, b = where[others[0][0]], where[others[1][0]]
        u, w = where[v] - a, b - where[v]
        if u @ w > np.cos(np.radians(50)) * np.linalg.norm(u) * np.linalg.norm(w):
            rim[v] = (b - a) / max(np.linalg.norm(b - a), 1e-12)

    def control(f, k, j):
        a, b = int(tri[f][k]), int(tri[f][j])
        d = where[b] - where[a]
        straight = where[a] + d / 3
        key = (min(a, b), max(a, b))
        if not manifold.get(key):
            return straight
        if not sharp[key]:
            n = normal[f, k]
            point = straight - n * (d @ n) / 3
        elif a in rim:
            t = rim[a]
            point = where[a] + t * (1 if t @ d >= 0 else -1) * np.linalg.norm(d) / 3
        else:
            return straight
        off = point - straight
        length = np.linalg.norm(off)
        cap = .12 * np.linalg.norm(d)
        return straight + off * min(1., cap / max(length, 1e-12))

    grid = [(i, j) for i in range(level + 1) for j in range(level + 1 - i)]
    index = {g: n for n, g in enumerate(grid)}
    bary = np.array([(1 - (i + j) / level, i / level, j / level) for i, j in grid])
    small = []
    for i, j in grid:
        if i + j < level:
            small.append((index[i, j], index[i + 1, j], index[i, j + 1]))
        if i + j < level - 1:
            small.append((index[i + 1, j], index[i + 1, j + 1], index[i, j + 1]))
    small = np.array(small)
    u, v, w = bary.T
    out_points, out_normals = [], []
    for f in range(len(tri)):
        a, b, c = p[f]
        e = [control(f, 0, 1), control(f, 1, 0), control(f, 1, 2), control(f, 2, 1),
             control(f, 2, 0), control(f, 0, 2)]
        mean = sum(e) / 6
        centre = mean + (mean - (a + b + c) / 3) / 2
        out_points.append(
            np.outer(u ** 3, a) + np.outer(v ** 3, b) + np.outer(w ** 3, c)
            + np.outer(3 * u * u * v, e[0]) + np.outer(3 * u * v * v, e[1])
            + np.outer(3 * v * v * w, e[2]) + np.outer(3 * v * w * w, e[3])
            + np.outer(3 * w * w * u, e[4]) + np.outer(3 * w * u * u, e[5]) + np.outer(6 * u * v * w, centre))
        n = bary @ normal[f]
        out_normals.append(n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12))
    count = len(grid)
    triangles = np.concatenate([small + f * count for f in range(len(tri))])
    return (np.concatenate(out_points), np.concatenate(out_normals),
            np.repeat(np.arange(len(tri)), count), np.tile(bary, (len(tri), 1)), triangles)


def smooth():
    """A rounded twin SM_x_smooth of the organic shared models, beside the original."""
    check_disk()
    _, _, entries = load_index()
    state = META / "models.json"
    done = json.loads(state.read_text())
    chosen = [(k, e) for k, e in shared_order(entries)
              if e["asset"] in done["assets"] and round_kind(e["primary"])]
    for row in done["assets"].values():
        row.pop("smooth", None)
    f, number_, size, pending = None, 0, 0, []

    def flush():
        nonlocal f, number_
        if f and f.j["meshes"]:
            write_glb(f, PROPS / ("smooth_%03d.glb" % number_))
            number_ += 1
        f = None

    for key, e in chosen:
        use_map(e["rep"])
        row = done["assets"][e["asset"]]
        crease = round_kind(e["primary"])
        _, _, vertices, parts, _ = model.data(e["primary"])
        points, uv = vertices[:, 4:7].astype(float), vertices[:, 10:12].astype(float)
        labels = np.concatenate([np.full(len(faces), i) for i, (_, faces) in enumerate(parts)])
        faces = np.concatenate([faces for _, faces in parts])
        area = np.linalg.norm(np.cross(points[faces[:, 1]] - points[faces[:, 0]],
                                       points[faces[:, 2]] - points[faces[:, 0]]), axis=1)
        faces, labels = faces[area > 1e-6], labels[area > 1e-6]
        if len(faces) > 6000:
            continue
        # Sixteen times the triangles for small meshes, fewer for the big ones.
        level = 4 if len(faces) <= 1500 else 3 if len(faces) <= 3000 else 2
        new, normals, source, bary, triangles = smooth_mesh(points, faces, crease, level)
        corner_uv = np.einsum("nk,nkj->nj", bary, uv[faces[source]])
        if f is None:
            f = actors.init()
            f.j["asset"]["generator"] = "Ashen Reborn shared props, rounded (local RB_HOST)"
            stubs = {}

        name = e["asset"] + "_smooth"
        actors.new(f, name)
        tri_label = labels[source[triangles[:, 0]]]
        for i, slot in enumerate(row["slots"]):
            part = triangles[tri_label == i]
            if not len(part):
                continue
            if slot not in stubs:
                stubs[slot] = len(f.j["materials"])
                f.j["materials"].append(dict(name=slot, doubleSided=True, pbrMetallicRoughness=dict(
                    baseColorFactor=[.5, .5, .5, 1], metallicFactor=0, roughnessFactor=.9)))
            used, inverse = np.unique(part.ravel(), return_inverse=True)
            attributes = dict(POSITION=f.array(mesh.gl(new[used], (0, 0, 0))),
                              NORMAL=f.array(mesh.gl(normals[used], (0, 0, 0)) / .0254),
                              TEXCOORD_0=f.array(corner_uv[used]))
            f.j["meshes"][-1]["primitives"].append(dict(
                attributes=attributes, indices=f.array(inverse.ravel(), True), material=stubs[slot]))
        before, after = open_edges(points, faces), open_edges(new, triangles)
        diagonal = float(np.linalg.norm(points.max(0) - points.min(0)))
        growth = float(max((new.max(0) - points.max(0)).max(), (points.min(0) - new.min(0)).max(), 0.))
        row["smooth"] = dict(asset=name, glb="SharedProps/smooth_%03d.glb" % number_, crease=crease,
                             triangles=int(len(triangles)), triangles_before=int(len(faces)),
                             open_edges=[before, after], open_expected=before * level,
                             bounds_growth=round(growth / max(diagonal, 1e-6), 4))
        if len(f.bin) > 60 * 10 ** 6:
            flush()
    flush()
    for stale in PROPS.glob("smooth_*.glb"):
        if int(stale.stem[7:]) >= number_:
            stale.unlink()
    write_json(state, done)
    rows = [r["smooth"] for r in done["assets"].values() if "smooth" in r]
    print("wygładzone=%d trójkąty %d -> %d, pęknięcia=%d, max powiększenie obrysu %.1f%%" % (
        len(rows), sum(r["triangles_before"] for r in rows), sum(r["triangles"] for r in rows),
        sum(r["open_edges"][1] > r["open_expected"] for r in rows),
        100 * max(r["bounds_growth"] for r in rows)), flush=True)


# --- manifest and report -----------------------------------------------

def load_state(name, empty):
    path = META / name
    return json.loads(path.read_text()) if path.is_file() else empty


def report():
    scans, mats, props = load_index()
    md = load_state("materials.json", dict(assets={}, textures={}, missing={}))
    pd = load_state("models.json", dict(assets={}, missing={}))
    looks = load_state("look.json", {})
    manifest = dict(format=1, maps=sorted(scans), materials={}, overrides={}, models={}, assets={},
                    textures=md["textures"], missing=[])
    used_textures = collections.defaultdict(set)   # file -> maps
    for table, done, kind in ((mats, md, "material"), (props, pd, "model")):
        for key, e in shared_order(table):
            asset = e["asset"]
            row = done["assets"].get(asset)
            if not row:
                manifest["missing"].append(dict(type=kind, asset=asset, path=e["primary"], maps=len(e["maps"]),
                                                reason=e.get("reason") or done["missing"].get(asset)
                                                or "nie wyeksportowano"))
                continue
            row = {k: v for k, v in row.items() if k not in ("content", "batch")}
            row.update(used=len(e["maps"]), paths=sorted(e["paths"]))
            if kind == "material":
                row["look"] = looks.get(asset)
                files = list(row["textures"].values())
                for spec in (row["look"], (row["look"] or {}).get("second")):
                    if spec:
                        files += [spec["mask"], spec["relief"]]
                for name in files:
                    file = md["textures"][name]["file"] if name in md["textures"] \
                        else "SharedLook/textures/%s.png" % name
                    used_textures[file] |= e["maps"]
            else:
                row.update(static_prop=bool(e["static"]), entity_prop=bool(e["entity"]))
                used_textures["model:" + asset] |= e["maps"]
            manifest["assets"][asset] = row
    # Path lookup: the variant on most maps is the default, the others per map.
    lookup = collections.defaultdict(list)
    for e in mats.values():
        if e["asset"] in manifest["assets"]:
            for path, maps_ in e["paths"].items():
                lookup[path].append((len(maps_), e["asset"], maps_))
    every = collections.defaultdict(set)
    for e in mats.values():
        for path, maps_ in e["paths"].items():
            every[path] |= maps_
    for path, variants in sorted(lookup.items()):
        variants.sort(key=lambda v: (-v[0], v[1]))
        default = variants[0]
        covered = set().union(*(v[2] for v in variants))
        if covered != every[path]:
            # Some map has another, unshared variant: no default for this path.
            for _, asset, maps_ in variants:
                for m in maps_:
                    manifest["overrides"].setdefault(m, {})[path] = asset
            continue
        manifest["materials"][path] = default[1]
        for _, asset, maps_ in variants[1:]:
            for m in maps_:
                manifest["overrides"].setdefault(m, {})[path] = asset
    for e in props.values():
        if e["asset"] in manifest["assets"]:
            for path in e["paths"]:
                manifest["models"][path] = e["asset"]
    write_json(META / "manifest.json", manifest)

    # Sizes: every file once, against one copy in each map that uses it.
    model_bytes = {}
    for path in sorted(PROPS.glob("props_*.glb")):
        doc = json.loads(read_json_chunk(path))
        for m in doc["meshes"]:
            total = 0
            for p in m["primitives"]:
                for a in list(p["attributes"].values()) + [p["indices"]]:
                    total += doc["bufferViews"][doc["accessors"][a]["bufferView"]]["byteLength"]
            model_bytes[m["name"]] = total
    sizes = collections.Counter()
    saved = collections.Counter()
    for file, maps_ in used_textures.items():
        if file.startswith("model:"):
            kind, n = "modele", model_bytes.get(file[6:], 0)
        else:
            kind = "maski Look" if file.startswith("SharedLook") else "tekstury"
            path = PRIVATE / file
            n = path.stat().st_size if path.is_file() else 0
        sizes[kind] += n
        saved[kind] += n * (len(maps_) - 1)
    check = []
    for table, done, kind in ((mats, md, "materiały"), (props, pd, "modele")):
        rows = shared_order(table)
        have = sum(e["asset"] in manifest["assets"] for _, e in rows)
        missing = sum(m["type"] == ("material" if kind == "materiały" else "model") for m in manifest["missing"])
        check.append((kind, len(table), len(rows), have, missing))
    names = [e["asset"] for t in (mats, props) for e in t.values()]
    duplicate = len(names) - len(set(names))
    same = collections.Counter(sha(p.read_bytes()) for p in TEX.glob("*.png"))
    same_files = sum(n - 1 for n in same.values())

    lines = ["# Wspólne materiały i modele 32 map", "",
             "Liczone po treści (parametry VMT bez kubemapy + bajty tekstur; dla modeli geometria, szkielet i materiały).",
             "BSP: " + ", ".join("%s=%s" % (n, s["bsp"].split("/")[0]) for n, s in sorted(scans.items())), "",
             "| rodzaj | wszystkich | na ≥2 mapach | w bibliotece | brak (z powodem) |", "|---|---|---|---|---|"]
    lines += ["| %s | %d | %d | %d | %d |" % row for row in check]
    lines += ["", "Powtórzone nazwy zasobów: %d; pliki tekstur o identycznej treści: %d." % (duplicate, same_files), "",
              "## Na ilu mapach", "", "| map | materiały | modele |", "|---|---|---|"]
    mc, pc = (collections.Counter(len(e["maps"]) for e in t.values()) for t in (mats, props))
    for low, high in ((1, 1), (2, 3), (4, 7), (8, 15), (16, 23), (24, 32)):
        lines.append("| %s | %d | %d |" % (low if low == high else "%d–%d" % (low, high),
                     sum(mc[i] for i in range(low, high + 1)), sum(pc[i] for i in range(low, high + 1))))
    total, gain = sum(sizes.values()), sum(saved.values())
    lines += ["", "## Rozmiar (źródła CPU, bez zasobów UE)", "",
              "| część | biblioteka MB | oszczędność wobec kopii na mapę MB |", "|---|---|---|"]
    lines += ["| %s | %.0f | %.0f |" % (k, sizes[k] / 1e6, saved[k] / 1e6) for k in sizes]
    lines += ["| razem | %.0f | %.0f |" % (total / 1e6, gain / 1e6), "",
              "Siatki modeli liczone jako dane wierzchołków i indeksów w GLB."]
    classes = collections.Counter(a["class"] for a in manifest["assets"].values() if a["type"] == "material")
    moving = [n for n, a in manifest["assets"].items() if a.get("animated")]
    lines += ["", "## Klasy materiałów w bibliotece", ""]
    lines += ["- `%s`: %d%s" % (c, n, " — " + RECIPES[c] if c in RECIPES else "") for c, n in classes.most_common()]
    lines += ["", "Animowane (proxy): %d; sposób w `assets[..].animated` = [proxy, zmienna, fps/tempo, klatek]; "
              "wyeksportowana jest klatka 0." % len(moving)]
    lines += ["", "## Braki", ""]
    lines += ["- %s `%s` (%d map): %s" % (m["type"], m["path"], m["maps"], m["reason"]) for m in manifest["missing"]] \
        or ["- brak"]
    for title, table in (("Najczęstsze materiały", mats), ("Najczęstsze modele", props)):
        lines += ["", "## " + title, "", "| map | zasób | ścieżka |", "|---|---|---|"]
        lines += ["| %d | %s | %s |" % (len(e["maps"]), e["asset"], e["primary"])
                  for _, e in shared_order(table)[:40]]
    out = ROOT.parent if ROOT.name == "tree" else ROOT / "Runs/mapy-wspolne"
    (out / "WSPOLNE.md").write_text("\n".join(lines) + "\n")
    write_json(out / "WSPOLNE.json", dict(
        sizes=sizes, saved=saved,
        materials=[dict(asset=e["asset"], maps=sorted(e["maps"]), paths=sorted(e["paths"]), uses=sorted(e["uses"]),
                        shared=len(e["maps"]) >= 2) for e in mats.values()],
        models=[dict(asset=e["asset"], maps=sorted(e["maps"]), paths=sorted(e["paths"]), static=e["static"],
                     entity=e["entity"], shared=len(e["maps"]) >= 2) for e in props.values()]))
    for kind, *row in check:
        print(kind, *row)
    print("biblioteka %.0f MB, oszczędność %.0f MB, braki %d, powtórzone %d/%d" % (
        total / 1e6, gain / 1e6, len(manifest["missing"]), duplicate, same_files))


def read_json_chunk(path):
    with path.open("rb") as stream:
        size = struct.unpack_from("<I", stream.read(20), 12)[0]
        return stream.read(size)


# --- preview sheet ------------------------------------------------------

def draw_model(doc, blob, name, colours, size):
    """Flat-shaded picture of one mesh of a GLB, painter's order."""
    item = next(m for m in doc["meshes"] if m["name"] == name)

    def read(index, width):
        a = doc["accessors"][index]
        v = doc["bufferViews"][a["bufferView"]]
        kind = "<f4" if a["componentType"] == 5126 else "<u4"
        return np.frombuffer(blob, kind, a["count"] * width, v["byteOffset"]).reshape(-1, width)

    tris, tints = [], []
    for part in item["primitives"]:
        p = read(part["attributes"]["POSITION"], 3)
        ind = read(part["indices"], 1).reshape(-1, 3)
        tris.append(p[ind])
        tints.append(np.tile(colours(doc["materials"][part["material"]]["name"]), (len(ind), 1)))
    tris, tints = np.concatenate(tris), np.concatenate(tints)
    yaw, pitch = .7, .45
    turn = np.array([[np.cos(yaw), 0, np.sin(yaw)], [0, 1, 0], [-np.sin(yaw), 0, np.cos(yaw)]])
    tilt = np.array([[1, 0, 0], [0, np.cos(pitch), -np.sin(pitch)], [0, np.sin(pitch), np.cos(pitch)]])
    p = tris @ turn.T @ tilt.T
    normal = np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0])
    normal /= np.maximum(np.linalg.norm(normal, axis=1, keepdims=True), 1e-12)
    light = .35 + .65 * np.abs(normal @ np.array([.3, .6, .74]))
    low, high = p.reshape(-1, 3).min(0), p.reshape(-1, 3).max(0)
    scale = (size * .9) / max(float((high - low)[:2].max()), 1e-6)
    middle = (low + high) / 2
    image = Image.new("RGB", (size, size), (32, 34, 38))
    draw = ImageDraw.Draw(image)
    for i in np.argsort(p[:, :, 2].mean(1)):
        points = [((v[0] - middle[0]) * scale + size / 2, size / 2 - (v[1] - middle[1]) * scale) for v in p[i]]
        draw.polygon(points, fill=tuple(int(c) for c in np.clip(tints[i] * light[i] * 1.3, 0, 255)))
    return image


def sheet():
    _, mats, props = load_index()
    md = load_state("materials.json", None)
    pd = load_state("models.json", None)
    out = ROOT.parent if ROOT.name == "tree" else ROOT / "Runs/mapy-wspolne"
    cell, columns, count = 200, 10, 60
    means = {}

    def colour(asset):
        if asset not in means:
            name = md["assets"].get(asset, {}).get("textures", {}).get("D")
            if name:
                im = Image.open(PRIVATE / md["textures"][name]["file"]).convert("RGB")
                means[asset] = np.array(im.resize((1, 1), Image.Resampling.BOX).getpixel((0, 0)), float)
            else:
                means[asset] = np.array((200., 0., 200.))
        return means[asset]

    def page(filename, cells):
        rows = -(-len(cells) // columns)
        canvas = Image.new("RGB", (columns * cell, rows * (cell + 30)), (16, 16, 18))
        draw = ImageDraw.Draw(canvas)
        for i, (picture, first, second) in enumerate(cells):
            x, y = i % columns * cell, i // columns * (cell + 30)
            canvas.paste(picture, (x, y))
            draw.text((x + 3, y + cell + 3), first[:32], fill=(235, 235, 235))
            draw.text((x + 3, y + cell + 16), second[-32:], fill=(150, 160, 170))
        canvas.save(out / filename, quality=88)

    cells = []
    for _, e in shared_order(mats):
        row = md["assets"].get(e["asset"])
        if not row or "D" not in row["textures"] or row["class"] == "sky":
            continue
        im = Image.open(PRIVATE / md["textures"][row["textures"]["D"]]["file"]).convert("RGBA")
        im = im.resize((cell, cell))
        back = Image.new("RGBA", (cell, cell), (90, 40, 90, 255))
        back.alpha_composite(im)
        cells.append((back.convert("RGB"), "%d map  %s" % (len(e["maps"]), row["class"]), e["primary"]))
        if len(cells) == count:
            break
    page("arkusz-materialy.jpg", cells)
    cells, docs = [], {}
    for _, e in shared_order(props):
        row = pd["assets"].get(e["asset"])
        if not row:
            continue
        if row["glb"] not in docs:
            data = (PRIVATE / row["glb"]).read_bytes()
            length = struct.unpack_from("<I", data, 12)[0]
            docs[row["glb"]] = json.loads(data[20:20 + length]), data[28 + length:]
        picture = draw_model(*docs[row["glb"]], e["asset"], lambda n: colour(n), cell)
        cells.append((picture, "%d map  %d tri" % (len(e["maps"]), row["triangles"]), e["primary"]))
        if len(cells) == count:
            break
    page("arkusz-modele.jpg", cells)
    print("arkusze w", out)


# --- leaves of trees and bushes --------------------------------------------

LEAF_RULES = ROOT / "Unreal/Config/LightLib/leaf.json"


def glb_json(path):
    with open(path, "rb") as stream:
        stream.seek(12)
        length = struct.unpack("<I", stream.read(4))[0]
        stream.seek(20)
        return json.loads(stream.read(length))


def leaf_luminance(image, cutoff):
    """Mean linear luminance of the texels that stay after the cut."""
    image = image.convert("RGBA")
    image.thumbnail((256, 256))
    data = np.asarray(image, np.float32) / 255.
    kept = data[data[..., 3] > cutoff][:, :3]
    if not len(kept):
        return 1.
    return float(((kept ** 2.2) @ np.array((.2126, .7152, .0722), np.float32)).mean())


def glb_image(path, doc, index):
    """Picture of one texture of a GLB."""
    view = doc["bufferViews"][doc["images"][doc["textures"][index]["source"]]["bufferView"]]
    with open(path, "rb") as stream:
        stream.seek(12)
        start = 28 + struct.unpack("<I", stream.read(4))[0]
        stream.seek(start + view.get("byteOffset", 0))
        return Image.open(io.BytesIO(stream.read(view["byteLength"])))


def leaf_rows():
    """The cut-out materials of trees and plants, of the shared library and of
    every local map import: what shared_lib_import.py makes a foliage twin of."""
    rules = json.loads(LEAF_RULES.read_text())
    want, plant, skip, still = (re.compile(rules[k], re.I) for k in ("material", "model", "exclude", "still"))
    rows = {}

    def put(asset, name, models, diffuse, cutoff, picture, tint=(1, 1, 1)):
        if skip.search(name) or not (want.search(name) or any(plant.search(m) for m in models)):
            return
        look = dict(rules["look"])
        # Some crowns are almost black in the texture itself.
        dark = rules["floor"] / max(leaf_luminance(picture(), cutoff), 1e-4)
        look["gain"] = round(min(max(look["gain"], dark), rules["max_gain"]), 2)
        for pattern, values in rules["overrides"].items():
            if re.search(pattern, name, re.I):
                look.update(values)
        if still.search(name):
            look["wind_cm"] = 0.
        rows[asset] = dict(d=diffuse, cutoff=cutoff, tint=list(tint), **look)

    library = json.loads((PRIVATE / "SharedMeta/manifest.json").read_text())
    manifest = library["assets"]
    users = collections.defaultdict(set)
    for name, row in manifest.items():
        if row["type"] == "model":
            for slot in row["slots"]:
                users[slot].add(name.replace("SM_props_", ""))
    for name, row in manifest.items():
        # translucent on a model is imported as masked (parent_of)
        if name in users and "D" in row.get("textures", {}) and (
                row["cutoff"] is not None or row["class"] in ("masked", "translucent")):
            put("/Game/SharedMats/" + name, name[3:], users[name], "/Game/SharedTex/" + row["textures"]["D"],
                float(row["cutoff"] or .25),
                lambda: Image.open(PRIVATE / library["textures"][row["textures"]["D"]]["file"]), row["tint"])
    for path in sorted(PRIVATE.glob("*Materials/*Details.glb")) + sorted(PRIVATE.glob("L00Materials/Details.glb")):
        stem = path.stem
        folder = "/Game/%s/%s/%s" % (path.parent.name, stem, stem)
        doc = glb_json(path)
        for mat in doc.get("materials", []):
            if mat.get("alphaMode") not in ("MASK", "BLEND"):
                continue
            name = mat["name"]
            base = re.sub(r"^M_[A-Za-z0-9]+Prop_|_\d+$", "", name)
            put(folder + "/Materials/" + name, base, (), folder + "/Textures/%s_D" % name[2:],
                float(mat.get("alphaCutoff", .5)),
                lambda: glb_image(path, doc, mat["pbrMetallicRoughness"]["baseColorTexture"]["index"]))
    return rows


def leaves():
    rows = leaf_rows()
    write_json(PRIVATE / "LeafLook/list.json", rows)
    for asset, row in sorted(rows.items()):
        print(asset, "wiatr=%g" % row["wind_cm"])
    shared = sum(a.startswith("/Game/SharedMats/") for a in rows)
    print("liście: %d (wspólne %d, lokalne %d)" % (len(rows), shared, len(rows) - shared), flush=True)


STEPS = dict(scan=scan, materials=materials, look=look, models=models, smooth=smooth, report=report, sheet=sheet,
             leaves=leaves)

if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if a != "--force"]
    if not (GAME.parent / ".ashen-l00-sandbox").is_file():
        raise SystemExit("RB_HOST nie wskazuje oznaczonej lokalnej kopii")
    for step_name in args or ["scan", "materials", "look", "models", "smooth", "report", "sheet"]:
        if step_name == "scan":
            scan("--force" in sys.argv)
        else:
            STEPS[step_name]()
