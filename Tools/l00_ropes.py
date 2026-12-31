"""Export local L00 rope spans and compact UE mesh templates from RB_HOST."""
import collections
import math
import os
from pathlib import Path

import numpy as np

from entities_export import read_entities, starts_hidden, vector
from glb import File
import mesh

CHAIN = "cable/cr_chain01"
MATERIALS = {"ChainLink": CHAIN, "RopeTube": "cable/rope", "CableTube": "cable/cable"}
CLASSES = {"move_rope", "move_ropeserver", "keyframe_rope"}
OUT = Path(__file__).resolve().parents[1] / "Private/L00Ropes"


def rest_curve(start, end, slack, dangling):
    delta = end - start
    distance = np.linalg.norm(delta)
    # Source sets the nominal length to the truncated endpoint distance and
    # applies Slack plus ROPESLACK_FUDGEFACTOR (-100) to its springs.
    length = max(distance, int(distance) + slack - 100)
    if dangling:
        end = start + (0, 0, -max(0, int(distance) + slack - 100))
        return np.array([start, end])

    t = np.linspace(0, 1, 65)
    line = start + t[:, None] * delta
    if length <= distance or np.linalg.norm(delta[:2]) < 0.001:
        return line[[0, -1]]

    # Static approximation of the rest shape, with the Source spring length
    # kept as the arc length and both anchors held fixed.
    lo, hi = 0, length
    for _ in range(24):
        sag = (lo + hi) / 2
        points = line.copy()
        points[:, 2] -= 4 * sag * t * (1 - t)
        if np.linalg.norm(np.diff(points, axis=0), axis=1).sum() < length:
            lo = sag
        else:
            hi = sag
    return points


def spans():
    entities = read_entities()
    by_name = collections.defaultdict(list)
    for entity in entities:
        if name := entity.get("targetname"):
            by_name[name.casefold()].append(entity)

    for entity in entities:
        if entity.get("classname") not in CLASSES or starts_hidden(entity):
            continue
        name = entity.get("targetname", "").casefold()
        key = entity.get("NextKey", "").casefold()
        start = np.array(vector(entity, "origin"))
        candidates = [e for e in by_name[key] if e is not entity]
        if not candidates or name in {"rope_458726_a", "tuto_cut_rope.ropec1", "tuto_cut_rope.ropec2"}:
            continue
        # Resolve duplicate markers by proximity, with lump order as a tie
        # breaker. Repeated start names still emit independent spans.
        target = min(candidates, key=lambda e: math.dist(start, vector(e, "origin")))
        end = np.array(vector(target, "origin"))
        material = entity.get("RopeMaterial", "cable/cable").lower().removesuffix(".vmt")
        group = "static"
        if name.startswith("r3.ropea.") or key.startswith("r3.ropea."):
            group = "crate"
        elif key.startswith("tuto_cut_rope."):
            group = "coffin"
        width = float(entity.get("Width", 2))
        points = rest_curve(start, end, float(entity.get("Slack", 100)),
                            entity.get("Dangling") == "1")
        if np.linalg.norm(points[-1] - points[0]) > 0.01:
            yield group, material, width, points


def write_template(name, material):
    f = File()
    base, normal = mesh.vmt_pair(material)
    metal = name == "ChainLink"
    if metal:
        # The source texture is a cutout intended for a billboard. Take its
        # opaque metal strip for the surface of actual three-dimensional links.
        box = (base.width * 3 // 8, 0, base.width * 5 // 8, base.height // 3)
        base = base.crop(box)
        normal = normal.crop(box) if normal else None
    mat = f.material(name, mesh.enc(base.convert("RGB")),
                     mesh.enc(normal.convert("RGB")) if normal else None,
                     color=(0.52, 0.52, 0.52, 1) if metal else (1, 1, 1, 1),
                     metal=0.82 if metal else 0)
    pbr = f.j["materials"][mat]["pbrMetallicRoughness"]
    pbr["roughnessFactor"] = 0.88 if metal else 0.81
    f.j["materials"][mat]["doubleSided"] = False

    if metal:
        # Unit template in Source inches, Z along the link. End arcs are
        # tangent to straight edges and share rings and analytic normals.
        a = np.linspace(0, math.pi, 17)
        angle = np.r_[a, a + math.pi]
        centers = np.column_stack((2.85 * np.cos(angle), np.zeros(len(angle)),
                                   2.5 * np.r_[np.ones(len(a)), -np.ones(len(a))]
                                   + 2.85 * np.sin(angle)))
        outward = np.column_stack((np.cos(angle), np.zeros(len(angle)), np.sin(angle)))
        centers, outward = np.r_[centers, centers[:1]], np.r_[outward, outward[:1]]
        radius = 0.65
    else:
        centers = np.array([[0, 0, -0.5], [0, 0, 0.5]])
        outward = np.tile([1, 0, 0], (2, 1))
        radius = 0.5

    sides = 12
    theta = np.linspace(0, 2 * math.pi, sides + 1)
    normals = outward[:, None, :] * np.cos(theta)[None, :, None]
    normals[:, :, 1] = np.sin(theta)
    pos = centers[:, None, :] + radius * normals
    length = np.r_[0, np.cumsum(np.linalg.norm(np.diff(centers, axis=0), axis=1))]
    uv = np.stack(np.meshgrid(np.linspace(0, 1, sides + 1), length / length[-1]), axis=-1)
    indices = []
    stride = sides + 1
    for ring in range(len(centers) - 1):
        for side in range(sides):
            i = ring * stride + side
            j = i + stride
            indices.extend((i, i + 1, j + 1, i, j + 1, j))
    # Match the glTF -> UE coordinate conversion used by the scene exporter.
    pos = pos.reshape(-1, 3)[:, [0, 2, 1]] * [0.0254, 0.0254, -0.0254]
    normals = normals.reshape(-1, 3)[:, [0, 2, 1]] * [1, 1, -1]
    f.j["meshes"][0]["primitives"].append(dict(
        attributes=dict(POSITION=f.array(pos), NORMAL=f.array(normals),
                        TEXCOORD_0=f.array(uv.reshape(-1, 2))),
        indices=f.array(indices, True), material=mat))
    f.save(OUT / (name + ".glb"))


def main():
    if not (Path(os.environ["RB_HOST"]) / ".ashen-l00-sandbox").is_file():
        raise SystemExit("Wymagana oznaczona kopia RB_HOST")
    OUT.mkdir(parents=True, exist_ok=True)
    for name, material in MATERIALS.items():
        write_template(name, material)
    rows = list(spans())
    temporary = OUT / "spans.tmp"
    with temporary.open("w") as stream:
        for group, material, width, points in rows:
            template = next(name for name, path in MATERIALS.items() if material == path)
            coordinates = ",".join(f"{n:.5f}" for n in points.ravel())
            print(f"{group},{template},{width:g},{coordinates}", file=stream)
    temporary.replace(OUT / "spans.csv")
    print(collections.Counter((group, material) for group, material, _, _ in rows))


if __name__ == "__main__":
    main()
