"""<Tag>Walls: real relief on the walls, portals and roofs beside the player's way.

For the maps after L00 (RB_MAP, Tools/maps.py). Run from Private/ after
Tools/l01_materials.sh. A lighter relative of l00_walls.py: joints, carved
arches and shingles recede into the wall by the game's own normal map, bent
walls (gate buttresses) become round. Edges between surfaces do not move, so
nothing can open; the surface never comes out by more than the rounding.
Triangles are spent only where the relief bends and near the way.
Writes <Tag>Walls/<sector>.glb and spec.json.

--facades: the same relief on the sectors of <Tag>Facades (facade_relief.py)
that have one in <Tag>Walls, written back there; <Tag>Walls stays as it is.
Textures with a kit then keep only their joints and carving here, the
architecture itself is already in the mesh and must not be counted twice.
"""
import argparse
import json
import re
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import chapter  # noqa: E402  picks the map's BSP
import mesh  # noqa: E402
from l00_bones import ORIGIN, Glb, add_part, edge_keys, new_file, new_mesh, norm, segments_near, slot, weld  # noqa: E402
from l00_look_mats import blur, height  # noqa: E402
from l00_walls import split, tjoints  # noqa: E402
from maps import TAG  # noqa: E402

SRC = Path(TAG + "Materials") / (TAG + "Stone.glb")
OUT = Path(TAG + "Walls")
UNIT = .0254
# Depth in Source units (2.54 cm) by part of the material name; first match.
# oldstone02 is left out: the sun grazes it, and real joints put it in shade.
DEPTH = (("doorenclosure", 3.6), ("stonewall00", 3.0), ("stonewall", 2.0), ("whitestone", 1.8), ("greystone", 1.8),
         ("roughstone", 3.0), ("facade", 1.6), ("roofwood", 2.4), ("slate", 1.8),
         ("thatch", 2.4), ("timbering", 1.0))
ROOF = re.compile("roofwood|slate|thatch")      # the rest stays flat where one can stand
SECTORS = {"L01": "15,19,30,32,45,48,50,60"}      # beside the player's way; others: all
NEAR, FAR = 260., 800.      # full detail up to NEAR from the way, none past FAR
FINE = 1.7                  # shortest edge
RIM = 2.                    # relief fades to nothing this close to a fixed edge
BEND = np.cos(np.radians(32))


def way():
    out = []
    for text in re.findall(r"\{[^{}]*\}", mesh.lump(0).decode("latin1")):
        e = dict(re.findall(r'"([^"]+)"\s*"([^"]*)"', text))
        if e.get("classname", "").startswith(("info_node", "info_player", "path_track", "npc_", "item_")) and "origin" in e:
            out.append([float(x) for x in e["origin"].split()])
    p = np.array(out) - ORIGIN
    return np.unique(np.round(p / 48), axis=0) * 48


