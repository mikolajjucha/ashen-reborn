"""L00Look: roughness/cavity/wetness masks from the game's own textures.

Run from Private/ after ./ashen l00-materials. Reads L00Materials/*.glb, never
changes or enlarges a game texture. Writes only L00Look/: one mask per material
(R cavity, G roughness, B wetness susceptibility, A metalness), procedural
detail and noise maps, a floor proximity atlas and spec.json.
"""
import io
import json
import re
import struct
from pathlib import Path

import numpy as np
from PIL import Image

SRC = Path("L00Materials")
OUT = Path("L00Look")
# Class settings: base roughness, cavity, raised, brightness, min, max, wet,
# AO, normal strength, detail name, detail normal, detail tone, tile in cm.
CLASSES = dict(
    stone=(.69, .17, .18, .07, .46, .90, 1.0, .40, 1.25, "stone", .30, .045, 70),
    plaster=(.82, .09, .07, .04, .64, .92, .6, .30, 1.15, "stone", .18, .025, 55),
    wood=(.66, .16, .06, .12, .46, .86, .35, .45, 1.15, "wood", .25, .04, 45),
    metal=(.47, .14, .08, .12, .32, .74, 0.0, .35, 1.0, "metal", .20, .035, 40),
    prop=(.76, .10, .06, .06, .55, .90, .15, .40, 1.0, "stone", .12, .02, 45),
)


def read_glb(path):
    data = path.read_bytes()
    size = struct.unpack_from("<I", data, 12)[0]
    doc = json.loads(data[20:20 + size])
    return doc, data[28 + size:]


def image(doc, blob, texture):
    view = doc["bufferViews"][doc["images"][doc["textures"][texture]["source"]]["bufferView"]]
    start = view.get("byteOffset", 0)
    return Image.open(io.BytesIO(blob[start:start + view["byteLength"]]))


def blur(a, sigma):
    # Periodic, like the tiling textures themselves.
    fy = np.fft.fftfreq(a.shape[0])[:, None]
    fx = np.fft.rfftfreq(a.shape[1])[None, :]
    g = np.exp(-2 * (np.pi * sigma) ** 2 * (fx * fx + fy * fy))
    return np.fft.irfft2(np.fft.rfft2(a) * g, a.shape)


def height(normal):
    """Frankot-Chellappa integration of a glTF (+Y up) normal map."""
    n = normal * 2 - 1
    nz = np.maximum(n[..., 2], .2)
    p, q = -n[..., 0] / nz, n[..., 1] / nz
    wy = 2 * np.pi * np.fft.fftfreq(p.shape[0])[:, None]
    wx = 2 * np.pi * np.fft.fftfreq(p.shape[1])[None, :]
    d = wx * wx + wy * wy
    d[0, 0] = 1
    z = (-1j * wx * np.fft.fft2(p) - 1j * wy * np.fft.fft2(q)) / d
    z[0, 0] = 0
    return np.real(np.fft.ifft2(z))


def unit(a, floor):
    return a / max(float(a.std()), floor)


def step(a, lo, hi):
    t = np.clip((a - lo) / (hi - lo), 0, 1)
    return t * t * (3 - 2 * t)


def classify(name, orm):
    rough, metal = np.median(orm[..., 1]), np.median(orm[..., 2])
    low = name.lower()
    if metal > 100 or "metal" in low:
        return "metal"
    if re.search("wood|parquet|plank|barrel", low) or (orm.shape[0] <= 16 and rough == 215):
        return "wood"
    if "plaster" in low:
        return "plaster"
    if "localtex" in low or "fitting" in low:
        return "prop"
    return "stone"


def stone_props(doc):
    """Props whose name says metal ("cr_plate") but which are carved stone."""
    paths = json.loads((SRC / "props.json").read_text())["paths"]
    meshes = {v for k, v in paths.items() if "/cr_plate/" in k}
    return {doc["materials"][q["material"]]["name"]
            for m in doc["meshes"] if m["name"] in meshes for q in m["primitives"]}


