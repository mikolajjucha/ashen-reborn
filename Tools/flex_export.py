"""FL01: face shapes of the RIG1 characters for UE (Docs/ANIMACJA.md, FW01).

Reads the owned MDL v44 files and writes <model>.flex next to <model>.rig.
Vertex numbers are those of the .rig file. The subdivided geometry of
L00RigLook gets its own <model>.look.flex: a new vertex takes the mean of the
two ends of its edge. No file: the face stays still.

Version 2 adds the eyes: <model>.eye<k>.png (ball) and <model>.iris<k>.png
(iris and pupil, alpha) for eye k of the .flex file.

  python3 Tools/flex_export.py [--private DIR] [L00Rig L01Rig L02Rig]
"""
from pathlib import Path
import argparse
import json
import os
import re
import struct
import sys

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
VERSION = 2
ROW = np.dtype([("v", "<u2"), ("speed", "u1"), ("side", "u1"), ("d", "<f2", 3), ("n", "<f2", 3)])
WEIGHTS = 72  # FW01


def ints(b, p, n):
    return struct.unpack_from("<%di" % n, b, p)


def floats(b, p, n):
    return struct.unpack_from("<%df" % n, b, p)


def text(b, p):
    return b[p:b.index(b"\0", p)].decode("latin1").lower().replace("\\", "/")


def eye_images(b, eyes, get, decode, file):
    """Ball and iris textures of the "Eyes" materials. Their $glint is not
    needed: studiorender draws its own from the lights (2c031b90)."""
    n, at = ints(b, 212, 2)
    folders = [text(b, ints(b, at + 4 * i, 1)[0]).strip("/") for i in range(n)]
    for k, e in enumerate(eyes):
        for folder in folders:
            try:
                vmt = get("mm/materials/%s/%s.vmt" % (folder, e["texture"])).decode("latin1").lower()
                break
            except KeyError:
                continue
        else:
            raise ValueError("no material of " + e["texture"])
        value = dict(re.findall(r'"?(\$\w+)"?[ \t]+"?([^"\s]+)', re.sub(r"//.*", "", vmt)))
        e["flags"] = int(value.get("$nolight", "0") == "1")
        for key, name in (("$basetexture", "eye"), ("$iris", "iris")):
            image = decode(get("mm/materials/%s.vtf" % value[key].replace("\\", "/")))
            if not hasattr(image, "save"):
                from PIL import Image
                image = Image.fromarray(np.asarray(image))
            image = image.convert("RGBA" if name == "iris" else "RGB")
            image.save(file.with_name("%s.%s%d.png" % (file.stem, name, k)))


def read(b):
    """Shapes and eyes of an MDL v44; vertices numbered as in the .rig file."""
    shapes, eyes = [], []
    textures, texture_at = ints(b, 204, 2)
    skin_at = ints(b, 228, 1)[0]
    parts, at = ints(b, 232, 2)
    for part in range(at, at + 16 * parts, 16):
        _, models, _, first = ints(b, part, 4)
        for m in range(part + first, part + first + 148 * models, 148):
            base = ints(b, m + 84, 1)[0] // 48
            meshes, mesh_at = ints(b, m + 72, 2)
            count, eye_at = ints(b, m + 100, 2)
            first_eye = len(eyes)
            for q in range(m + eye_at, m + eye_at + 172 * count, 172):
                eyes.append(dict(bone=ints(b, q + 4, 1)[0], org=floats(b, q + 8, 3), zoffset=floats(b, q + 20, 1)[0],
                                 radius=floats(b, q + 24, 1)[0],
                                 up=floats(b, q + 28, 3), forward=floats(b, q + 40, 3), iris=floats(b, q + 60, 1)[0],
                                 raise_lower=ints(b, q + 68, 6), targets=floats(b, q + 92, 6), lids=ints(b, q + 116, 2)))
            for h in range(m + mesh_at, m + mesh_at + 116 * meshes, 116):
                offset = base + ints(b, h + 12, 1)[0]
                kind, which = ints(b, h + 24, 2)
                if kind == 1:  # the ball of eye `which`, not in eye order
                    number = struct.unpack_from("<h", b, skin_at + 2 * ints(b, h, 1)[0])[0]
                    if not 0 <= number < textures or not 0 <= which < count:
                        raise ValueError("eye mesh")
                    t = texture_at + 64 * number
                    eyes[first_eye + which]["texture"] = text(b, t + ints(b, t, 1)[0])
                flexes, flex_at = ints(b, h + 16, 2)
                for q in range(h + flex_at, h + flex_at + 60 * flexes, 60):
                    desc, *target = struct.unpack_from("<i4f", b, q)
                    n, rows_at, pair = ints(b, q + 20, 3)
                    rows = np.frombuffer(b, ROW, n, q + rows_at).copy()
                    if b[q + 32] or not n:
                        raise ValueError("unsupported vertex animation")
                    if rows["v"].max() + offset > 65535:
                        raise ValueError("vertex number")
                    rows["v"] += offset
                    shapes.append((desc, pair or desc, target, rows))
    return ints(b, 260, 1)[0], shapes, eyes


