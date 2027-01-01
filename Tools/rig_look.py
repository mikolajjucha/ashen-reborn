"""Optional RIG1 geometry and original VPK materials for UE. Run in Private."""
from collections import defaultdict
from pathlib import Path
import argparse
import json
import struct
import numpy as np
from PIL import Image, ImageFilter

from rig_export import OUT as SOURCE, MODELS, RAGDOLLS, L01_MODELS, parse_rig, mesh, model, get

OUT = SOURCE.with_name("L00RigLook")


def unit(x):
    return x / max(np.linalg.norm(x), 1e-8)


def subdivide(rig, stem):
    """Split only curved manifold edges. Match topology across UV islands.

    Endpoints are never relaxed. Use the midpoint of a cubic Hermite curve
    tangent to the endpoint normals. One position and set of influences per
    welded edge, but separate UVs and shading vertices for each island.
    """
    v = rig["verts"]
    p, n = v[:, :3].astype(float), v[:, 3:6].astype(float)
    ids = rig["bone_idx"]
    # Small arcs around a skull or a knuckle matter more than long folds
    # on the torso. Anatomical names still work on a renumbered fragment.
    threshold = []
    for bone, _, _ in rig["bones"]:
        bone = bone.lower()
        if "head" in bone or "neck" in bone:
            threshold.append(.018)
        elif "hand" in bone or "finger" in bone or "thumb" in bone:
            threshold.append(.024 if stem in ("player_basic", "first_basic") else .043)
        elif "shoulder" in bone or "collar" in bone:
            threshold.append(.052)
        else:
            threshold.append(.065 if stem in ("player_basic", "first_basic") else .105)
    limits = np.array(threshold)[ids[np.arange(len(v)), rig["weights"].argmax(axis=1)]]
    weld = np.unique(np.rint(p * 1000).astype(int), axis=0, return_inverse=True)[1].ravel()
    sides = defaultdict(list)
    for tri in rig["indices"].reshape(-1, 3).tolist():
        for i in range(3):
            a, b, c = tri[i], tri[i-2], tri[i-1]
            if weld[a] > weld[b]:
                a, b = b, a
            sides[weld[a], weld[b]].append((a, b, c))

    def influences(a):
        return {k: w for k, w in zip(ids[a], v[a, 9:]) if w > 0}

    def key(a, b):
        return (a, b) if a < b else (b, a)

    split, extra = {}, []
    for edge in sides.values():
        if len(edge) != 2 or stem == "sword_short":
            continue
        (a, b, c), (d, e, f) = edge
        delta = p[b] - p[a]
        length = np.linalg.norm(delta)
        if length < .2 or n[a] @ n[b] < .32 or n[a] @ n[b] > .985:
            continue
        # Reject hard edges, foldovers, narrow slivers and material breaks.
        if n[a] @ n[d] < .985 or n[b] @ n[e] < .985:
            continue
        offset = ((delta @ n[b]) * n[b] - (delta @ n[a]) * n[a]) / 8
        bend = np.linalg.norm(offset)
        limit = min(limits[a], limits[b])
        if bend < limit:
            continue
        h = np.cross(delta, p[c] - p[a])
        j = np.cross(p[f] - p[a], delta)
        if unit(h) @ unit(j) < .57:
            continue
        lift = min(.16, .105 * length, .22 * min(np.linalg.norm(h), np.linalg.norm(j)) / length, bend)
        if lift < limit:
            continue
        wa, wb = influences(a), influences(b)
        if wa != influences(d) or wb != influences(e):
            continue
        bones = sorted(wa.keys() | wb.keys())
        if len(bones) > 4:
            continue
        pos = .5 * (p[a] + p[b]) + offset * (lift / bend)
        for x, y, _ in edge:
            if key(x, y) in split:
                continue
            row = np.zeros(13, dtype="<f4")
            row[:3], row[3:6], row[6:8] = pos, unit(n[x] + n[y]), .5 * (v[x, 6:8] + v[y, 6:8])
            row.view("u1")[32:32+len(bones)] = bones
            row[9:9+len(bones)] = [.5 * (wa.get(i, 0) + wb.get(i, 0)) for i in bones]
            split[key(x, y)] = len(v) + len(extra)
            extra.append(row)

    triangles, parts = [], []
    for material, start, count in rig["sections"]:
        first = len(triangles)
        for tri in rig["indices"][start:start+count].reshape(-1, 3).tolist():
            mid = [split.get(key(tri[i], tri[i-2])) for i in range(3)]
            total = sum(m is not None for m in mid)
            if total == 0:
                triangles.append(tri)
                continue
            if total == 3:
                for i in range(3):
                    triangles.append([tri[i], mid[i], mid[i-1]])
                triangles.append(mid)
                continue
            # Rotate so that AB is split, CA isn't. Pick the shorter
            # diagonal of the remaining quad for a two-edge split.
            i = next(i for i in range(3) if mid[i] and not mid[i-1])
            a, b, c = tri[i:] + tri[:i]
            x, y = mid[i], mid[i-2]
            if not y:
                triangles.extend([[a, x, c], [x, b, c]])
            else:
                triangles.append([x, b, y])
                if np.linalg.norm(p[a] - extra[y-len(v)][:3]) < np.linalg.norm(p[c] - extra[x-len(v)][:3]):
                    triangles.extend([[a, x, y], [a, y, c]])
                else:
                    triangles.extend([[a, x, c], [x, y, c]])
        parts.append((material, first * 3, (len(triangles) - first) * 3))
    ends = np.array(list(split), dtype=int).reshape(-1, 2)
    return np.vstack([v, *extra]), np.asarray(triangles, dtype="<u4"), parts, ends