def mask(diffuse, normal, orm, kind):
    base, cav_k, top_k, bright_k, lo, hi, wet_k = CLASSES[kind][:7]
    size = [min(s, 1024) for s in diffuse.size]
    rgb = np.asarray(diffuse.convert("RGB").resize(size, Image.Resampling.BOX), float) / 255
    lum = rgb @ [.299, .587, .114]
    nm = np.asarray(normal.convert("RGB").resize(size, Image.Resampling.BILINEAR), float) / 255
    h = height(nm)
    radius = max(size) / 48
    dh = unit(h - blur(h, radius), .3)
    dl = unit(lum - blur(lum, radius), .02)
    cavity = step(-.65 * dh - .55 * dl, .25, 1.9)
    raised = step(dh, .3, 2.0)
    broad = step(-unit(blur(lum, radius) - lum.mean(), .03), .2, 1.8)
    rough = base + cav_k * cavity - top_k * raised - bright_k * np.clip(dl, -1.5, 1.5) * .7
    rough = np.clip(rough, lo, hi)
    wet = np.clip(.7 * cavity + .55 * broad, 0, 1)
    metal = np.median(orm[..., 2]) / 255 if kind == "metal" else 0
    if kind == "metal":
        # Dark rusted patches are dull and less metallic than worn edges.
        rust = step(-dl, 0, 1.5)
        metal = np.clip(max(metal, .6) * (1 - .45 * rust), 0, 1)
    out = np.stack([cavity, rough, wet, np.broadcast_to(metal, lum.shape)], -1)
    return Image.fromarray(np.uint8(np.clip(out, 0, 1) * 255 + .5), "RGBA")


def noise(size, beta, seed, stretch=1.0, low=1.0):
    """Tileable spectral noise with zero mean and unit deviation."""
    rng = np.random.default_rng(seed)
    fy = np.fft.fftfreq(size)[:, None] * size
    fx = np.fft.fftfreq(size)[None, :] * size
    f = np.sqrt((fx * stretch) ** 2 + (fy / stretch) ** 2)
    amp = np.where(f >= low, np.maximum(f, 1.0) ** -beta, 0)
    a = np.real(np.fft.ifft2(np.fft.fft2(rng.standard_normal((size, size))) * amp))
    return (a - a.mean()) / a.std()


def detail(kind):
    """RG tangent normal, B tone around 0.5."""
    n = 512
    if kind == "stone":
        h = noise(n, 1.3, 11, low=6) - 1.6 * step(noise(n, 1.0, 12, low=20), 1.1, 2.4)
    elif kind == "wood":
        h = noise(n, 1.1, 21, stretch=3.0, low=5) + .4 * noise(n, .8, 22, low=30)
    else:
        h = .6 * noise(n, 1.4, 31, low=8) - 1.8 * step(noise(n, .7, 32, low=25), 1.4, 2.6)
    h = blur(h, .7)
    gx = (np.roll(h, -1, 1) - np.roll(h, 1, 1)) / 2
    gy = (np.roll(h, -1, 0) - np.roll(h, 1, 0)) / 2
    scale = .28 / max(np.sqrt(gx * gx + gy * gy).mean(), 1e-6)
    tone = np.clip(.5 + .2 * unit(h, 1e-6), 0, 1)
    out = np.stack([np.clip(.5 - .5 * gx * scale, 0, 1), np.clip(.5 - .5 * gy * scale, 0, 1),
                    tone], -1)
    return Image.fromarray(np.uint8(out * 255 + .5), "RGB")


def macro():
    bands = [np.clip(.5 + .2 * noise(256, 1.9, s, low=2), 0, 1) for s in (41, 42, 43)]
    return Image.fromarray(np.uint8(np.stack(bands, -1) * 255 + .5), "RGB")


