"""<Tag>Look for the maps after L00: masks, relief normals and heights.

Run from the project root after Tools/l01_materials.sh; RB_MAP picks the map
(Tools/maps.py). Same ideas as Tools/l00_look_mats.py, whose functions it uses,
with what these maps lack: their stone is 512-1024 px over 6-13 m, their normal
maps are shallow and their streets are two-texture terrain blends. Colour,
normal, gloss mask ($envmap with its mask in the normal's alpha), $color and
$detail come from the game's own files; relief from the colour only fills in.
Nothing is enlarged. Needs RB_HOST (material files). Writes only
<Tag>Look/: per texture _M (R cavity, G roughness, B wetness, A height) and _N
(glTF normal), shared detail maps, the floor atlas and spec.json.
"""
import json
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
import l00_look_mats as base  # noqa: E402
from maps import TAG  # noqa: E402

SRC = Path("Private") / (TAG + "Materials")
OUT = Path("Private") / (TAG + "Look")
# mask: class of l00_look_mats; relief: gain of the original normal; micro:
# slope taken from the colour; depth: parallax in cm; ao: grooves; detail map,
# its normal and tone strength and tile in cm.
CLASSES = dict(
    stone=dict(mask="stone", relief=1.9, micro=2.2, depth=3.0, ao=.85, wet=.7,
               detail="stone", detail_normal=.42, detail_tone=.10, tile=85),
    rough=dict(mask="stone", relief=1.7, micro=2.6, depth=4.5, ao=.9, wet=.7,
               detail="stone", detail_normal=.42, detail_tone=.10, tile=70),
    paving=dict(mask="stone", relief=1.5, micro=2.4, depth=3.5, ao=.9, wet=1.,
                detail="stone", detail_normal=.35, detail_tone=.09, tile=60),
    rock=dict(mask="stone", relief=1.3, micro=2.0, depth=5.0, ao=.8, wet=.8,
              detail="stone", detail_normal=.5, detail_tone=.12, tile=110),
    earth=dict(mask="plaster", relief=1.8, micro=2.4, depth=2.0, ao=.6, wet=.8,
               detail="stone", detail_normal=.4, detail_tone=.12, tile=55),
    thatch=dict(mask="plaster", relief=1.5, micro=3.4, depth=3.5, ao=.95, wet=.2,
                detail="wood", detail_normal=.45, detail_tone=.12, tile=45),
    shingle=dict(mask="wood", relief=1.2, micro=1.8, depth=3.0, ao=.85, wet=.4,
                 detail="wood", detail_normal=.42, detail_tone=.10, tile=55),
    wood=dict(mask="wood", relief=1.6, micro=2.4, depth=1.2, ao=.8, wet=.35,
              detail="wood", detail_normal=.38, detail_tone=.09, tile=50),
    plaster=dict(mask="plaster", relief=2.0, micro=2.2, depth=1.2, ao=.7, wet=.6,
                 detail="stone", detail_normal=.28, detail_tone=.05, tile=60),
    metal=dict(mask="metal", relief=1.3, micro=1.2, depth=0., ao=.6, wet=0.,
               detail="metal", detail_normal=.22, detail_tone=.05, tile=40),
    prop=dict(mask="prop", relief=1.5, micro=2.0, depth=0., ao=.7, wet=.2,
              detail="stone", detail_normal=.2, detail_tone=.04, tile=50),
)
# Water, foliage and glowing or painted parts keep their own materials.
SKIP = re.compile(r"water|M_Hide|old_sandstone|bush|shrub|leaves|_br\d|_web_|flag(?!stone)|cloth|"
                  r"ashes|logs01|_ball|flour|burntslates", re.I)
RULES = (
    ("prop", r"window_unlit|firecamp"),
    ("stone", r"facade"),
    ("thatch", r"thatch|straw|hemp|haystack"),
    ("shingle", r"roofwood|slate"),
    ("plaster", r"timbering|enduit|plaster"),
    ("rock", r"cliff|boulder|_stone_\d"),
    ("rough", r"roughstone|eboulis|cobstone|rubble"),
    ("paving", r"pave|flstone|stair_?|tidelands$"),
    ("earth", r"grass|earth|mud|soil|tideland|sand"),
    ("wood", r"wood|plank|barrel|crate|beam|door(?!enclosure)|shelter|cart|chest|carpentry|hourd|"
             r"framework|scaffold|parquet|citygate|tree|trunk|stump|bench|stool|table|chair|"
             r"skeleton|roofopening|gardefou|abreuv|_wc_|lever|faitiere|support|optim|pillar"),
    ("stone", r"stone|wall|arch|tower|chimney|statue|facade|window|teeth|enclosure|banc"),
)