def geometry(path):
    rig = parse_rig(path)
    write(rig, path.name, *subdivide(rig, path.stem)[:3])


def write(rig, file, verts, indices, parts):
    nb = len(rig["bones"])
    data = b"RIG1" + struct.pack("<7I", 1, nb, len(verts), indices.size, len(parts), 0, 0)
    data += rig["data"][32:32+84*nb] + verts.tobytes() + indices.tobytes()
    data += b"".join(struct.pack("<64sII", name.encode("latin1"), first, count)
                     for name, first, count in parts)
    tmp = OUT / (file + ".part")
    tmp.write_bytes(data)
    tmp.replace(OUT / file)
    print(file, len(rig["verts"]), len(verts), len(indices))


def texture(params, name):
    return mesh.decode(get("mm/materials/" + mesh._cleanpath(params[name]) + ".vtf"))


def pack(rgb):
    return Image.fromarray(np.uint8(np.clip(rgb * 255 + .5, 0, 255)))


METALS = {"necroguard_full", "wp_sword_short"}


def metal_maps(name, normal):
    """Match the legacy UE base-color texture. Use VPK alpha for reflections."""
    from l00_look_mats import read_glb, image

    doc, blob = read_glb(SOURCE.parent / "assets" / "Actors.glb")
    mat = next(m for m in doc["materials"] if m["name"] == "M_Local_" + name)
    index = mat["pbrMetallicRoughness"]["baseColorTexture"]["index"]
    diffuse = image(doc, blob, index).convert("RGB")
    # The MI references the existing UE diffuse asset directly. This local
    # copy is the same unaltered GLB image, for inspection and mask derivation.
    diffuse.save(OUT / (name + "_D.png"))
    rgb = np.asarray(diffuse.resize(normal.size, Image.Resampling.BILINEAR), np.float32) / 255.
    gold = np.clip((rgb[:, :, 0] - rgb[:, :, 2] - .025) / .11, 0, 1)
    gloss = np.asarray(normal.getchannel("A").filter(ImageFilter.GaussianBlur(.8)), np.float32) / 255.
    raw = normal.convert("RGB")
    xy = np.asarray(raw, np.float32)[:, :, :2] / 127.5 - 1
    if name == "necroguard_full":
        # Small loops in the mail are already painted into the diffuse.
        # Limit the relief at high variance and leave broad bevels intact.
        low = np.asarray(raw.filter(ImageFilter.GaussianBlur(1.25)), np.float32)[:, :, :2] / 127.5 - 1
        detail = np.linalg.norm(xy - low, axis=2)
        variance = np.asarray(pack(np.minimum(1, detail * 2)).filter(ImageFilter.GaussianBlur(3)), np.float32) / 255.
        xy = .68 * low + (.52 - .38 * variance[:, :, None]) * (xy - low)
        metal = .68 + .085 * gold
        rough = np.clip(.46 - .21 * gloss - .036 * gold + .20 * variance, .28, .64)
    else:
        # Keep the handle matte. The colder strip of the blade and the
        # warmer crossguard have different lobe widths, not different dyes.
        polished = np.clip(gloss * 4, 0, 1)
        metal = .06 + polished * (.62 + .065 * gold)
        rough = .74 - polished * (.28 + .16 * gloss - .045 * gold)
        xy *= .83
    z = np.sqrt(np.maximum(0, 1 - (xy * xy).sum(axis=2)))
    pack(.5 * np.dstack((xy, z)) + .5).save(OUT / (name + "_N.png"))
    pack(np.dstack((metal, rough, np.zeros_like(rough)))).save(OUT / (name + "_M.png"))


