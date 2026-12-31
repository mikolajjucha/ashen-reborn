"""L00 drip points checked against the world geometry.

Run from Private/ after ./ashen l00-materials. Reads L00Materials/L00Stone.glb
and writes only L00Ambient/ambient.json: a fixed list of [x, y, ceiling, floor,
water] in UE centimetres. Candidates without a real ceiling and floor under
open air are dropped, so no drop starts or ends inside a wall.
"""
import json
import struct
from pathlib import Path

import numpy as np

# Source x, y, a height inside the room, and whether it falls into water.
CANDIDATES = [
    # white torch corridor
    (-1560, -4740, 290, 0), (-1470, -4650, 290, 0), (-1545, -4520, 290, 0),
    (-1490, -4470, 290, 0), (-1500, -4330, 290, 0), (-1430, -4730, 290, 0),
    (-1540, -4620, 290, 0),
    # cistern water
    (1340, 2100, -380, 1), (1480, 2150, -380, 1), (1420, 2020, -380, 1),
    (1320, 2190, -380, 1), (1520, 2060, -380, 1),
    # flooded pit
    (450, -2550, -60, 1), (620, -2400, -60, 1), (520, -2320, -60, 1),
    (400, -2450, -60, 1), (680, -2600, -60, 1),
]
WATER_Z = [(-440, -430), (-135, -120)]


def triangles():
    data = Path("L00Materials/L00Stone.glb").read_bytes()
    size = struct.unpack_from("<I", data, 12)[0]
    doc = json.loads(data[20:20 + size])
    blob = data[28 + size:]

    def read(index):
        a = doc["accessors"][index]
        v = doc["bufferViews"][a["bufferView"]]
        kind = {5126: "<f4", 5125: "<u4", 5123: "<u2"}[a["componentType"]]
        width = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}[a["type"]]
        start = v.get("byteOffset", 0) + a.get("byteOffset", 0)
        return np.frombuffer(blob, kind, a["count"] * width, start).reshape(-1, width)

    out = []
    for mesh in doc["meshes"]:
        for part in mesh["primitives"]:
            p = read(part["attributes"]["POSITION"])
            ind = read(part["indices"]).ravel() if "indices" in part else np.arange(len(p))
            # glTF metres (y up) to UE centimetres (z up), as Interchange does.
            out.append(p[ind.reshape(-1, 3)][..., [0, 2, 1]] * 100.0)
    return np.concatenate(out)


def hits(t, x, y):
    """Heights where the vertical line through x, y crosses the world."""
    a, b, c = t[:, 0], t[:, 1], t[:, 2]
    det = (b[:, 1] - c[:, 1]) * (a[:, 0] - c[:, 0]) + (c[:, 0] - b[:, 0]) * (a[:, 1] - c[:, 1])
    ok = np.abs(det) > 1e-3
    a, b, c, det = a[ok], b[ok], c[ok], det[ok]
    u = ((b[:, 1] - c[:, 1]) * (x - c[:, 0]) + (c[:, 0] - b[:, 0]) * (y - c[:, 1])) / det
    v = ((c[:, 1] - a[:, 1]) * (x - c[:, 0]) + (a[:, 0] - c[:, 0]) * (y - c[:, 1])) / det
    w = 1 - u - v
    inside = (u >= -1e-6) & (v >= -1e-6) & (w >= -1e-6)
    return np.sort((u * a[:, 2] + v * b[:, 2] + w * c[:, 2])[inside])


def column(t, x, y, start):
    z = hits(t, x, y)
    below, above = z[z < start], z[z > start]
    if not len(below) or not len(above):
        return None
    return float(below.max()), float(above.min())


def main():
    t = triangles()
    points, dropped = [], []
    for sx, sy, sz, wet in CANDIDATES:
        x, y = (sx - 1408) * 2.54, (320 - sy) * 2.54
        start = (sz + 416) * 2.54
        centre = column(t, x, y, start)
        if centre is None:
            dropped.append((sx, sy, "open"))
            continue
        floor, ceiling = centre
        if wet:
            # The water sheet is not part of the stone export.
            for low, high in WATER_Z:
                level = ((low + high) / 2 + 416) * 2.54
                if (low + 416) * 2.54 - 300 < floor < level < ceiling and start - level < 300:
                    floor = ((-436 if low < -300 else -128) + 416) * 2.54
        # The same ceiling a few centimetres around: not an edge or a wall.
        near = [column(t, x + dx, y + dy, start) for dx, dy in ((12, 0), (-12, 0), (0, 12), (0, -12))]
        if any(n is None or abs(n[1] - ceiling) > 25 for n in near):
            dropped.append((sx, sy, "edge"))
            continue
        if not 120 < ceiling - floor < 2500:
            dropped.append((sx, sy, "height %.0f" % (ceiling - floor)))
            continue
        points.append([round(x, 1), round(y, 1), round(ceiling - 2, 1), round(floor + 1, 1), wet])
    Path("L00Ambient").mkdir(exist_ok=True)
    Path("L00Ambient/ambient.json").write_text(json.dumps(dict(drips=points)))
    print("l00-ambient drips", len(points), "dropped", dropped, flush=True)
    for p in points:
        print("  ", p, "drop %.0f cm" % (p[2] - p[3]))


if __name__ == "__main__":
    main()