def rig_geometry(path):
    b = path.read_bytes()
    bones, verts, indices, sections = struct.unpack_from("<4I", b, 8)
    at = 32 + 84 * bones
    v = np.frombuffer(b, np.dtype([("f", "<f4", 8), ("rest", "u1", 20)]), verts, at)["f"]
    at += 52 * verts
    tri = np.frombuffer(b, "<u4", indices, at).reshape(-1, 3)
    at += 4 * indices
    names = [b[p:p + 64].split(b"\0")[0].decode() for p in range(at, at + 72 * sections, 72)]
    return v.astype(float), tri, names


def edge_ends(old, tri, new):
    """The original edge of each vertex added by Tools/rig_look.py."""
    n = len(old)
    if len(new) < n or np.abs(new[:n, [0, 1, 2, 6, 7]] - old[:, [0, 1, 2, 6, 7]]).max() > 1e-4:
        raise ValueError("other base geometry")
    e = np.unique(np.sort(np.concatenate([tri[:, [0, 1]], tri[:, [1, 2]], tri[:, [2, 0]]]), axis=1), axis=0)
    a, b = old[e[:, 0]], old[e[:, 1]]
    uv, mid, size = (a[:, 6:] + b[:, 6:]) / 2, (a[:, :3] + b[:, :3]) / 2, np.linalg.norm(a[:, :3] - b[:, :3], axis=1)
    out = []
    for x in new[n:]:
        near = np.flatnonzero(np.abs(uv - x[6:]).max(axis=1) < 2e-5)
        if not len(near):
            raise ValueError("added vertex without an edge")
        gap = np.linalg.norm(mid[near] - x[:3], axis=1)
        k = gap.argmin()
        if gap[k] > .5 * size[near[k]] + 1e-3:
            raise ValueError("added vertex far from its edge")
        out.append(e[near[k]])
    return np.array(out, dtype=int).reshape(-1, 2)


def refine(shapes, count, ends):
    result = []
    for desc, pair, target, rows in shapes:
        where = np.full(count, -1)
        where[rows["v"]] = np.arange(len(rows))
        extra = []
        for k, (a, b) in enumerate(ends):
            hit = [rows[i] for i in (where[a], where[b]) if i >= 0]
            if not hit:
                continue
            r = np.zeros((), ROW)
            r["v"] = count + k
            for name in ("speed", "side"):
                r[name] = round(sum(float(x[name]) for x in hit) / len(hit))
            for name in ("d", "n"):
                r[name] = sum(x[name].astype(float) for x in hit) / 2
            extra.append(r)
        result.append((desc, pair, target, np.concatenate([rows, np.array(extra, ROW)]) if extra else rows))
    return result


def refine_tree(shapes, count, ends):
    """The same for geometry split more than once: ends[k] may name added vertices."""
    total = count + len(ends)
    if total > 65536 or (ends.max(axis=1) >= np.arange(count, total)).any():
        raise ValueError("vertex tree")
    steps, done = [], count
    while done < total:
        ready = np.flatnonzero(ends[done - count:].max(axis=1) >= done)
        stop = done + int(ready[0]) if len(ready) else total
        steps.append((done, stop))
        done = stop
    result = []
    for desc, pair, target, rows in shapes:
        have, move = np.zeros(total, bool), np.zeros((total, 6))
        label = np.zeros((total, 2))
        have[rows["v"]] = True
        move[rows["v"]] = np.concatenate([rows["d"], rows["n"]], axis=1)
        label[rows["v"]] = np.stack([rows["speed"], rows["side"]], axis=1)
        for a, b in steps:
            x, y = ends[a - count:b - count].T
            n = have[x].astype(int) + have[y]
            have[a:b] = n > 0
            move[a:b] = (move[x] + move[y]) / 2
            label[a:b] = (label[x] + label[y]) / np.maximum(n, 1)[:, None]
        own = count + np.flatnonzero(have[count:])
        extra = np.zeros(len(own), ROW)
        extra["v"] = own
        extra["d"], extra["n"] = move[own, :3], move[own, 3:]
        extra["speed"], extra["side"] = np.rint(label[own]).T
        result.append((desc, pair, target, np.concatenate([rows, extra])))
    return result


