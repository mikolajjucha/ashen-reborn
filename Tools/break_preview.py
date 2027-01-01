"""Contact sheet "whole / parts pulled apart" of Private/BreakKitsHard, drawn
from Break.glb itself (software rasteriser, no UE, no GPU).

  python3 Tools/break_preview.py <out.png> <family key> [<family key> ...]
"""
import io
import json
import struct
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

OUT = Path(__file__).resolve().parents[1] / "Private" / "BreakKitsHard"
SIZE = 520


def load():
    raw = (OUT / "Break.glb").read_bytes()
    n, = struct.unpack_from("<I", raw, 12)
    j = json.loads(raw[20:20 + n])
    blob = raw[28 + n:]

    def array(i):
        a = j["accessors"][i]
        v = j["bufferViews"][a["bufferView"]]
        width = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}[a["type"]]
        kind = "<u4" if a["componentType"] == 5125 else "<f4"
        return np.frombuffer(blob, kind, a["count"] * width, v["byteOffset"]).reshape(-1, width)

    images = {}

    def material(i):
        m = j["materials"][i]
        p = m["pbrMetallicRoughness"]
        factor = np.array(p.get("baseColorFactor", (1, 1, 1, 1)), float)
        tex = None
        if "baseColorTexture" in p:
            s = j["textures"][p["baseColorTexture"]["index"]]["source"]
            if s not in images:
                v = j["bufferViews"][j["images"][s]["bufferView"]]
                im = Image.open(io.BytesIO(blob[v["byteOffset"]:v["byteOffset"] + v["byteLength"]]))
                images[s] = np.asarray(im.convert("RGB").resize((256, 256)), float) / 255.
            tex = images[s]
        return tex, factor, m.get("alphaMode") == "BLEND"

    meshes = {}
    names = {m["name"]: m for m in j["meshes"]}

    def mesh(name):
        if name not in meshes:
            meshes[name] = [(array(p["attributes"]["POSITION"]), array(p["attributes"]["TEXCOORD_0"]),
                             array(p["indices"]).reshape(-1, 3), material(p["material"]))
                            for p in names[name]["primitives"]]
        return meshes[name]

    return mesh


def draw(items, centre, scale):
    """items: (primitives, offset in glTF metres)."""
    yaw, pitch = np.radians(35), np.radians(28)
    right = np.array([np.cos(yaw), 0, -np.sin(yaw)])
    back = np.array([np.sin(yaw) * np.cos(pitch), np.sin(pitch), np.cos(yaw) * np.cos(pitch)])
    up = np.cross(back, right)
    basis = np.stack([right, up, back])
    light = np.array([.35, .8, .5])
    light /= np.linalg.norm(light)
    image = np.full((SIZE, SIZE, 3), .16)
    depth = np.full((SIZE, SIZE), -1e18)
    todo = [(pr, off) for prs, off in items for pr in prs]
    todo.sort(key=lambda t: t[0][3][2])          # translucent last
    for (pos, uv, tris, (tex, factor, blend)), offset in todo:
        world = pos + offset - centre
        view = world @ basis.T
        xy = np.stack([SIZE / 2 + view[:, 0] * scale, SIZE / 2 - view[:, 1] * scale], 1)
        for tri in tris:
            a, b, c = xy[tri]
            lo = np.maximum(np.floor(np.minimum(np.minimum(a, b), c)), 0).astype(int)
            hi = np.minimum(np.ceil(np.maximum(np.maximum(a, b), c)), SIZE - 1).astype(int)
            if (hi < lo).any():
                continue
            d = (b[0] - a[0]) * (c[1] - a[1]) - (c[0] - a[0]) * (b[1] - a[1])
            if abs(d) < 1e-9:
                continue
            X, Y = np.meshgrid(np.arange(lo[0], hi[0] + 1), np.arange(lo[1], hi[1] + 1))
            u = ((X - a[0]) * (c[1] - a[1]) - (c[0] - a[0]) * (Y - a[1])) / d
            v = ((b[0] - a[0]) * (Y - a[1]) - (X - a[0]) * (b[1] - a[1])) / d
            inside = (u >= -1e-4) & (v >= -1e-4) & (u + v <= 1.0001)
            if not inside.any():
                continue
            z = view[tri, 2]
            Z = z[0] + u * (z[1] - z[0]) + v * (z[2] - z[0])
            seen = inside & (Z > depth[Y, X])
            if not seen.any():
                continue
            n = np.cross(world[tri[1]] - world[tri[0]], world[tri[2]] - world[tri[0]])
            n /= np.linalg.norm(n) + 1e-18
            if n @ back < 0:
                n = -n
            shade = .38 + .75 * max(0., float(n @ light))
            if tex is not None:
                t = uv[tri]
                s = (t[0][0] + u[seen] * (t[1][0] - t[0][0]) + v[seen] * (t[2][0] - t[0][0])) % 1
                r = (t[0][1] + u[seen] * (t[1][1] - t[0][1]) + v[seen] * (t[2][1] - t[0][1])) % 1
                colour = tex[(r * 255).astype(int), (s * 255).astype(int)] * factor[:3] ** (1 / 2.2)
            else:
                colour = np.tile(factor[:3] ** (1 / 2.2), (int(seen.sum()), 1))
            colour = np.clip(colour * shade, 0, 1)
            if blend:
                alpha = min(1., factor[3] + .15)
                image[Y[seen], X[seen]] = image[Y[seen], X[seen]] * (1 - alpha) + colour * alpha
            else:
                image[Y[seen], X[seen]] = colour
                depth[Y[seen], X[seen]] = Z[seen]
    return Image.fromarray((image * 255).astype("uint8"))


def main():
    doc = json.loads((OUT / "break.json").read_text())
    mesh = load()
    keys = sys.argv[2:]
    rows = []
    for key in keys:
        parts = doc["families"][key]["parts"]
        # "at" is UE cm (x, -y, z); glTF metres are (x, z, -y)
        at = np.array([[p["at"][0], p["at"][2], p["at"][1]] for p in parts]) / 100.
        prs = [mesh(p["mesh"]) for p in parts]
        pts = np.vstack([pr[0] + a for m, a in zip(prs, at) for pr in m])
        centre = (pts.min(0) + pts.max(0)) / 2
        radius = np.linalg.norm(pts - centre, axis=1).max()
        whole = draw(list(zip(prs, at)), centre, SIZE / 2.15 / radius)
        spread = [centre + (a - centre) * 2.1 for a in at]
        apart = draw(list(zip(prs, spread)), centre, SIZE / 4.1 / radius)
        row = Image.new("RGB", (SIZE * 2, SIZE))
        row.paste(whole, (0, 0))
        row.paste(apart, (SIZE, 0))
        ImageDraw.Draw(row).text((8, 6), "%s  %s  parts=%d" % (
            doc["families"][key]["family"], key.rsplit("/models/", 1)[-1], len(parts)), fill=(255, 255, 255))
        rows.append(row)
    columns = 2 if len(rows) > 3 else 1
    height = (len(rows) + columns - 1) // columns
    sheet = Image.new("RGB", (SIZE * 2 * columns + 8 * (columns - 1), SIZE * height), (60, 60, 60))
    for i, row in enumerate(rows):
        sheet.paste(row, ((i % columns) * (SIZE * 2 + 8), (i // columns) * SIZE))
    sheet.save(sys.argv[1])


if __name__ == "__main__":
    main()