def to_way(p, nodes):
    """Distance to the way, from a coarse grid so that equal points agree."""
    cells, back = np.unique(np.round(p / 32).astype(int), axis=0, return_inverse=True)
    best = np.full(len(cells), 1e9)
    for part in np.array_split(nodes, max(1, len(nodes) // 64)):
        d = cells[:, None] * 32. - part[None]
        d[..., 2] *= np.where(d[..., 2] > 0, .7, 1.5)       # walls above the way matter, cellars do not
        best = np.minimum(best, norm(d).min(1))
    return best[back.ravel()]


def picture(glb, name, body=False):
    """How deep the surface lies, 0 at the face of a block to 1 in a joint.
    body: the large shapes of this picture are in the mesh already."""
    nm = glb.picture(name, "N")
    size = min(1024, nm.width), min(1024, nm.height)
    if nm.width <= 16:
        return None
    h = height(np.asarray(nm.resize(size), float) / 255)
    h = blur(h, .9) - blur(h, max(size) / (45 if body else 7))
    lo, hi = np.percentile(h, (2, 62))
    return np.clip((hi - h) / max(hi - lo, 1e-3), 0, 1).astype("f")


def sample(a, uv):
    H, W = a.shape
    x, y = (uv * [W, H] - .5).T
    i, j = np.floor(x).astype(np.int64), np.floor(y).astype(np.int64)
    s, t = x - i, y - j
    g = lambda r, c: a[r % H, c % W]
    return (g(j, i) * (1 - s) + g(j, i + 1) * s) * (1 - t) + (g(j + 1, i) * (1 - s) + g(j + 1, i + 1) * s) * t


def source(p):
    return p[:, [0, 2, 1]] * [1, -1, 1] / UNIT


def build(parts, looks, nodes):
    """parts: (p, uv, faces, material) in Source units. Returns rows, faces, tags."""
    v = np.vstack([np.column_stack((p, uv))[f.ravel()] for p, uv, f, _ in parts])
    t = np.concatenate([np.full(len(f), m) for _, _, f, m in parts])
    f = np.arange(len(v)).reshape(-1, 3)
    v, f, t = tjoints(v, f, t)
    # Triangles without area only breed cracks when their edges are halved.
    q = v[f][:, :, :3]
    long = np.max([norm(q[:, i] - q[:, i - 1]) for i in range(3)], axis=0)
    solid = norm(np.cross(q[:, 1] - q[:, 0], q[:, 2] - q[:, 0])) > .03 * long
    f, t = f[solid], t[solid]
    v = v[f.ravel()]
    f = np.arange(len(v)).reshape(-1, 3)
    p = v[:, :3]
    fn = np.cross(p[f[:, 1]] - p[f[:, 0]], p[f[:, 2]] - p[f[:, 0]])
    area = norm(fn)
    fn = fn / np.maximum(area, 1e-9)[:, None]
    # Soft edges: two faces of one material, gentle bend, the picture runs on.
    ids = weld(p)
    keys = edge_keys(ids, f)
    flat = keys.ravel()
    order = np.argsort(flat, kind="stable")
    starts = np.flatnonzero(np.r_[True, np.diff(flat[order]) != 0])
    count = np.diff(np.r_[starts, len(flat)])
    pair = starts[count == 2]
    a, b = order[pair], order[pair + 1]
    fa, fb = a // 3, b // 3
    ends = lambda e: (e, e // 3 * 3 + (e % 3 + 1) % 3)
    (a0, a1), (b0, b1) = ends(a), ends(b)
    swap = ids[a0] != ids[b0]
    b0, b1 = np.where(swap, b1, b0), np.where(swap, b0, b1)
    near = lambda x, y: (abs(v[x, 3:5] - v[y, 3:5]) < .004).all(1)
    soft = (t[fa] == t[fb]) & ((fn[fa] * fn[fb]).sum(1) > BEND) & near(a0, b0) & near(a1, b1)
    hard = np.ones(len(flat), bool)
    hard[a[soft]] = hard[b[soft]] = False
    # Corners joined through soft edges share one normal.
    parent = np.arange(len(v))
    link = np.r_[np.column_stack((a0, b0))[soft], np.column_stack((a1, b1))[soft]]
    while True:
        low = np.minimum(parent[link[:, 0]], parent[link[:, 1]])
        new = parent.copy()
        np.minimum.at(new, link.ravel(), np.repeat(low, 2))
        np.minimum.at(new, parent[link].ravel(), np.repeat(low, 2))
        new = new[new]
        if (new == parent).all():
            break
        parent = new
    n = np.zeros((len(v), 3))
    for k in range(3):
        n += np.column_stack([np.bincount(parent, np.bincount(f[:, k], fn[:, c] * area, len(v)), len(v)) for c in range(3)])
    n = n[parent]
    n /= np.maximum(norm(n), 1e-9)[:, None]
    # Phong tessellation: these sums are linear inside a face, so split() may
    # interpolate them and the curve comes out exact at every new point.
    outer = np.column_stack([n[:, i] * n[:, j] for i, j in ((0, 0), (0, 1), (0, 2), (1, 1), (1, 2), (2, 2))])
    v = np.column_stack((v, n, outer, n * (p * n).sum(1)[:, None]))
    e = np.flatnonzero(hard)
    segs = np.unique(np.round(np.hstack([p[x] for x in ends(e)]), 3), axis=0)
    depths = np.array([d for d, _, _ in looks])
    roof = np.array([r for _, _, r in looks])

    def shape(x, tag):
        """Displaced points and their depth."""
        q, m, c = x[:, :3], x[:, 8:14], x[:, 14:17]
        rim = np.clip(segments_near(q, segs[:, :3], segs[:, 3:], RIM + 4) / RIM, 0, 1)
        rim = rim * rim * (3 - 2 * rim)
        deep = np.zeros(len(x))
        for k in np.unique(tag):
            at = tag == k
            deep[at] = sample(looks[k][1], x[at, 3:5]) * depths[k]
        up = x[:, 7] / np.maximum(norm(x[:, 5:8]), 1e-9)
        steep = np.where(roof[tag], 1, np.clip((.75 - up) / .15, 0, 1))
        deep *= steep
        deep *= rim * np.clip((FAR - to_way(q, nodes)) / 200, 0, 1)
        mq = np.column_stack((m[:, 0] * q[:, 0] + m[:, 1] * q[:, 1] + m[:, 2] * q[:, 2],
                              m[:, 1] * q[:, 0] + m[:, 3] * q[:, 1] + m[:, 4] * q[:, 2],
                              m[:, 2] * q[:, 0] + m[:, 4] * q[:, 1] + m[:, 5] * q[:, 2])) - c
        bend = np.clip(segments_near(q, segs[:, :3], segs[:, 3:], 12.) / 12, 0, 1)[:, None]
        move = mq * .75 * bend
        size = norm(move)[:, None]
        move *= np.minimum(1, 1.5 / np.maximum(size, 1e-6))
        nn = x[:, 5:8] / np.maximum(norm(x[:, 5:8]), 1e-9)[:, None]
        move *= steep[:, None]
        return q - move - nn * deep[:, None], deep, norm(move)

    def want(x, g, a, b):
        length = norm(x[a, :3] - x[b, :3])
        mid = (x[a] + x[b]) / 2
        d = to_way(mid[:, :3], nodes)
        grow = 1 + np.clip((d - NEAR) / 220, 0, 3)
        out = (length > 14 * grow) & (d < FAR)
        idx = np.flatnonzero(~out & (length > 2 * FINE * grow) & (d < FAR))
        if len(idx):
            # Both sides of an edge see the same points only in the same order.
            i, j = a[idx], b[idx]
            pi, pj = x[i, :3], x[j, :3]
            first = (pi[:, 0] < pj[:, 0]) | ((pi[:, 0] == pj[:, 0]) & ((pi[:, 1] < pj[:, 1]) |
                     ((pi[:, 1] == pj[:, 1]) & (pi[:, 2] < pj[:, 2]))))
            i, j = np.where(first, i, j), np.where(first, j, i)
            steps = np.array([0, .25, .5, .75, 1.])
            rows = (x[i][:, None] * (1 - steps[:, None]) + x[j][:, None] * steps[:, None])
            _, deep, bend = shape(rows.reshape(-1, x.shape[1]), np.repeat(g[i], 5))
            total = (deep + bend).reshape(-1, 5)
            line = total[:, :1] * (1 - steps) + total[:, 4:] * steps
            out[idx] = abs(total - line).max(1) > .5 * grow[idx]
        return out

    v, group, f, tags = split(v, np.repeat(t, 3), f, t, want)
    done, deep, _ = shape(v, group)
    # An edge with a face on one side only must not move: a neighbour that was
    # divided differently would show a crack.
    for _ in range(4):
        spot = np.unique(np.floor(v[:, :3] * 100 + .31371).astype(np.int64), axis=0, return_inverse=True)[1].ravel()
        _, back, count = np.unique(edge_keys(spot, f), return_inverse=True, return_counts=True)
        lone = np.flatnonzero(count[back.ravel()] == 1)
        a, b = f.ravel()[lone], np.roll(f, -1, 1).ravel()[lone]
        low, high = np.full((spot.max() + 1, 3), 1e9), np.full((spot.max() + 1, 3), -1e9)
        np.minimum.at(low, spot, done)
        np.maximum.at(high, spot, done)
        torn = (norm(high - low) > .03)[spot]
        moved = norm(done - v[:, :3]) > .02
        bad = moved[a] | moved[b]
        if not bad.any() and not torn.any():
            break
        segs = np.vstack((segs, np.hstack((v[a[bad], :3], v[b[bad], :3])), np.hstack((v[torn, :3], v[torn, :3]))))
        segs = np.unique(np.round(segs, 3), axis=0)
        done, deep, _ = shape(v, group)
    normal = v[:, 5:8] / np.maximum(norm(v[:, 5:8]), 1e-9)[:, None]
    return done, normal, v[:, 3:5], f, tags, deep


def main():
    args = argparse.ArgumentParser()
    args.add_argument("--sectors", default=SECTORS.get(TAG), help="numbers, comma separated")
    args.add_argument("--facades", action="store_true", help="on top of <Tag>Facades")
    opt = args.parse_args()
    only, out_dir = opt.sectors, OUT
    kitted, front = set(), {}
    if opt.facades:
        from facade_kit import key
        out_dir = Path(TAG + "Facades")
        front = json.loads((out_dir / "spec.json").read_text())
        both = json.loads((OUT / "spec.json").read_text()) if (OUT / "spec.json").exists() else {}
        both = [n for n, row in front["sectors"].items() if n in both and not row.get("relief")]
        if not both:
            return
        only, kitted = ",".join(n[-3:] for n in both), set(front["kits"])
    chosen, _ = chapter.select_maps(chapter.ROOT / "mm/gameinfo.txt")
    mesh.b = chosen.read_bytes()
    nodes = way()
    glb = Glb(SRC)
    looks = {}
    for i, m in enumerate(glb.doc["materials"]):
        depth = next((d for k, d in DEPTH if k in m["name"]), None)
        if depth and "_blend_" not in m["name"] and m.get("alphaMode") != "MASK":
            pic = picture(glb, m["name"], bool(kitted) and key(m["name"]) in kitted)
            if pic is not None:
                looks[i] = (depth, pic, bool(ROOF.search(m["name"])))
    order = {m: k for k, m in enumerate(looks)}
    table = list(looks.values())
    out_dir.mkdir(exist_ok=True)
    spec = json.loads((OUT / "spec.json").read_text()) if only and (OUT / "spec.json").exists() else {}
    titles = glb.doc["materials"]
    numbers = {m["name"]: i for i, m in enumerate(glb.doc["materials"])}
    for item in glb.doc["meshes"]:
        name = item["name"]
        if only and int(name[-3:]) not in map(int, only.split(",")):
            continue
        started = time.time()
        parts, rest = [], []
        if opt.facades:
            glb = Glb(out_dir / (name + ".glb"))
            item, local = glb.doc["meshes"][0], [m["name"] for m in glb.doc["materials"]]
            for part in item["primitives"]:
                part["material"] = numbers[local[part["material"]]]
            glb.doc["materials"] = titles
        painted = any("COLOR_0" in part["attributes"] for part in item["primitives"])
        for part in item["primitives"]:
            at = part["attributes"]
            p, uv = source(glb.array(at["POSITION"]).astype(float)), glb.array(at["TEXCOORD_0"]).astype(float)
            f = glb.array(part["indices"]).reshape(-1, 3).astype(np.int64) if "indices" in part else np.arange(len(p)).reshape(-1, 3)
            keep = np.zeros(len(f), bool)
            if part["material"] in order:
                corner = to_way(p, nodes)[f].min(1)
                middle = to_way(p[f].mean(1), nodes)
                keep = np.minimum(corner, middle) < FAR
            if keep.any():
                parts.append((p, uv, f[keep], order[part["material"]]))
            if not keep.all():
                rest.append((part, p, uv, f[~keep]))
        if not parts:
            continue
        p, n, uv, f, tags, deep = build(parts, table, nodes)
        if deep.max() < .4:
            continue
        out, seen = new_file(), {}
        new_mesh(out, name)
        for k in np.unique(tags):
            label = glb.doc["materials"][list(looks)[k]]["name"]
            white = np.ones((len(p), 4)) if opt.facades and painted else None     # all parts of a mesh or none
            add_part(out, p, n, uv, white, f[tags == k], slot(out, seen, "W_" + label[2:]))
        for part, q, w, g in rest:
            at = part["attributes"]
            nn = glb.array(at["NORMAL"]).astype(float)[:, [0, 2, 1]] * [1, -1, 1]
            colour = glb.array(at["COLOR_0"]) if "COLOR_0" in at else None
            add_part(out, q, nn, w, colour, g, slot(out, seen, glb.doc["materials"][part["material"]]["name"]))
        out.save(str(out_dir / (name + ".glb")))
        if opt.facades:
            front["sectors"][name].update(triangles=int(len(f)) + sum(len(g) for *_, g in rest), slots=list(seen), relief=True)
            (out_dir / "spec.json").write_text(json.dumps(front, indent=1))
        else:
            spec[name] = dict(triangles=int(len(f)), slots=list(seen))
        print(name, "tri", len(f), "deepest %.1f" % deep.max(), "%.0f s" % (time.time() - started), flush=True)
    if opt.facades:
        return
    (OUT / "spec.json").write_text(json.dumps(spec, indent=1))
    print(TAG + "Walls exported", len(spec), sum(s["triangles"] for s in spec.values()), flush=True)


if __name__ == "__main__":
    main()