def write(path, count, weights, shapes, eyes, sections):
    used = {x for s in shapes for x in s[:2]} | {x for e in eyes for x in (*e["raise_lower"], *e["lids"])}
    if min(used) < 0 or max(used) >= min(weights, WEIGHTS):
        raise ValueError("weight number")
    if max(int(s[3]["v"].max()) for s in shapes) >= count:
        raise ValueError("vertex outside the .rig")
    out, first = [], 0
    rows = sum(len(s[3]) for s in shapes)
    out.append(struct.pack("<4s6I", b"FL01", VERSION, count, weights, len(shapes), rows, len(eyes)))
    for desc, pair, target, r in shapes:
        out.append(struct.pack("<2I4f2I", desc, pair, *target, first, len(r)))
        first += len(r)
    out += [s[3].tobytes() for s in shapes]
    for e in eyes:
        # Sections are called <texture> or <model>__<texture>.
        name = e["texture"].split("/")[-1]
        own = [i for i, x in enumerate(sections) if x.lower().split("__")[-1] == name]
        if len(own) != 1:
            raise ValueError("eye section " + name)
        out.append(struct.pack("<i3ff3f3ff6i6f2iifi", e["bone"], *e["org"], e["radius"], *e["up"], *e["forward"],
                               e["iris"], *e["raise_lower"], *e["targets"], *e["lids"], own[0], e["zoffset"], e["flags"]))
    path.write_bytes(b"".join(out))
    return rows


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--private", type=Path, default=ROOT / "Private")
    p.add_argument("rigs", nargs="*", default=["L00Rig", "L01Rig", "L02Rig"])
    a = p.parse_args()
    private = a.private.resolve()
    sys.path.insert(0, str(ROOT / "Tools"))
    os.chdir(private)
    from codec import decode, get
    for rig in a.rigs:
        folder = private / rig
        for name, entry in json.loads((folder / "manifest.json").read_text())["models"].items():
            if not name.startswith("models/npc/"):
                continue
            try:
                b = get("mm/" + name)
            except KeyError:
                continue
            if b[:4] != b"IDST" or ints(b, 4, 1)[0] != 44 or not ints(b, 260, 1)[0]:
                continue
            weights, shapes, eyes = read(b)
            file = folder / entry["file"]
            if not shapes:
                continue
            eye_images(b, eyes, get, decode, file)
            v, tri, sections = rig_geometry(file)
            out = file.with_suffix(".flex")
            n = write(out, len(v), weights, shapes, eyes, sections)
            print(rig, out.name, "vertices", len(v), "weights", weights, "shapes", len(shapes), "rows", n)
            look = private / (rig + "Look") / file.name
            if look.is_file():
                fine, _, sections = rig_geometry(look)
                dense = refine(shapes, len(v), edge_ends(v, tri, fine))
                out = file.with_suffix(".look.flex")
                n = write(out, len(fine), weights, dense, eyes, sections)
                print(rig, out.name, "vertices", len(fine), "rows", n)
            # Geometry with relief (rig_look.py fine()): parents in a file of their own.
            look = look.with_name(file.stem + "_fine.rig")
            if look.is_file():
                fine, _, sections = rig_geometry(look)
                ends = np.load(look.with_name(file.stem + "_fine.ends.npy"))
                if len(v) + len(ends) != len(fine):
                    raise ValueError("other geometry with relief")
                out = file.with_suffix(".fine.flex")
                n = write(out, len(fine), weights, refine_tree(shapes, len(v), ends), eyes, sections)
                print(rig, out.name, "vertices", len(fine), "rows", n)


if __name__ == "__main__":
    main()