def floors(path=None, out_dir=None, cell=(100., 100., 40.)):
    """How close a point is above a floor, as slices of a volume in one atlas."""
    doc, blob = read_glb(path or SRC / "L00Stone.glb")

    def read(index):
        a = doc["accessors"][index]
        v = doc["bufferViews"][a["bufferView"]]
        kind = {5126: "<f4", 5125: "<u4", 5123: "<u2"}[a["componentType"]]
        width = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}[a["type"]]
        start = v.get("byteOffset", 0) + a.get("byteOffset", 0)
        return np.frombuffer(blob, kind, a["count"] * width, start).reshape(-1, width)

    tris = []
    for mesh in doc["meshes"]:
        for part in mesh["primitives"]:
            p = read(part["attributes"]["POSITION"])
            ind = read(part["indices"]).ravel() if "indices" in part else np.arange(len(p))
            # glTF metres (y up) to UE centimetres (z up), as Interchange does.
            tris.append(p[ind.reshape(-1, 3)][..., [0, 2, 1]] * 100.0)
    tris = np.concatenate(tris)
    cross = np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0])
    length = np.linalg.norm(cross, axis=1)
    # The axis swap mirrors the winding, so up-facing floors point down here.
    up = (length > 1) & (-cross[:, 2] > .7 * length)
    lo = tris.reshape(-1, 3).min(0) - 1
    hi = tris.reshape(-1, 3).max(0) + 1
    cell = np.array(cell)
    cells = np.ceil((hi - lo) / cell).astype(int) + 1
    top = np.full(cells[::-1], -1e9)  # [z, y, x]: floor height in that voxel
    for t in tris[up]:
        edge = max(np.linalg.norm(t[1] - t[0]), np.linalg.norm(t[2] - t[0]),
                   np.linalg.norm(t[2] - t[1]))
        k = max(2, int(edge / 35) + 1)
        i, j = np.meshgrid(np.arange(k + 1), np.arange(k + 1))
        keep = i + j <= k
        a, b = i[keep][:, None] / k, j[keep][:, None] / k
        pts = t[0] + a * (t[1] - t[0]) + b * (t[2] - t[0])
        v = ((pts - lo) / cell).astype(int)
        np.maximum.at(top, (v[:, 2], v[:, 1], v[:, 0]), pts[:, 2])
    out = np.zeros(top.shape)
    last = np.full(top.shape[1:], -1e9)
    for z in range(top.shape[0]):
        centre = lo[2] + (z + .5) * cell[2]
        last = np.maximum(last, top[z])
        out[z] = np.clip(1 - (centre - last - 40) / 190, 0, 1)
    # Widen by one cell so walls next to the floor edge are covered too.
    wide = out.copy()
    for axis in (1, 2):
        for shift in (-1, 1):
            wide = np.maximum(wide, np.roll(out, shift, axis))
    # The map is very tall but sparse: heights repeat every SLICES voxels.
    SLICES = 80
    folded = np.zeros((SLICES,) + wide.shape[1:])
    for z in range(wide.shape[0]):
        folded[z % SLICES] = np.maximum(folded[z % SLICES], wide[z])
    wide = folded
    nz, ny, nx = wide.shape
    columns = int(np.ceil(np.sqrt(nz * ny / nx)))
    rows = int(np.ceil(nz / columns))
    atlas = np.zeros((rows * ny, columns * nx))
    for z in range(nz):
        r, c = divmod(z, columns)
        atlas[r * ny:(r + 1) * ny, c * nx:(c + 1) * nx] = wide[z]
    Image.fromarray(np.uint8(atlas * 255 + .5), "L").convert("RGB").save((out_dir or OUT) / "floor.png")
    return dict(origin=lo.tolist(), cell=cell.tolist(), cells=[int(nx), int(ny), int(nz)],
                columns=columns, rows=rows)


def main():
    (OUT / "masks").mkdir(parents=True, exist_ok=True)
    materials = []
    for group in ("L00Stone", "Details", "Fittings"):
        doc, blob = read_glb(SRC / (group + ".glb"))
        stone = stone_props(doc) if group == "Details" else set()
        for m in doc["materials"]:
            name = m["name"]
            # Water and terrain blends keep their own materials.
            if re.search("water|_blend|M_Hide", name, re.I):
                continue
            pbr = m["pbrMetallicRoughness"]
            diffuse = image(doc, blob, pbr["baseColorTexture"]["index"])
            normal = image(doc, blob, m["normalTexture"]["index"])
            orm = np.asarray(image(doc, blob, pbr["metallicRoughnessTexture"]["index"]).convert("RGB"))
            kind = "prop" if name in stone else classify(name, orm)
            short = name[2:] if name.startswith("M_") else name
            mask(diffuse, normal, orm, kind).save(OUT / "masks" / (short + "_M.png"))
            wet, ao, strength, det, det_normal, det_tone, tile = CLASSES[kind][6:]
            materials.append(dict(
                name=name, group=group, texture=short, kind=kind, wet=wet, ao=ao,
                strength=strength, detail=det, detail_normal=det_normal,
                detail_tone=det_tone, tile=tile,
                cutoff=m.get("alphaCutoff", .5) if m.get("alphaMode") == "MASK" else None))
    for kind in ("stone", "wood", "metal"):
        detail(kind).save(OUT / ("detail_%s.png" % kind))
    macro().save(OUT / "macro.png")
    volume = floors()
    (OUT / "spec.json").write_text(json.dumps(dict(materials=materials, floor=volume), indent=1))
    counts = {k: sum(x["kind"] == k for x in materials) for k in CLASSES}
    print("l00-look exported", len(materials), counts, volume, flush=True)


if __name__ == "__main__":
    main()