def classify(name, orm, normal):
    if "_blend_" in name:
        # Terrain names do not say which of the two layers this is.
        slope = np.abs(np.asarray(normal.convert("RGB"), float)[..., :2] / 127.5 - 1).mean()
        return "earth" if slope < .09 else "paving"
    if np.median(orm[..., 2]) > 100:
        return "metal"
    low = name.lower().replace("woodstair", "wood")
    for kind, rule in RULES:
        if re.search(rule, low):
            return kind
    return "wood" if np.median(orm[..., 1]) == 215 else "prop"


def source_materials():
    """What the game's own material files say, by exported material name."""
    import chapter
    import chapter_props
    import mesh
    import model
    chosen, _ = chapter.select_maps(chapter.ROOT / "mm/gameinfo.txt")
    mesh.b = model.b = chosen.read_bytes()
    mesh._pakcache, mesh._loosefiles = (None, {}), None
    mesh._readmatcache, mesh._problems = {}, {}
    mesh._vmtcache, mesh._paircache, mesh._vtfcache = {}, {}, {}
    found = {}

    def triple(value):
        v = [float(x) for x in re.findall(r"[-0-9.]+", str(value or ""))]
        return v if len(v) == 3 and max(v) <= 2 else [1., 1., 1.]

    def add(key, path):
        params = mesh._vmt_params(mesh._cleanpath(path))
        if params is None or key in found:
            return
        mask, normal, detail = None, params.get("$bumpmap"), params.get("$detail")
        if normal:
            normal, _ = mesh._tex(normal)
        if normal and params.get("$envmap") and mesh._switch(params, "$normalmapalphaenvmapmask"):
            mask = normal.convert("RGBA").getchannel("A")
        found[key] = dict(
            normal=normal is not None, tint=triple(params.get("$color2") or params.get("$color")), mask=mask,
            envmap=float(np.mean(triple(params.get("$envmaptint")))) if params.get("$envmap") else 0.,
            detail=detail or None,
            detail_scale=float(params.get("$detailscale") or 4) if detail else 0.)
        if detail and detail not in details:
            details[detail] = mesh._tex(detail)[0]
            
    details = {}
    table = mesh.lump(43)
    for (at,) in mesh.items(44, "i"):
        name = table[at:].split(b"\0")[0].decode("latin1").lower()
        add(mesh.original_name(name).replace("/", "_"), mesh.original_name(name))
    for name in dict.fromkeys(r[0] for r in chapter_props.read_props()):
        if name.startswith("models/fx/"):
            continue
        _, _, _, parts, dirs = model.data(name)
        for label, _ in parts:
            for d in dirs:
                add("%sProp_%s" % (TAG, label.lower()), d.replace("\\", "/").strip("/") + "/" + label)
    return found, {k: v for k, v in details.items() if v is not None}


def picture_detail(im):
    """The game's own $detail picture as slopes and tone, like base.detail."""
    lum = np.asarray(im.convert("RGB"), float) @ [.299, .587, .114] / 255
    h = base.blur(lum, .7) - base.blur(lum, 24)
    gx, gy = ((np.roll(h, -1, a) - np.roll(h, 1, a)) / 2 for a in (1, 0))
    scale = .28 / max(np.sqrt(gx * gx + gy * gy).mean(), 1e-6)
    tone = np.clip(.5 + .2 * base.unit(h, 1e-6), 0, 1)
    out = np.stack([np.clip(.5 - .5 * gx * scale, 0, 1), np.clip(.5 - .5 * gy * scale, 0, 1), tone], -1)
    return Image.fromarray(np.uint8(out * 255 + .5), "RGB")


def grain_angle(lum):
    """Direction of the fibres in the texture, radians from +U; None without any."""
    soft = base.blur(lum, 1.5)
    gx = (np.roll(soft, -1, 1) - np.roll(soft, 1, 1)) / 2
    gy = (np.roll(soft, -1, 0) - np.roll(soft, 1, 0)) / 2
    if np.hypot((gx * gx - gy * gy).sum(), 2 * (gx * gy).sum()) < .12 * max((gx * gx + gy * gy).sum(), 1e-9):
        return None
    return float(.5 * np.arctan2(2 * (gx * gy).sum(), (gx * gx - gy * gy).sum()) + np.pi / 2)