LINEN = np.array([.299, .587, .114], np.float32)


def grain(size, kind):
    """Tileable height of a close look: pores and creases of leather, or threads of cloth."""
    from l00_look_mats import blur, noise
    edge = max(size)
    if kind == "cloth":
        y, x = np.mgrid[:edge, :edge] * (2 * np.pi * (edge // 6) / edge)
        h = np.where(np.sin(x / 2) * np.sin(y / 2) > 0, np.abs(np.sin(x)), np.abs(np.sin(y))) - .6
        h = h + .35 * noise(edge, .8, 311, low=24)
    else:
        cells = np.abs(noise(edge, .9, 312, low=70)) + .6 * np.abs(noise(edge, .9, 313, low=140))
        h = -np.exp(-cells * 3.2) * 1.5 + .25 * noise(edge, 1.2, 314, low=16)
    h = blur(h, .7)
    h = (h - h.mean()) / max(h.std(), 1e-6)
    return np.float32(h[:size[1], :size[0]])


def refine(name, rgb, normal, gloss):
    """Twice the texels with leather or cloth grain, sane colour, real metal and roughness."""
    size = (rgb.shape[1] * 2, rgb.shape[0] * 2)
    big = lambda a: np.asarray(Image.fromarray(np.float32(a)).resize(size, Image.Resampling.BICUBIC))
    rgb = np.clip(np.stack([big(rgb[..., k]) for k in range(3)], -1), 0, 1)
    soft = np.asarray(pack(rgb).filter(ImageFilter.GaussianBlur(2.2)), np.float32) / 255.
    rgb = np.clip(rgb + .7 * (rgb - soft), 0, 1)
    gloss = np.clip(big(gloss), 0, 1)
    n = np.asarray(normal.convert("RGB").resize(size, Image.Resampling.BICUBIC), np.float32) / 127.5 - 1
    lum = rgb @ LINEN
    top, low = rgb.max(-1), rgb.min(-1)
    sat = (top - low) / np.maximum(top, .05)
    ramp = lambda v, a, b: np.clip((v - a) / (b - a), 0, 1)
    red, green, blue = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    skin = np.zeros_like(lum)
    if name == "phenrig":
        h, w = lum.shape
        yy, xx = np.mgrid[:h, :w] / float(h)
        # Places of the picture: head and hair, the hands at the right edge.
        body = ((yy < .30) & (xx < .335)) | ((xx > .845) & (yy > .60) & (yy < .85))
        skin = body * ramp(red - blue, .06, .2) * ramp(lum, .22, .4)
        cloth = ~body
        gold = cloth * ramp(red - blue, .16, .32) * ramp(green / np.maximum(red, .05), .62, .76) * ramp(lum, .2, .35)
        gold = np.asarray(pack(gold).filter(ImageFilter.GaussianBlur(.8)), np.float32) / 255.
        threads, pores = grain(size, "cloth"), grain(size, "leather")
        h = np.where(cloth, threads, pores * .45)
        strength = np.where(cloth, .16, .07) * (1 - .6 * gold)
        metal = .75 * gold
        rough = np.where(cloth, .86 - .12 * gloss, .60 - .12 * gloss) * (1 - gold) + gold * (.44 - .1 * gloss)
        tone = np.where(cloth, .05, .02)
        # White cloth of a robe is about half as bright as paint; red was neon.
        keep = np.where(cloth, .62 / (1 + .55 * lum ** 2), .60 / (1 + .35 * lum ** 2))
        grey = np.where(cloth, .16, .05) * (1 - gold)
    else:
        # Plates and rivets are the grey green parts, leather all the rest.
        plate = ramp(green - red, -.05, .02) * ramp(lum, .16, .3) * (name == "player_leather_1")
        plate = np.asarray(pack(plate).filter(ImageFilter.GaussianBlur(1.5)), np.float32) / 255.
        h = grain(size, "leather")
        strength = .20 * (1 - .75 * plate)
        metal = .8 * plate
        worn = ramp(lum, .22, .5)
        rough = (.74 - .24 * gloss - .14 * worn + .05 * h.clip(-1, 1)) * (1 - plate) + plate * (.5 - .15 * gloss)
        tone = .07 * (1 - plate)
        keep = .92 / (1 + .35 * lum ** 2)
        grey = .42 + .35 * plate
    rgb = rgb * keep[..., None]
    rgb = rgb + grey[..., None] * ((rgb @ LINEN)[..., None] * np.array([1.06, 1., .90]) - rgb)
    rgb = rgb * (1 + tone * h.clip(-2, 2))[..., None]
    gy, gx = (np.roll(h, -1, 0) - np.roll(h, 1, 0)) / 2, (np.roll(h, -1, 1) - np.roll(h, 1, 1)) / 2
    xy = n[..., :2] * 1.15 - np.stack([gx, gy], -1) * strength[..., None]
    z = np.sqrt(np.maximum(.05, 1 - (xy * xy).sum(-1)))
    out = np.dstack((xy, z))
    out /= np.linalg.norm(out, axis=-1, keepdims=True)
    return rgb, pack(out * .5 + .5), np.dstack((metal, np.clip(rough, .3, .95), skin))


def material(name, params):
    # Read the original VMT rather than a loose override without bump maps.
    base = texture(params, "$basetexture")
    eye = "eyeball" in name
    if eye:
        iris = texture(params, "$iris").resize((42, 42), Image.Resampling.LANCZOS)
        base.alpha_composite(iris, (11, 13))
    normal = texture(params, "$bumpmap") if "$bumpmap" in params else Image.new("RGBA", base.size, (128, 128, 255, 0))
    if name in METALS:
        metal_maps(name, normal)
        return "opaque"
    n = np.asarray(normal.resize(base.size), np.float32) / 255.
    gloss = n[:, :, 3] if params.get("$normalmapalphaenvmapmask") == "1" else np.zeros(n.shape[:2])
    rgb = np.asarray(base.convert("RGB"), np.float32) / 255.
    lum = rgb @ np.array([.299, .587, .114], np.float32)
    metal = skin = np.zeros_like(gloss)
    rough = .8 - .22 * gloss - .08 * lum
    if not eye and (name in ("phenrig", "zombie01") or "zombie" in name or "cyclope" in name):
        # Undead flesh gets the zombie treatment: subsurface mask from the
        # red-blue spread and roughness off the original gloss, no blur.
        skin = np.clip((rgb[:, :, 0] - rgb[:, :, 2]) * 3, 0, 1)
        if name != "phenrig":
            skin = .35 + .65 * skin
        rough = .77 - .11 * skin - .28 * gloss
    elif eye:
        rough = .21 + .05 * lum
    elif name == "player_leather_2":
        # Compress sleeve highlights without changing hue in the shadows.
        rgb = rgb * (.84 / (1 + .58 * lum[:, :, None] ** 2))
    fine = None
    if name == "phenrig" or name.startswith("player_"):
        rgb, fine, maps = refine(name, rgb, normal.resize(base.size), gloss)
        metal, rough, skin = maps[..., 0], maps[..., 1], maps[..., 2]
        name += "_fine"             # the plain ones stay for RB_RIG_FINE=0
    diffuse = pack(rgb)
    masked = params.get("$alphatest") == "1" and base.getextrema()[3][0] < 128
    if masked:
        diffuse.putalpha(base.getchannel("A").resize(diffuse.size, Image.Resampling.BICUBIC))
    diffuse.save(OUT / (name + "_D.png"))
    (fine or normal.convert("RGB")).save(OUT / (name + "_N.png"))
    pack(np.dstack((metal, rough, skin))).save(OUT / (name + "_M.png"))
    return "masked" if masked else "skin" if np.any(skin) else "opaque"


# Had a look of their own before the relief; RB_SKIN_FINE=0 brings it back. The
# others go back to the plain .rig and its texture.
PLAIN = ("npc_cyclope_undead",)


def relief_kind(bare):
    if any(k in bare for k in ("cyclope", "zombie", "ghoul")):
        return "flesh"
    return "armour" if "guard" in bare else "people"


def fine(file, surfaces, ready=None):
    """<model>_fine.rig and <material>_fine maps: relief, pores, wet and dry (rig_relief.py).

    The vertices follow the height of their material; <model>_fine.ends.npy names
    the two parents of every added vertex for flex_export.py. RB_SKIN_FINE=0: as before.
    ready: heights of a whole body, for its cut pieces (same material, no new maps).
    """
    import rig_relief as relief
    rig = parse_rig(file)
    tall = float(np.ptp(rig["verts"][:, 2])) * 2.54
    spec, heights, kinds, still = {}, dict(ready or {}), {}, []
    kinds.update({name: relief_kind(name.split("__")[-1]) for name in heights})
    for name, first, count in rig["sections"]:
        bare = name.split("__")[-1]
        if "eyeball" in bare:
            p = rig["verts"][np.unique(rig["indices"][first:first + count]), :3].astype(float)
            centre = (p.min(0) + p.max(0)) / 2
            still.append((centre, np.ptp(p, axis=0).max() / 2))
            continue
        if name in kinds:
            continue
        rgb, normal, gloss, alpha = surfaces[name]
        kinds[name] = kind = relief_kind(bare)
        got = relief.maps(rig, name, rgb, normal, gloss, kind, OUT / (name + "_2x.png"))
        heights[name] = got["H"]
        picture = Image.fromarray(got["D"])
        if alpha is not None:
            picture.putalpha(alpha.resize(picture.size, Image.Resampling.BICUBIC))
        picture.save(OUT / (name + "_fine_D.png"))
        Image.fromarray(got["N"]).save(OUT / (name + "_fine_N.png"))
        Image.fromarray(got["M"]).save(OUT / (name + "_fine_M.png"))
        t = rig["indices"][first:first + count].reshape(-1, 3)
        p, uv = rig["verts"][t, :3].astype(float), rig["verts"][t, 6:8].astype(float)
        a, b = uv[:, 1] - uv[:, 0], uv[:, 2] - uv[:, 0]
        flat = np.abs(a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0])
        area = np.linalg.norm(np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0]), axis=1)
        # The whole picture in tiles of the pores, across and down.
        tiles = np.sqrt(area.sum() / flat.sum() * np.array([rgb.shape[1] / rgb.shape[0], rgb.shape[0] / rgb.shape[1]]))
        o = relief.KINDS[kind]
        spec[name + "_fine"] = dict(kind="flesh" if alpha is None else "fleshmask", pore=o["pore"],
                                    tile=[max(1, round(x * 2.54 / (relief.KINDS[kind]["tile"] * tall / 100))) for x in tiles])
    verts, indices, parts, ends = subdivide(rig, file.stem)
    verts, indices, parts, ends = relief.displace(verts, indices, parts, ends, heights, kinds, still, relief.thickness(rig))
    write(rig, file.stem + "_fine.rig", verts, indices, parts)
    np.save(OUT / (file.stem + "_fine.ends.npy"), ends.astype("<i4"))
    if not (OUT / "skin_detail.png").is_file():
        relief.detail(OUT / "skin_detail.png")
    return spec, heights


