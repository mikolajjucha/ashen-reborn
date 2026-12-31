"""Optional RIG1 geometry and original VPK materials for UE. Run in Private."""
from collections import defaultdict
from pathlib import Path
import argparse
import json
import struct
import numpy as np
from PIL import Image, ImageFilter

from rig_export import OUT as SOURCE, MODELS, RAGDOLLS, parse_rig, mesh, model, get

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
    return np.vstack([v, *extra]), np.asarray(triangles, dtype="<u4"), parts


def geometry(path):
    rig = parse_rig(path)
    verts, indices, parts = subdivide(rig, path.stem)
    nb = len(rig["bones"])
    data = b"RIG1" + struct.pack("<7I", 1, nb, len(verts), indices.size, len(parts), 0, 0)
    data += rig["data"][32:32+84*nb] + verts.tobytes() + indices.tobytes()
    data += b"".join(struct.pack("<64sII", name.encode("latin1"), first, count)
                     for name, first, count in parts)
    tmp = OUT / (path.name + ".part")
    tmp.write_bytes(data)
    tmp.replace(OUT / path.name)
    print(path.stem, len(rig["verts"]), len(verts), len(indices))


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


def material(name, params):
    # Read the original VMT rather than a loose override without bump maps.
    base = texture(params, "$basetexture")
    eye = name.startswith("eyeball")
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
    if name in ("phenrig", "zombie01"):
        skin = np.clip((rgb[:, :, 0] - rgb[:, :, 2]) * 3, 0, 1)
        if name == "zombie01":
            skin = .35 + .65 * skin
        rough = .77 - .11 * skin - .28 * gloss
    elif eye:
        rough = .21 + .05 * lum
    elif name == "player_leather_2":
        # Compress sleeve highlights without changing hue in the shadows.
        rgb = rgb * (.84 / (1 + .58 * lum[:, :, None] ** 2))
    diffuse = pack(rgb)
    masked = params.get("$alphatest") == "1" and base.getextrema()[3][0] < 128
    if masked:
        diffuse.putalpha(base.getchannel("A"))
    diffuse.save(OUT / (name + "_D.png"))
    normal.convert("RGB").save(OUT / (name + "_N.png"))
    pack(np.dstack((metal, rough, skin))).save(OUT / (name + "_M.png"))
    return "masked" if masked else "skin" if np.any(skin) else "opaque"


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument("--metal-only", action="store_true", help="Update only guard and sword maps")
    args = cli.parse_args()
    OUT.mkdir(exist_ok=True)
    if args.metal_only:
        for directory, name in (("npc_necroguard", "necroguard_full"), ("wp_sword_short", "wp_sword_short")):
            key = f"mm/materials/models/{directory}/{name}.vmt"
            material(name, mesh._parse_vmt(get(key).decode("latin1"))[1])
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
            spec[name] = material(name, params)
    (OUT / "spec.json").write_text(json.dumps(spec, indent=2))


if __name__ == "__main__":
    main()