def relieve(diffuse, normal, look, micro):
    """Steeper original slopes plus a fine height field from the colour."""
    size = diffuse.size
    lum = np.asarray(diffuse.convert("RGB"), float) @ [.299, .587, .114] / 255
    n = np.asarray(normal.convert("RGB").resize(size, Image.Resampling.BILINEAR), float) / 127.5 - 1
    slope = n[..., :2] / np.maximum(n[..., 2:], .35) * look["relief"]
    h = base.blur(lum, .8) - base.blur(lum, 7)
    # Bright and dark textures get the same relief.
    h = h * min(.42 / max(float(lum.mean()), .05), 3.)
    dx = (np.roll(h, -1, 1) - np.roll(h, 1, 1)) / 2
    dy = (np.roll(h, -1, 0) - np.roll(h, 1, 0)) / 2
    slope = np.clip(slope + np.stack((-dx, dy), -1) * micro, -1.5, 1.5)
    out = np.concatenate((slope, np.ones(slope.shape[:2] + (1,))), -1)
    out /= np.linalg.norm(out, axis=-1, keepdims=True)
    height = base.height(out * .5 + .5)
    height = height - base.blur(height, max(size) / 14)
    lo, hi = np.percentile(height, (3, 97))
    height = np.clip((height - lo) / max(hi - lo, 1e-4), 0, 1)
    return Image.fromarray(np.uint8((out * .5 + .5) * 255 + .5), "RGB"), height, lum


def scales(doc, blob):
    """Median size in cm of one texture repeat along U and V, per material."""
    def read(index):
        a = doc["accessors"][index]
        v = doc["bufferViews"][a["bufferView"]]
        kind = {5126: "<f4", 5125: "<u4", 5123: "<u2"}[a["componentType"]]
        width = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}[a["type"]]
        start = v.get("byteOffset", 0) + a.get("byteOffset", 0)
        return np.frombuffer(blob, kind, a["count"] * width, start).reshape(-1, width)

    found = {}
    for mesh in doc["meshes"]:
        for part in mesh["primitives"]:
            p, uv = (read(part["attributes"][k]) for k in ("POSITION", "TEXCOORD_0"))
            ind = read(part["indices"]).ravel() if "indices" in part else np.arange(len(p))
            t = ind.reshape(-1, 3)
            e1, e2 = p[t[:, 1]] - p[t[:, 0]], p[t[:, 2]] - p[t[:, 0]]
            d1, d2 = uv[t[:, 1]] - uv[t[:, 0]], uv[t[:, 2]] - uv[t[:, 0]]
            area = np.linalg.norm(np.cross(e1, e2), axis=1)
            det = d1[:, 0] * d2[:, 1] - d1[:, 1] * d2[:, 0]
            keep = (np.abs(det) > 1e-9) & (area > 1e-4)
            det = det[keep, None]
            u = np.linalg.norm((e1 * d2[:, 1:] - e2 * d1[:, 1:])[keep] / det, axis=1)
            v = np.linalg.norm((e2 * d1[:, :1] - e1 * d2[:, :1])[keep] / det, axis=1)
            found.setdefault(part["material"], []).append((area[keep], u, v))
    out = {}
    for index, rows in found.items():
        area, u, v = (np.concatenate(x) for x in zip(*rows))

        def middle(a):
            order = np.argsort(a)
            total = np.cumsum(area[order])
            return float(a[order][np.searchsorted(total, total[-1] / 2)]) * 100
        out[index] = [middle(u), middle(v)] if len(area) else [300., 300.]
    return out