def source_maps(params):
    """Colour, normal, gloss and cut-out of the VMT, all at the size of the colour."""
    base = texture(params, "$basetexture")
    normal = texture(params, "$bumpmap") if "$bumpmap" in params else Image.new("RGBA", base.size, (128, 128, 255, 0))
    n = np.asarray(normal.convert("RGBA").resize(base.size, Image.Resampling.BICUBIC), np.float32) / 255.
    gloss = n[..., 3] if params.get("$normalmapalphaenvmapmask") == "1" else np.zeros(n.shape[:2], np.float32)
    cut = params.get("$alphatest") == "1" and base.getextrema()[3][0] < 128
    return np.asarray(base.convert("RGB"), np.float32) / 255., n[..., :3], gloss, base.getchannel("A") if cut else None


def chapter(models):
    """Same road for chapter rigs: subdivided geometry and VMT materials.

    Section names there are "<stem>__<material>"; the VMT is named by the
    bare material, the UE instance by the full section name (AshenRig.h).
    """
    global OUT
    source = SOURCE.with_name("L01Rig")
    OUT = SOURCE.with_name("L01RigLook")
    OUT.mkdir(exist_ok=True)
    saved = OUT / "spec.json"
    spec = json.loads(saved.read_text()) if saved.is_file() else {}
    for path in L01_MODELS:
        if not any(m in path for m in models.split(",")):
            continue
        file = Path(path).stem + ".rig"
        plain = Path(path).stem in PLAIN
        if plain:
            geometry(source / file)
        obj = model.data(path)
        surfaces = {}
        for name, _, _ in parse_rig(source / file)["sections"]:
            if name in surfaces:
                continue
            bare = name.split("__")[-1]
            vmt = "mm/materials/" + mesh._cleanpath(obj[4][0] + "/" + bare) + ".vmt"
            params = mesh._parse_vmt(get(vmt).decode("latin1"))[1]
            if plain:
                spec[name] = material(name, params)
            surfaces[name] = source_maps(params) if "eyeball" not in name else None
        spec.update(fine(source / file, surfaces)[0])
    (OUT / "spec.json").write_text(json.dumps(spec, indent=2))


