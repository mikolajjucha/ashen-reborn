"""Export the Source sky of L00 and L01_A to Private/Sky. Run via bash Tools/sky_export.sh.
Another map (sky_export.sh l02_a) gets its own Private/<tag>Sky and /Game/<tag>Sky.

2D sky faces (skyname), the 3D skybox room around sky_camera (world faces with
their baked lightmaps, translucent/brush faces, static and dynamic props),
light_environment and sky fog. Vertices are written in UE centimetres at the
apparent size seen by the player: conv(scale*(p - sky_camera) - ORIGIN).

A map without sky_camera has no 3D skybox: it gets the 2D faces, sun and fog
only, with no <tag>_room.bin and empty room fields in sky.json.
"""
import collections
import io
import json
import os
import re
import struct
from pathlib import Path

import numpy as np
from PIL import Image

host = Path(os.environ["RB_HOST"])
if not (host / ".ashen-l00-sandbox").is_file():
    raise RuntimeError("Missing RB_HOST sandbox marker")
import actors
import chapter
import codec
import entlump
import mesh
import model
from maps import MAP, OTHERS, TAG

OUT = Path("Private/Sky" if MAP == "l01_a" else f"Private/{TAG}Sky")
ORIGIN = np.array([1408.0, 320.0, -416.0])
FACES = ("rt", "lf", "bk", "ft", "up", "dn")
# Source R_DrawSkyBox: face centre, image-right and image-up directions.
AXES = {
    "rt": ((1, 0, 0), (0, -1, 0), (0, 0, 1)),
    "lf": ((-1, 0, 0), (0, 1, 0), (0, 0, 1)),
    "bk": ((0, 1, 0), (1, 0, 0), (0, 0, 1)),
    "ft": ((0, -1, 0), (-1, 0, 0), (0, 0, 1)),
    "up": ((0, 0, 1), (0, -1, 0), (-1, 0, 0)),
    "dn": ((0, 0, -1), (0, -1, 0), (1, 0, 0)),
}


def conv(p):
    return (np.asarray(p, dtype=float) - ORIGIN) * [2.54, -2.54, 2.54]


def numbers(text):
    return [float(v) for v in re.findall(r"-?\d*\.?\d+", text)]


def linear(rgb):
    return (np.asarray(rgb, dtype=float) / 255.0) ** 2.2


def use_bsp(path):
    mesh.b = model.b = path.read_bytes()
    mesh._pakcache = (None, {})
    mesh._readmatcache, mesh._problems = {}, {}
    mesh._vmtcache, mesh._paircache, mesh._vtfcache = {}, {}, {}


def leaf_area(point):
    planes = mesh.items(1, "4f4x")
    nodes = mesh.lump(5)
    n = 0
    while n >= 0:
        plane, front, back = struct.unpack_from("<iii", nodes, n * 32)
        a, b, c, d = planes[plane]
        n = front if a * point[0] + b * point[1] + c * point[2] - d >= 0 else back
    return struct.unpack_from("<h", mesh.lump(10), (-1 - n) * 32 + 6)[0] & 0x1FF


class Sections:
    def __init__(self):
        self.parts = collections.OrderedDict()

    def add(self, key, pos, uv, uv2, color, tris):
        part = self.parts.setdefault(key, [[], []])
        base = len(part[0])
        for p, t, l, c in zip(pos, uv, uv2, color):
            part[0].append((*p, *t, *l, *c))
        part[1].extend((np.asarray(tris) + base).ravel().tolist())

    def save(self, path):
        data = bytearray(b"AS02" + struct.pack("<I", len(self.parts)))
        for key, (verts, indices) in self.parts.items():
            name = key.encode()
            data += struct.pack("<I", len(name)) + name
            data += struct.pack("<II", len(verts), len(indices))
            data += np.asarray(verts, dtype="<f4").tobytes()
            data += np.asarray(indices, dtype="<u4").tobytes()
        path.write_bytes(data)
        return sum(len(i) for _, i in self.parts.values()) // 3


