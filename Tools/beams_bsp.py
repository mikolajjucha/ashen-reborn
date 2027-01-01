"""Geometry of a map for Tools/beams.py: world faces, terrain and solid brush
entities as triangles, with a few ray queries. Source units, read only."""
from __future__ import annotations

import struct
import sys
from pathlib import Path

import numpy as np

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parent / "oryginal")]
import dane_lib
import entlump
import disp_grid

SKY = 0x2 | 0x4          # SURF_SKY2D | SURF_SKY
NODRAW = 0x80
# Brush entities which stand still and block light.
SOLID = ("func_brush", "func_wall", "func_detail", "func_lod")


class Map:
    def __init__(self, name, windows=False):
        data, self.source = dane_lib.map_bytes(name, original=False)
        self.data = data
        self.windows = windows        # True: panes count as surfaces
        found = entlump.loaded(name)
        at, size = struct.unpack_from("<ii", data, 8)
        text = found[0] if found else data[at:at + size]
        self.entities = [dane_lib.ed(p) for p in dane_lib.parse_entities(text.decode("latin1"))]
        self._triangles()
        self.static = list(self._static_props())

    def lump(self, i):
        at, size = struct.unpack_from("<ii", self.data, 8 + i * 16)
        return self.data[at:at + size]

    def _static_props(self):
        """(model, origin, angles) of the static props (this game's 136 byte records)."""
        data = self.data
        at = struct.unpack_from("<i", data, 8 + 35 * 16)[0]
        for index in range(struct.unpack_from("<i", data, at)[0]):
            ident, _f, _v, offset, _l = struct.unpack_from("<4sHHii", data, at + 8 + index * 20)
            if ident == b"prps":
                break
        else:
            return
        count = struct.unpack_from("<i", data, offset)[0]
        names = [data[offset + 4 + 128 * i:offset + 132 + 128 * i].split(b"\0")[0].decode("latin1").lower().replace("\\", "/")
                 for i in range(count)]
        at = offset + 4 + 128 * count
        at += 4 + 2 * struct.unpack_from("<i", data, at)[0]
        for index in range(struct.unpack_from("<i", data, at)[0]):
            values = struct.unpack_from("<6fH", data, at + 4 + index * 136)
            yield names[values[6]], np.array(values[:3]), np.array(values[3:6])

    def _triangles(self):
        vertices = np.frombuffer(self.lump(3), "<f4").reshape(-1, 3).astype(float)
        edges = np.frombuffer(self.lump(12), "<u2").reshape(-1, 2)
        surf = np.frombuffer(self.lump(13), "<i4")
        ring = vertices[edges[np.abs(surf), (surf < 0).astype(int)]]
        planes = np.frombuffer(self.lump(1), "<f4").reshape(-1, 5)[:, :3]
        faces = self.lump(7)
        info = self.lump(6)                      # 96 byte records: flags, texdata at 88
        strings = self.lump(43)
        table = np.frombuffer(self.lump(44), "<i4")
        names = [strings[i:strings.index(b"\0", i)].decode("latin1").lower() for i in table]
        texdata = np.frombuffer(self.lump(2), "<i4").reshape(-1, 8)
        models = self.lump(14)                   # 52 bytes here, first face and count at 44
        disp = self.lump(26)
        dverts = np.frombuffer(self.lump(33), "<f4").reshape(-1, 5)

        tris, sky, normals, textures = [], [], [], []

        def face(index, shift):
            plane, side, first, count, tid, di = struct.unpack_from("<HBxihhh", faces, index * 56)
            flags, data_index = struct.unpack_from("<ii", info, tid * 96 + 88)
            if count < 3:
                return
            name = names[texdata[data_index][3]]
            is_sky = bool(flags & SKY) or name.startswith("tools/toolsskybox")
            if not is_sky and (name.startswith("tools/") or flags & NODRAW):
                return
            if not is_sky and not self.windows and ("glass" in name or "water" in name or "window" in name or "vitr" in name):
                return                           # light passes
            points = ring[first:first + count] + shift
            if di >= 0:
                if len(points) != 4:
                    return
                start = np.array(struct.unpack_from("<3f", disp, di * 176))
                vstart = struct.unpack_from("<i", disp, di * 176 + 12)[0]
                power = struct.unpack_from("<i", disp, di * 176 + 20)[0]
                rot = int(np.argmin(np.linalg.norm(points - (start + shift), axis=1)))
                c = np.roll(points, -rot, axis=0)
                n = (1 << power) + 1
                t = np.linspace(0, 1, n)
                left = c[0] + np.outer(t, c[1] - c[0])
                right = c[3] + np.outer(t, c[2] - c[3])
                grid = left[:, None, :] + t[None, :, None] * (right - left)[:, None, :]
                offs = dverts[vstart:vstart + n * n]
                grid = grid + (offs[:, :3] * offs[:, 3:4]).reshape(n, n, 3)
                new = grid.reshape(-1, 3)[disp_grid.triangles(n)[:, [0, 2, 1]]]
            else:
                new = np.array([(points[0], points[k], points[k + 1]) for k in range(1, count - 1)])
            normal = planes[plane] * (-1 if side else 1)
            tris.append(new)
            sky.append(np.full(len(new), is_sky))
            normals.append(np.tile(normal, (len(new), 1)))
            textures.extend([name] * len(new))

        first, count = struct.unpack_from("<2i", models, 44)
        for index in range(count):
            face(first + index, 0.0)
        for e in self.entities:
            if e.get("classname") not in SOLID or not e.get("model", "").startswith("*"):
                continue
            if e.get("StartDisabled") == "1" or e.get("solidity") == "1":
                continue
            if e.get("rendermode", "0") not in ("0", ""):
                continue
            m = int(e["model"][1:])
            first, count = struct.unpack_from("<2i", models, m * 52 + 44)
            origin = np.array([float(v) for v in e.get("origin", "0 0 0").split()])
            for index in range(count):
                face(first + index, origin)

        self.tris = np.concatenate(tris)
        self.sky = np.concatenate(sky)
        self.normals = np.concatenate(normals)
        self.textures = textures
        self.low = self.tris.min(axis=(0, 1))
        self.high = self.tris.max(axis=(0, 1))

    def ray(self, start, way, length=20000.0, skip=1.0):
        """(distance, is_sky) of the first triangle along a single ray, or (None, False)."""
        a = self.tris[:, 0]
        e1, e2 = self.tris[:, 1] - a, self.tris[:, 2] - a
        h = np.cross(way, e2)
        det = np.einsum("ij,ij->i", e1, h)
        ok = np.abs(det) > 1e-8
        inv = np.where(ok, 1.0 / np.where(ok, det, 1), 0)
        s = start - a
        u = np.einsum("ij,ij->i", s, h) * inv
        q = np.cross(s, e1)
        v = (q @ way) * inv
        t = np.einsum("ij,ij->i", e2, q) * inv
        hit = ok & (u >= -1e-6) & (v >= -1e-6) & (u + v <= 1 + 1e-6) & (t > skip) & (t < length)
        if not hit.any():
            return None, False
        k = np.where(hit)[0][np.argmin(t[hit])]
        return float(t[k]), bool(self.sky[k])

    def parallel(self, way, cell=128.0):
        """Fast queries for many rays with the same direction."""
        return Parallel(self, way, cell)


