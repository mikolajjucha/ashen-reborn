"""Measure L01_A ground clearance and point-light coverage before UE import."""
import argparse
import json
from pathlib import Path
import struct
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Bridge"))
import chapter_scene as chapter


def triangles(path):
    # Tools/glb.py packs each accessor in its own contiguous buffer view.
    data = path.read_bytes()
    size, = struct.unpack_from("<I", data, 12)
    model = json.loads(data[20:20 + size])

    def array(index):
        accessor = model["accessors"][index]
        view = model["bufferViews"][accessor["bufferView"]]
        dtype = {5125: "<u4", 5126: "<f4"}[accessor["componentType"]]
        return np.frombuffer(data, dtype, view["byteLength"] // 4,
                             28 + size + view["byteOffset"]).reshape(-1, 3)

    for mesh in model["meshes"]:
        for part in mesh["primitives"]:
            attributes = part["attributes"]
            # Reverse Tools/mesh.py gl() to work in raw Source coordinates.
            xyz = array(attributes["POSITION"])[:, [0, 2, 1]] * [1, -1, 1]
            xyz = xyz / 0.0254 + chapter.rb_wire.ANCHOR
            indices = array(part["indices"])
            yield xyz[indices], array(attributes["NORMAL"])[indices, 1]


def ground(cameras):
    low, high = cameras.min(axis=0), cameras.max(axis=0)
    z = np.full(len(cameras), -np.inf)
    normal_z = np.full(len(cameras), np.nan)
    for points, normals in triangles(chapter.CHAPTER / "assets/L01Stone.glb"):
        xy = points[:, :, :2]
        nearby = ((xy.min(axis=1) <= high[:2]) & (xy.max(axis=1) >= low[:2])).all(axis=1)
        for (a, b, c), nz in zip(points[nearby], normals[nearby]):
            u, v = b - a, c - a
            det = u[0] * v[1] - u[1] * v[0]
            if abs(det) < 1e-6:
                continue
            dx, dy, _ = (cameras - a).T
            s = (dx * v[1] - dy * v[0]) / det
            t = (dy * u[0] - dx * u[1]) / det
            hit = a[2] + s * u[2] + t * v[2]
            inside = (s >= -1e-6) & (t >= -1e-6) & (s + t <= 1.000001)
            take = inside & (hit < cameras[:, 2]) & (hit > z)
            z[take] = hit[take]
            normal_z[take] = (1 - s[take] - t[take]) * nz[0] + s[take] * nz[1] + t[take] * nz[2]
    return z, normal_z


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("frames", type=Path, help="frames.bin z nagrania wejścia L01_A")
    args = parser.parse_args()
    states = [state for _, state in chapter.rb_wire.replay(args.frames)]
    chapter._validate_capture_map(args.frames, states)
    cameras = np.array([objects[0][2] for _, _, objects in states if 0 in objects])
    if not len(cameras):
        raise SystemExit("Brak kamer RB01")
    z, normal_z = ground(cameras)
    if not np.isfinite(z).all() or not (normal_z > 0).all():
        raise SystemExit("Pod kamerą brakuje terenu lub normalna nie jest skierowana w górę")
    heights = (cameras[:, 2] - z) * 2.54
    floor = np.array([chapter.rb_wire.position(p) for p in np.c_[cameras[:, :2], z]])
    lights = np.array(chapter.load_scene_inputs()[0]["lights"])
    distance = np.linalg.norm(floor[:, None] - lights[:, :3], axis=2)
    n = len(json.loads((chapter.CHAPTER / "lights.json").read_text()))
    in_range = (distance < lights[:, 7]) & (lights[:, 6] > 0) & (lights[:, 2] > floor[:, None, 2])
    source = in_range[:, :n].any(axis=1)
    fill = in_range[:, n:].any(axis=1)
    print(f"L01_A • kamery {len(cameras)} • Z podłoża {z.min():.2f}…{z.max():.2f} j. Source "
          f"• wysokość kamery {heights.min():.1f}…{heights.max():.1f} cm • min Nz {normal_z.min():.4f} "
          f"• zasięg BSP ({n}) {source.sum()}/{len(cameras)} • min odległość {distance[:, :n].min():.1f} cm "
          f"• doświetlenie ({len(lights) - n}) {fill.sum()}/{len(cameras)}")
    if not (source | fill).all():
        raise SystemExit("Część podłoża wejścia pozostaje poza zasięgiem świateł")


if __name__ == "__main__":
    main()