def undead():
    """The same relief for the zombies of L00, whole and cut (one material)."""
    saved = OUT / "spec.json"
    spec = json.loads(saved.read_text())
    heights = None
    for path in sorted((SOURCE).glob("npc_undead*.rig"), key=lambda p: len(p.stem)):
        if heights is None:
            obj = model.data(next(m for m in [*MODELS, *RAGDOLLS] if Path(m).stem == path.stem))
            vmt = "mm/materials/" + mesh._cleanpath(obj[4][0] + "/zombie01") + ".vmt"
            more, heights = fine(path, {"zombie01": source_maps(mesh._parse_vmt(get(vmt).decode("latin1"))[1])})
            spec.update(more)
        else:
            fine(path, {}, heights)
    saved.write_text(json.dumps(spec, indent=2))


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument("--people-only", action="store_true", help="Update only the textures of Phenrig and the player's body")
    cli.add_argument("--metal-only", action="store_true", help="Update only guard and sword maps")
    cli.add_argument("--l01", action="store_true", help="Chapter L01 models (Private/L01Rig -> L01RigLook)")
    cli.add_argument("--models", default="cyclope", help="Parts of model names for --l01, with commas")
    cli.add_argument("--undead", action="store_true", help="Relief for the zombies of L00 (npc_undead and its pieces)")
    args = cli.parse_args()
    if args.undead:
        undead()
        return
    if args.l01:
        chapter(args.models)
        return
    OUT.mkdir(exist_ok=True)
    if args.metal_only:
        for directory, name in (("npc_necroguard", "necroguard_full"), ("wp_sword_short", "wp_sword_short")):
            key = f"mm/materials/models/{directory}/{name}.vmt"
            material(name, mesh._parse_vmt(get(key).decode("latin1"))[1])
        return
    if args.people_only:
        spec = json.loads((OUT / "spec.json").read_text())
        done = set()
        for path in MODELS[:6]:
            obj = model.data(path)
            for name, _, _ in parse_rig(SOURCE / (Path(path).stem + ".rig"))["sections"]:
                if name not in done and (name == "phenrig" or name.startswith("player_")):
                    done.add(name)
                    vmt = "mm/materials/" + mesh._cleanpath(obj[4][0] + "/" + name) + ".vmt"
                    spec[name + "_fine"] = material(name, mesh._parse_vmt(get(vmt).decode("latin1"))[1])
                    print(name, spec[name + "_fine"])
        (OUT / "spec.json").write_text(json.dumps(spec, indent=2))
        return
    spec = {}
    for path in [*MODELS[:6], *RAGDOLLS]:
        file = Path(path).stem + ".rig"
        geometry(SOURCE / file)
        if path in RAGDOLLS:
            continue
        obj = model.data(path)
        for name, _, _ in parse_rig(SOURCE / file)["sections"]:
            if name in spec:
                continue
            vmt = "mm/materials/" + mesh._cleanpath(obj[4][0] + "/" + name) + ".vmt"
            params = mesh._parse_vmt(get(vmt).decode("latin1"))[1]
            kind = material(name, params)
            spec[name] = kind
            if (OUT / (name + "_fine_D.png")).is_file():
                spec[name + "_fine"] = kind
    (OUT / "spec.json").write_text(json.dumps(spec, indent=2))


if __name__ == "__main__":
    main()