class Parallel:
    """Triangles in a frame whose third axis is the ray, binned across it."""

    def __init__(self, world, way, cell):
        way = np.asarray(way, float) / np.linalg.norm(way)
        side = np.cross(way, (0.0, 0.0, 1.0) if abs(way[2]) < .95 else (1.0, 0.0, 0.0))
        side /= np.linalg.norm(side)
        self.frame = np.stack([side, np.cross(way, side), way])
        self.cell = cell
        t = world.tris @ self.frame.T
        self.a = t[:, 0]
        self.e1, self.e2 = t[:, 1] - self.a, t[:, 2] - self.a
        self.det = self.e1[:, 0] * self.e2[:, 1] - self.e1[:, 1] * self.e2[:, 0]
        self.sky = world.sky
        keep = np.abs(self.det) > 1e-6
        low = np.floor(t[..., :2].min(axis=1) / cell).astype(int)
        high = np.floor(t[..., :2].max(axis=1) / cell).astype(int)
        bins = {}
        for k in np.where(keep)[0]:
            for i in range(low[k, 0], high[k, 0] + 1):
                for j in range(low[k, 1], high[k, 1] + 1):
                    bins.setdefault((i, j), []).append(k)
        self.bins = {key: np.array(v) for key, v in bins.items()}

    def hits(self, points, skip=1.0):
        """Per point: distance to the first triangle (inf when none) and whether it is sky."""
        p = points @ self.frame.T
        dist = np.full(len(p), np.inf)
        sky = np.zeros(len(p), bool)
        keys = np.floor(p[:, :2] / self.cell).astype(int)
        order = np.lexsort((keys[:, 1], keys[:, 0]))
        start = 0
        while start < len(order):
            key = keys[order[start]]
            end = start
            while end < len(order) and (keys[order[end]] == key).all():
                end += 1
            rows = order[start:end]
            start = end
            ids = self.bins.get((int(key[0]), int(key[1])))
            if ids is None:
                continue
            for block in range(0, len(rows), 256):
                r = rows[block:block + 256]
                d = p[r][:, None, :] - self.a[ids][None]
                u = (d[..., 0] * self.e2[ids, 1] - d[..., 1] * self.e2[ids, 0]) / self.det[ids]
                v = (self.e1[ids, 0] * d[..., 1] - self.e1[ids, 1] * d[..., 0]) / self.det[ids]
                depth = self.a[ids, 2] + u * self.e1[ids, 2] + v * self.e2[ids, 2] - p[r, 2][:, None]
                ok = (u >= -1e-6) & (v >= -1e-6) & (u + v <= 1 + 1e-6) & (depth > skip)
                depth = np.where(ok, depth, np.inf)
                best = np.argmin(depth, axis=1)
                found = depth[np.arange(len(r)), best]
                dist[r] = found
                sky[r] = np.where(np.isfinite(found), self.sky[ids[best]], False)
        return dist, sky