class Atlas:
    """Source lightmaps packed into one texture, stored as linear light / 4."""

    def __init__(self, size=2048):
        self.image = np.zeros((size, size, 3), dtype=np.float32)
        self.size, self.x, self.y, self.row = size, 0, 0, 0
        self.image[:4, :4] = 1.0  # neutral texel for surfaces without lightmap
        self.x, self.row = 6, 6

    def add(self, lux):
        h, w = lux.shape[:2]
        if self.x + w + 2 > self.size:
            self.x, self.y, self.row = 0, self.y + self.row, 0
        if self.y + h + 2 > self.size:
            raise ValueError("Sky lightmap atlas is full")
        pad = np.pad(lux, ((1, 1), (1, 1), (0, 0)), mode="edge")
        self.image[self.y:self.y + h + 2, self.x:self.x + w + 2] = pad
        origin = (self.x + 1, self.y + 1)
        self.x += w + 2
        self.row = max(self.row, h + 2)
        return origin

    def save(self, path):
        out = np.clip(self.image / 4.0, 0, 1) ** (1 / 2.2)
        Image.fromarray((out * 255 + .5).astype(np.uint8)).save(path)


def translucent(label, dirs):
    params = prop_params(label, dirs)
    return bool(params) and mesh._switch(params, "$translucent")


def cut_out(params):
    """$alphatest: a card whose picture ends before its edge. The accepted skies stay opaque."""
    return MAP in OTHERS and bool(params) and mesh._switch(params, "$alphatest")


def prop_params(label, dirs):
    for d in dirs:
        params = mesh._vmt_params(mesh._cleanpath(d.replace("\\", "/").strip("/") + "/" + label))
        if params:
            return params
    return None


def solid_triangles(tris, uv, alpha):
    """Sky room materials are opaque, so a glow card around a lit window would be a
    flat yellow square: keep only the triangles which are mostly solid."""
    w = np.array([(i, j, 6 - i - j) for i in range(1, 5) for j in range(1, 6 - i)]) / 6.0
    height, width = alpha.shape
    keep = []
    for tri in tris:
        at = (w @ uv[tri]) % 1.0
        keep.append(alpha[(at[:, 1] * height).astype(int), (at[:, 0] * width).astype(int)].mean() > 192)
    return np.asarray(tris)[np.array(keep, bool)]


