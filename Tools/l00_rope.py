"""One lay length of a three-strand rope as real geometry. Needs RB_HOST."""
import os
from pathlib import Path

import numpy as np

from glb import File
import mesh

OUT = Path(os.environ.get("RB_ROPE_OUT") or Path(__file__).resolve().parents[1] / "Private/L00Rope")
# Diameter 1 Source unit; one strand turns once in LENGTH units. Both ends
# match, so segments can follow each other along a span.
LENGTH, SIDES, RINGS = 3.6, 36, 24


def radius(u, v):
    phase = np.mod(3 * u - 3 * v, 1)
    return .5 * (.72 + .28 * np.sqrt(np.abs(np.sin(np.pi * phase))))


def point(u, v):
    r, angle = radius(u, v), 2 * np.pi * u
    return np.stack((r * np.cos(angle), r * np.sin(angle), (v - .5) * LENGTH), axis=-1)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    u, v = np.meshgrid(np.linspace(0, 1, SIDES + 1), np.linspace(0, 1, RINGS + 1))
    pos = point(u, v)
    e = .004
    normal = np.cross(point(u + e, v) - point(u - e, v), point(u, v + e) - point(u, v - e))
    normal /= np.linalg.norm(normal, axis=-1, keepdims=True)
    stride = SIDES + 1
    indices = []
    for ring in range(RINGS):
        for side in range(SIDES):
            i = ring * stride + side
            j = i + stride
            indices.extend((i, i + 1, j + 1, i, j + 1, j))
    # Match the glTF -> UE coordinate conversion used by the other templates.
    pos = pos.reshape(-1, 3)[:, [0, 2, 1]] * [.0254, .0254, -.0254]
    normal = normal.reshape(-1, 3)[:, [0, 2, 1]] * [1, 1, -1]
    tri = np.array(indices).reshape(-1, 3)
    face = np.cross(pos[tri[:, 1]] - pos[tri[:, 0]], pos[tri[:, 2]] - pos[tri[:, 0]])
    if (face * normal[tri[:, 0]]).sum() < 0:
        tri = tri[:, [0, 2, 1]]
    base, _ = mesh.vmt_pair("cable/rope")
    rgb = np.asarray(base.convert("RGB"), float) / 255
    # Mean colour of the fibres, without the black gaps between strands.
    lit = rgb[rgb.mean(-1) > .3]
    colour = (lit.mean(0) ** 2.2).tolist()
    f = File()
    mat = f.material("Rope", mesh.enc(base.convert("RGB")), None)
    f.j["meshes"][0]["primitives"].append(dict(
        attributes=dict(POSITION=f.array(pos), NORMAL=f.array(normal),
                        TEXCOORD_0=f.array(np.stack((u, v), axis=-1).reshape(-1, 2))),
        indices=f.array(tri.ravel().tolist(), True), material=mat))
    f.save(OUT / "Rope.glb")
    (OUT / "colour.txt").write_text(" ".join("%.4f" % c for c in colour))
    print("l00-rope", len(pos), "verts", "colour", [round(c, 3) for c in colour])


if __name__ == "__main__":
    main()