def main():
    (OUT / "textures").mkdir(parents=True, exist_ok=True)
    for old in OUT.glob("detail_*.png"):
        old.unlink()
    blends = json.loads((SRC / "manifest.json").read_text()).get("blends") or {}
    materials, skipped = [], []

    def layer(doc, blob, m, group, size):
        """Masks of one texture set; returns its spec."""
        name = m["name"]
        pbr = m["pbrMetallicRoughness"]
        diffuse = base.image(doc, blob, pbr["baseColorTexture"]["index"])
        normal = base.image(doc, blob, m["normalTexture"]["index"])
        orm = np.asarray(base.image(doc, blob, pbr["metallicRoughnessTexture"]["index"]).convert("RGB"))
        kind = classify(name, orm, normal)
        look = CLASSES[kind]
        short = name[2:] if name.startswith("M_") else name
        source = game.get(re.sub(r"_\d+$", "", short) if group.endswith("Details") else short.removesuffix("_B"), {})
        # A normal map of the game leads; the colour alone fills in only
        # where the game has none.
        relief, height, lum = relieve(diffuse, normal, look, look["micro"] * (.5 if source.get("normal") else 1))
        relief.save(OUT / "textures" / (short + "_N.png"))
        packed = np.asarray(base.mask(diffuse, relief, orm, look["mask"])).copy()
        cavity = packed[..., 0] / 255
        if source.get("mask") is not None:
            # $envmap: the only gloss this engine has.
            gloss = np.asarray(source["mask"].resize(packed.shape[1::-1], Image.Resampling.BOX), float) / 255
            packed[..., 1] = np.clip(packed[..., 1] - 110 * gloss * source["envmap"], 70, 255)
        # A = height; metalness is one number per material here.
        if "_blend_" in name and kind == "earth":
            height = height * .5        # earth lies between the stones, not over them
        packed[..., 3] = np.asarray(Image.fromarray(np.uint8(height * 255 + .5)).resize(
            packed.shape[1::-1], Image.Resampling.BOX))
        Image.fromarray(packed, "RGBA").save(OUT / "textures" / (short + "_M.png"))
        # The darker grooves must not darken the whole surface.
        gain = 1 / float((1 - .45 * look["ao"] * cavity).mean())
        angle = grain_angle(lum) if look["detail"] == "wood" else 0.
        if angle is None:
            look, angle = dict(look, detail="stone", detail_normal=.25), 0.
        own = source.get("detail")
        if own not in pictures:
            own = None
        else:
            # Laid across the boards the picture's fibres read as stripes.
            along = grain_angle(np.asarray(pictures[own].convert("L"), np.float32) / 255)
            mine = grain_angle(lum)
            across = along is not None and mine is not None and abs(np.cos(along - mine)) < .7
            own = Path(own).name.lower() + ("_turned" if across else "")
        row = dict(name=name, group=group, texture=short, kind=kind, size=size,
                    pixels=diffuse.size[0], texels=diffuse.width * diffuse.height, angle=angle,
                    metal=.6 if kind == "metal" else 0., gain=gain,
                    **{k: look[k] for k in ("depth", "ao", "wet", "detail", "detail_normal",
                                            "detail_tone", "tile")})
        row.update(tint=source.get("tint", [1., 1., 1.]), detail_scale=source["detail_scale"] if own else 0.,
                   known=bool(source))
        if own:
            row["detail"] = own
        return row

    game, pictures = source_materials()
    second = {}
    if blends:
        doc, blob = base.read_glb(SRC / (TAG + "Blend.glb"))
        second = {m["name"][2:]: (doc, blob, m) for m in doc["materials"]}
    for group in (TAG + "Stone", TAG + "Details"):
        if not (SRC / (group + ".glb")).is_file():
            continue  # every model of the map is in the shared library
        doc, blob = base.read_glb(SRC / (group + ".glb"))
        size = scales(doc, blob)
        def build(item):
            index, m = item
            name = m["name"]
            if SKIP.search(name) or "emissiveTexture" in m or index not in size \
                    or "baseColorTexture" not in m["pbrMetallicRoughness"]:  # shared library
                return name
            row = layer(doc, blob, m, group, size[index])
            row.update(cutoff=None, soft=False, second=None)
            if m.get("alphaMode") == "MASK":
                a = np.asarray(base.image(doc, blob, m["pbrMetallicRoughness"]["baseColorTexture"]["index"]).convert("RGBA"))
                row["cutoff"] = m.get("alphaCutoff", .5)
                # Painted shadows: black, faded by alpha. A hard cut turned
                # them into black patches, so they are dithered instead.
                seen = a[a[..., 3] > 64][:, :3]
                row["soft"] = bool(len(seen) and seen.mean() < 4)
            if name[2:] in blends:
                d2, b2, m2 = second[blends[name[2:]]]
                row["second"] = layer(d2, b2, m2, TAG + "Blend", size[index])
                row["name"] = name + "_Blend"
            return row

        with ThreadPoolExecutor(3) as pool:
            for row in pool.map(build, enumerate(doc["materials"])):
                (skipped if isinstance(row, str) else materials).append(row)
    for kind in ("stone", "wood", "metal"):
        base.detail(kind).save(OUT / ("detail_%s.png" % kind))
    for key, im in pictures.items():
        name = Path(key).name.lower()
        picture_detail(im).save(OUT / ("detail_%s.png" % name))
        if any(name + "_turned" in (r["detail"], (r["second"] or {}).get("detail")) for r in materials):
            picture_detail(im.transpose(Image.Transpose.ROTATE_90)).save(OUT / ("detail_%s_turned.png" % name))
    base.macro().save(OUT / "macro.png")
    volume = base.floors(SRC / (TAG + "Stone.glb"), OUT, (200., 200., 40.))
    (OUT / "spec.json").write_text(json.dumps(dict(
        materials=materials, floor=volume,
        details=sorted(p.stem[7:] for p in OUT.glob("detail_*.png"))), indent=1))
    counts = {k: [r["texture"].replace("generic_", "") for r in materials if r["kind"] == k] for k in CLASSES}
    for k, v in counts.items():
        print(k, len(v), " ".join(v))
    print("no material file", " ".join(r["texture"] for r in materials if not r["known"]))
    print("skipped", " ".join(skipped))
    print(TAG + "Look exported", len(materials), volume, flush=True)


if __name__ == "__main__":
    main()