def export_map(tag, bsp, textures):
    use_bsp(bsp)
    entities = chapter.parse_entities(mesh.lump(0))
    if not any(e.get("classname") == "sky_camera" for e in entities):
        entities = chapter.parse_entities(entlump.text(mesh.b, MAP))  # what the game loads
    by_class = {}
    for e in entities:
        by_class.setdefault(e.get("classname"), []).append(e)
    world = by_class["worldspawn"][0]
    camera = (by_class.get("sky_camera") or [None])[0]
    if camera is None and world["skyname"].lower() == "sky_null":
        raise SystemExit(f"{tag}: brak sky_camera i nieba (sky_null)")
    origin = scale = area = None
    if camera:
        origin = chapter.vector(camera["origin"])
        scale = float(camera["scale"])
        area = leaf_area(origin)
    info = dict(skyname=world["skyname"], sky_camera=origin.tolist() if camera else None, scale=scale,
                textures={})

    def texture(name, image, **settings):
        key = "T_" + re.sub("[^A-Za-z0-9]+", "_", name)
        if key not in textures:
            image.save(OUT / (key + ".png"))
            textures[key] = settings
        return key

    # 2D sky: the faces named by the material of the map's own skyname. Not by the
    # plain set without _hdr: sky_l06_hdr paints all four sides with the white of
    # its top, while the old sky_l06 falls to black at the horizon.
    hdr = world["skyname"].lower()  # the material files are looked up in lower case
    sky = Sections()
    for face in FACES:
        raw = mesh._material_file("skybox/" + hdr + face + ".vmt")
        _, params = mesh._parse_vmt(raw.decode("latin1"))
        path = mesh._cleanpath(params["$basetexture"])
        image = codec.decode(mesh._material_file(path + ".vtf")).convert("RGB")
        key = texture(path, image, clamp=True, sky=True)
        info["textures"][face] = key
        centre, right, up = (np.array(v, dtype=float) for v in AXES[face])
        radius = 3.0e6
        corners, uv = [], []
        for u, v in ((0, 0), (1, 0), (1, 1), (0, 1)):
            d = centre + right * (2 * u - 1) + up * (1 - 2 * v)
            corners.append(d * [1, -1, 1] * radius)
            uv.append((u, v))
        sky.add("sky|" + key, corners, uv, [(0, 0)] * 4, [(.25, .25, .25, 1)] * 4,
                [[0, 1, 2], [0, 2, 3]])
    info["sky_triangles"] = sky.save(OUT / (tag + "_sky.bin"))

    # light_environment and fog.
    env = by_class.get("light_environment")
    sun = None
    ambient = np.zeros(3)
    sunlight = np.zeros(3)
    direction = np.array([0.0, 0.0, -1.0])
    if env:
        env = env[0]
        light = numbers(env["_light"])
        fill = numbers(env["_ambient"])
        pitch = np.radians(float(env.get("pitch", 0)))
        yaw = np.radians(numbers(env["angles"])[1])
        direction = np.array([np.cos(pitch) * np.cos(yaw), np.cos(pitch) * np.sin(yaw), np.sin(pitch)])
        sunlight = linear(light[:3]) * light[3] / 255
        ambient = linear(fill[:3]) * fill[3] / 255
        sun = dict(color=light[:3], brightness=light[3], ambient=fill,
                   travel_ue=(direction * [1, -1, 1]).tolist())
    info["light"] = sun

    def fog(e):
        if not e:
            return None
        return dict(color=numbers(e["fogcolor"])[:3], start=float(e["fogstart"]),
                    end=float(e["fogend"]), enabled=int(e.get("fogenable", 0)),
                    height_color=numbers(e.get("fogcolor_height", e["fogcolor"]))[:3],
                    height_start=float(e.get("fogstart_height", 0)),
                    height_end=float(e.get("fogend_height", 0)))
    info["sky_fog"] = fog(camera)
    info["map_fog"] = fog((by_class.get("env_fog_controller") or [None])[0])
    if camera is None:
        info.update(room_ue=None, lightmap="", props=[], room_triangles=0, sections=[], skipped_faces={})
        print(tag, info["skyname"], "sama kopuła (brak sky_camera)")
        return info

    # World faces of the sky room, plus its visible brush entities.
    leaves = mesh.lump(10)
    leaf_faces = np.frombuffer(mesh.lump(16), "<u2")
    world_faces = set()
    lo, hi = np.full(3, 1e9), np.full(3, -1e9)
    for i in range(len(leaves) // 32):
        rec = struct.unpack_from("<ihh6hHH", leaves, i * 32)
        if rec[2] & 0x1FF != area:
            continue
        lo, hi = np.minimum(lo, rec[3:6]), np.maximum(hi, rec[6:9])
        world_faces.update(leaf_faces[rec[9]:rec[9] + rec[10]].tolist())
    info["room_ue"] = [np.minimum(conv(lo), conv(hi)).tolist(), np.maximum(conv(lo), conv(hi)).tolist()]

    chosen = [(f, np.zeros(3)) for f in sorted(world_faces)]
    models = mesh.items(14, "9f4i")
    for e in by_class.get("func_brush", []):
        p = chapter.vector(e.get("origin", "0 0 0"))
        if e.get("StartDisabled") == "1" or not e.get("model", "").startswith("*") or leaf_area(p) != area:
            continue
        rec = models[int(e["model"][1:])]
        chosen.extend((f, p) for f in range(rec[11], rec[11] + rec[12]))

    strings = mesh.lump(43)
    names = [strings[i:].split(b"\0")[0].decode("latin1").lower() for i, in mesh.items(44, "i")]
    tex = [(names[i], w, h) for i, w, h in mesh.items(2, "12xiii8x")]
    texinfo = mesh.lump(6)
    vertices = np.frombuffer(mesh.lump(3), "<f4").reshape(-1, 3)
    edges = np.frombuffer(mesh.lump(12), "<u2").reshape(-1, 2)
    surfedges = np.frombuffer(mesh.lump(13), "<i4")
    surf = vertices[edges[abs(surfedges), (surfedges < 0).astype(int)]]
    planes = np.array(mesh.items(1, "4f4x"))[:, :3]
    faces = mesh.items(7, "HBxihhh2x4xif28x")
    face_data = mesh.lump(7)
    lighting = mesh.lump(8) or mesh.lump(53)
    atlas = Atlas()
    room = Sections()
    solid = []   # points of the room itself: room_ue is the box of its leaves and may reach over the playable map (L11_C)
    skipped = collections.Counter()
    for index, shift in chosen:
        plane, side, first, count, tid, disp, lightofs, _ = faces[index]
        # texture vectors at 0, lightmap vectors at 56 (this game's 96-byte texinfo)
        axes = np.array([struct.unpack_from("<8f", texinfo, tid * 96 + at) for at in (0, 56)]).reshape(2, 2, 4)
        flags, data_index = struct.unpack_from("<ii", texinfo, tid * 96 + 88)
        name, width, height = tex[data_index]
        if flags & (0x80 | 4 | 2) or name.startswith("tools/") or count < 3 or disp >= 0:
            skipped[name] += 1
            continue
        points = surf[first:first + count].astype(float)
        solid.append(points + shift)
        normal = planes[plane]  # dface.side must not flip it again
        original = mesh.original_name(name)
        kind = "opaque"
        if "water" in original:
            # Only the upper surface of the sea is ever seen.
            if normal[2] < .5 or "beneath" in original:
                continue
            kind = "water"
            key = "water"
        else:
            if "fog" in original:
                kind = "trans"
                raw = mesh._material_file(original + ".vmt")
                _, params = mesh._parse_vmt(raw.decode("latin1"))
                path = mesh._cleanpath(params["$basetexture"])
                key = texture(path, codec.decode(mesh._material_file(path + ".vtf")))
            else:
                pair = mesh._exact(name)
                if pair is None:
                    raise ValueError("No texture for sky face " + name)
                cut = cut_out(mesh._vmt_params(original))
                kind = "mask" if cut else kind
                key = texture(original, pair[0].convert("RGBA" if cut else "RGB"))
        uv = (points @ axes[0, :, :3].T + axes[0, :, 3]) / [max(width, 1), max(height, 1)]
        uv2 = np.full((count, 2), 2.0 / atlas.size)
        if kind != "water" and lightofs >= 0:
            mins_x, mins_y, size_x, size_y = struct.unpack_from("<4i", face_data, index * 56 + 28)
            w, h = size_x + 1, size_y + 1
            texels = np.frombuffer(lighting, "u1", w * h * 4, lightofs).reshape(h, w, 4)
            lux = texels[..., :3] / 255.0 * np.exp2(texels[..., 3].view("i1"))[..., None]
            x, y = atlas.add(lux.astype(np.float32))
            coord = points @ axes[1, :, :3].T + axes[1, :, 3] - [mins_x, mins_y]
            uv2 = (coord + .5 + [x, y]) / atlas.size
        tris = np.array([(0, k, k + 1) for k in range(1, count - 1)])
        cross = np.cross(points[tris[:, 1]] - points[tris[:, 0]], points[tris[:, 2]] - points[tris[:, 0]])
        tris = tris[np.abs(cross @ normal) > .001]
        if not len(tris):
            continue
        apparent = conv(scale * (points + shift - origin))
        room.add(kind + "|" + key, apparent, uv, uv2, [(.25, .25, .25, 1)] * count, tris)

    # Displacements are in no list of leaf faces.
    for plane, side, first, count, tid, disp, lightofs, _ in faces:
        if disp >= 0:
            points = surf[first:first + count].astype(float)
            if leaf_area(points.mean(0) + planes[plane] * 4) == area:
                solid.append(points)

    # Props standing in the sky room: static (game lump) and visible prop_dynamic.
    props = [(n, p, a) for n, p, a in model.props() if leaf_area(p) == area]
    for e in by_class.get("prop_dynamic", []):
        p = chapter.vector(e.get("origin", ""))
        if p is not None and e.get("StartDisabled") != "1" and leaf_area(p) == area:
            props.append((e["model"].lower(), p, numbers(e.get("angles", "0 0 0"))))
    placed = []
    for name, position, angles in props:
        if name.startswith("models/fx/"):
            continue
        _, _, verts, parts, dirs = model.data(name)
        pitch, yaw, roll = np.radians(angles)
        rz = np.array([[np.cos(yaw), -np.sin(yaw), 0], [np.sin(yaw), np.cos(yaw), 0], [0, 0, 1]])
        ry = np.array([[np.cos(pitch), 0, np.sin(pitch)], [0, 1, 0], [-np.sin(pitch), 0, np.cos(pitch)]])
        rx = np.array([[1, 0, 0], [0, np.cos(roll), -np.sin(roll)], [0, np.sin(roll), np.cos(roll)]])
        rotation = rz @ ry @ rx
        xyz = verts[:, 4:7] @ rotation.T + position
        normals = verts[:, 7:10] @ rotation.T
        lit = ambient + sunlight * np.clip(-(normals @ direction), 0, None)[:, None]
        color = np.column_stack([np.clip(lit / 4, 0, 1), np.ones(len(lit))])
        apparent = conv(scale * (xyz - origin))
        for label, tris in parts:
            pair = actors.original(label, dirs)
            if pair is None:
                raise ValueError("No texture for sky prop " + name + " " + label)
            cut = cut_out(prop_params(label, dirs))
            key = texture(label, pair[0].convert("RGBA" if cut else "RGB"))
            if MAP in OTHERS and translucent(label, dirs):
                tris = solid_triangles(tris, verts[:, 10:12], np.asarray(pair[0].convert("RGBA"))[..., 3])
                if not len(tris):
                    continue
            used, inverse = np.unique(tris, return_inverse=True)
            uv2 = np.full((len(used), 2), 2.0 / atlas.size)
            # Model triangles keep the winding used by the other exporters.
            room.add(("mask|" if cut else "prop|") + key, apparent[used], verts[used, 10:12], uv2, color[used],
                     inverse.reshape(-1, 3))
        placed.append(dict(model=name, position=np.asarray(position).tolist()))
        solid.append(np.asarray(position, dtype=float).reshape(1, 3))
    atlas.save(OUT / ("T_Light_" + tag + ".png"))
    textures["T_Light_" + tag] = dict(clamp=True, light=True)
    info["lightmap"] = "T_Light_" + tag
    info["props"] = placed
    if solid:
        solid = conv(np.concatenate(solid))
        info["room_core_ue"] = [solid.min(0).tolist(), solid.max(0).tolist()]
    info["room_triangles"] = room.save(OUT / (tag + "_room.bin"))
    info["sections"] = list(room.parts)
    info["skipped_faces"] = dict(skipped)
    print(tag, info["skyname"], "sky room triangles", info["room_triangles"], "props", len(placed))
    return info


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    textures = {}
    l00 = mesh.root / "ashen_r2/maps/l00.bsp"
    chosen, _ = chapter.select_maps(chapter.ROOT / "mm/gameinfo.txt")
    maps = [export_map("L00", l00, textures)] if MAP == "l01_a" else []
    maps.append(export_map(TAG, chosen, textures))
    # Sea ripples for the L01_A sky room.
    normal = mesh._material_file("ashen5/effects/swell_normal.vtf")
    codec.decode(normal).convert("RGB").save(OUT / "T_Sea_N.png")
    textures["T_Sea_N"] = dict(normal=True)
    (OUT / "sky.json").write_text(json.dumps(dict(maps=maps, textures=textures), indent=1))


if __name__ == "__main__":
    main()
