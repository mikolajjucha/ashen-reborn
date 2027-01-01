#!/usr/bin/env python3
"""Bluszcz na zewnętrznych murach: Private/<Tag>Ivy/{<sektor>_L0.glb,_L1.glb,meta.json} (AshenIvy.h).

Korzeń stoi tylko tam, gdzie kamienny mur pod gołym niebem styka się z ziemią, trawą albo mchem.
Pędy idą po ścianach BSP losowym krokiem; zawracają przed krawędzią muru, rekwizytem i otworem.
Otwory (okna, drzwi, łuki) pochodzą z tych samych kształtów co bryły fasad: facade_kit.py i
facade_masks.json, naniesione na ścianę przez jej UV. Liście i kora: jeden atlas z części CC0.
Reguły i wyjątki wyłącznie w Unreal/Config/LightLib/ivy.json; stałe ziarno, wynik powtarzalny.

  python3 -I Tools/ivy.py --fetch            LeafSet017 i LeafSet029 (ambientCG, CC0)
  python3 Tools/ivy.py --atlas               Private/Ivy/atlas.png
  RB_HOST=... python3 Tools/ivy.py <mapa>...|all
  Runs/ue-slot.sh import bash Tools/ivy_import.sh L01 L02     /Game/Ivy (ivy_import.py)
"""
import collections, json, math, os, re, struct, sys, time, zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "Tools"), str(ROOT / "Tools/oryginal")]
if "--fetch" in sys.argv:
    import veg_fetch
    veg_fetch.OUT = ROOT / "Private/Ivy/src"
    rows = [veg_fetch.ambient(n) for n in ("LeafSet017", "LeafSet029")]
    (ROOT / "Private/Ivy/manifest.json").write_text(json.dumps(dict(assets=rows), indent=1) + "\n")
    sys.exit()

import numpy as np
from PIL import Image

CM = 2.54
CONFIG = json.loads((ROOT / "Unreal/Config/LightLib/ivy.json").read_text())
CELLS = 4                      # atlas: 4 x 4 pictures, 14 leaves, the last one is bark
LEAVES = 14
VOX = 5.                       # Source units: grid of the forbidden places
ORIGIN = np.array([1408., 320., -416.])


# ---- atlas ---------------------------------------------------------------

def atlas(size=256):
    """Leaves pointing up, colour relative to its mean (0.25, as in Tools/veg_meshes.py)."""
    import veg_meshes
    src = ROOT / "Private/Ivy/src"
    boxes = [("LeafSet017", b, 0) for b in ((30, 5, 270, 232), (430, 32, 615, 222), (40, 252, 288, 480), (435, 272, 640, 450), (28, 480, 305, 695), (410, 480, 632, 688))]
    boxes += [("LeafSet029", (x0, y0, x1, y1), 90) for y0, y1 in ((25, 217), (240, 462), (475, 695)) for x0, x1 in ((8, 228), (240, 462), (488, 690))][:8]
    sheet = np.zeros((CELLS * size, CELLS * size, 4))
    sheet[..., :3] = .25
    for i, (name, box, turn) in enumerate(boxes):
        rgb = Image.open(src / name / f"{name}_2K-JPG_Color.jpg").convert("RGB")
        a = Image.open(src / name / f"{name}_2K-JPG_Opacity.jpg").convert("L")
        box = [v * rgb.width / 700 for v in box]
        cut = lambda im: im.crop(tuple(int(v) for v in box)).rotate(turn, expand=True)
        rgb, a = cut(rgb), cut(a)
        ys, xs = np.nonzero(np.asarray(a) > 128)
        k = (size - 16) / max(np.ptp(xs), np.ptp(ys))
        frame = (xs.min(), ys.min(), xs.max() + 1, ys.max() + 1)
        new = tuple(max(1, int((frame[j + 2] - frame[j]) * k)) for j in (0, 1))
        rgb, a = (np.asarray(im.crop(frame).resize(new, Image.Resampling.LANCZOS), float) / 255 for im in (rgb, a))
        lin = np.where(rgb <= .04045, rgb / 12.92, ((rgb + .055) / 1.055) ** 2.4)
        lum = lin @ [.2126, .7152, .0722]
        inside = a > .6
        mean = lum[inside].mean()
        own = lin / np.maximum(lum, 1e-3)[..., None]
        own = own / own[inside].mean(0)
        # Contrast of the veins softened, a little of the blotches' own hue kept.
        rel = (lum / mean)[..., None] ** .7 * (1 + .45 * (np.clip(own, .5, 1.8) - 1)) * .25
        cell = np.zeros((size, size, 4)); cell[..., :3] = .25
        x, y = (size - new[0]) // 2, size - 8 - new[1]
        cell[y:y + new[1], x:x + new[0], :3] = np.where(a[..., None] > .5, rel, .25)
        cell[y:y + new[1], x:x + new[0], 3] = a
        # Colour runs on past the edge, so small mips do not pick up the background.
        known = cell[..., 3] > .6
        for _ in range(24):
            tot, n = np.zeros((size, size, 3)), np.zeros((size, size))
            for s, ax in ((1, 0), (-1, 0), (1, 1), (-1, 1)):
                m = np.roll(known, s, ax)
                tot += np.roll(cell[..., :3], s, ax) * m[..., None]; n += m
            new_ = ~known & (n > 0)
            cell[new_, :3] = tot[new_] / n[new_][:, None]
            known |= new_
        r, c = divmod(i, CELLS)
        sheet[r * size:(r + 1) * size, c * size:(c + 1) * size] = cell
    rand = np.random.default_rng(3)
    along = np.kron(rand.random((16, 32)), np.ones((size // 16, size // 32)))
    for _ in range(8):
        along = (along + np.roll(along, 1, 0) + np.roll(along, -1, 0) + np.roll(along, 1, 1)) / 4
    across = np.sin(np.linspace(0, math.pi, size))[None] ** .6
    bark = .25 * (.45 + .75 * across) * (.55 + .9 * along)
    at = (CELLS - 1) * size
    sheet[at:, at:, :3] = bark[..., None]; sheet[at:, at:, 3] = 1
    out = sheet.copy()
    v = np.clip(out[..., :3], 0, 1)
    out[..., :3] = np.where(v <= .0031308, v * 12.92, 1.055 * v ** (1 / 2.4) - .055)
    Image.fromarray((np.clip(out, 0, 1) * 255 + .5).astype(np.uint8), "RGBA").save(ROOT / "Private/Ivy/atlas.png")
    print("atlas", out.shape)


if "--atlas" in sys.argv:
    atlas()
    sys.exit()

os.environ.setdefault("RB_PBR", "")
import facade_kit as kits
import mesh
import veg
from light_lib import MAPS, tag_of

unit = lambda v: v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-9)


# ---- geometry ------------------------------------------------------------

def spread(tri, step):
    """Points no more than step apart on triangles: (point, triangle, barycentric)."""
    edge = np.linalg.norm(tri - np.roll(tri, 1, 1), axis=2).max(1)
    n = np.maximum(1, np.ceil(edge / step)).astype(int)
    n = 2 ** np.ceil(np.log2(n)).astype(int)
    P, T, W = [], [], []
    for k in np.unique(n):
        u, v = np.meshgrid(np.arange(k + 1) / k, np.arange(k + 1) / k)
        ok = u + v <= 1.0001
        w = np.column_stack([1 - u[ok] - v[ok], u[ok], v[ok]])
        rows = np.where(n == k)[0]
        for part in np.array_split(rows, max(1, len(rows) * len(w) // 2000000 + 1)):
            P.append(np.einsum("kj,tjd->tkd", w, tri[part]).reshape(-1, 3))
            T.append(np.repeat(part, len(w))); W.append(np.tile(w, (len(part), 1)))
    if not P:
        return np.zeros((0, 3)), np.zeros(0, int), np.zeros((0, 3))
    return np.concatenate(P), np.concatenate(T), np.concatenate(W)


def pack(c):
    c = np.asarray(c).astype(np.int64) + 1048576
    return (c[..., 0] << 42) | (c[..., 1] << 21) | c[..., 2]


def unpack(v):
    return np.stack([v >> 42, (v >> 21) & 0x1FFFFF, v & 0x1FFFFF], -1) - 1048576


def cells_of(p, size):
    """The different cells of these points."""
    return unpack(np.unique(pack(np.floor(p / size))))


class Grid:
    """Short rays against the triangles around the given cells."""
    CELL, PAD = 64., 30.

    def __init__(self, tri, wanted):
        self.tri, self.a = tri, tri[:, 0]
        self.e1, self.e2 = tri[:, 1] - self.a, tri[:, 2] - self.a
        self.normal = unit(np.cross(self.e1, self.e2))
        low = np.floor((tri.min(1) - self.PAD) / self.CELL).astype(int)
        high = np.floor((tri.max(1) + self.PAD) / self.CELL).astype(int)
        half = self.CELL * .5
        size = (high - low + 1).prod(1)
        codes = pack(wanted)
        order = np.argsort(codes); codes = codes[order]
        cell, who = [], []
        for n in np.unique(size[size <= 216]):
            rows = np.where(size == n)[0]
            for part in np.array_split(rows, len(rows) * n // 3000000 + 1):
                wide = high[part] - low[part] + 1
                i = np.arange(n)[None]
                c = low[part][:, None] + np.stack([i // (wide[:, [1]] * wide[:, [2]]), i // wide[:, [2]] % wide[:, [1]], i % wide[:, [2]]], -1)
                code = pack(c)
                at = np.minimum(np.searchsorted(codes, code), max(len(codes) - 1, 0))
                t, j = np.nonzero(codes[at] == code) if len(codes) else (np.zeros(0, int),) * 2
                cell.append(order[at[t, j]]); who.append(part[t])
        for k in np.where(size > 216)[0]:
            i = np.where(((wanted >= low[k]) & (wanted <= high[k])).all(1))[0]
            i = i[np.abs((wanted[i] * self.CELL + half - self.a[k]) @ self.normal[k]) < half * 1.8 + self.PAD]
            cell.append(i); who.append(np.full(len(i), k))
        cell, who = np.concatenate(cell), np.concatenate(who)
        by = np.argsort(cell, kind="stable")
        edge = np.searchsorted(cell[by], np.arange(len(wanted) + 1))
        who = who[by]
        self.bins = {tuple(c): who[edge[i]:edge[i + 1]] for i, c in enumerate(wanted.tolist()) if edge[i + 1] > edge[i]}

    def cast(self, p, d, length):
        """(distance or inf, triangle, barycentric) per ray; both sides of a triangle count."""
        out, which, bary = np.full(len(p), np.inf), np.full(len(p), -1), np.zeros((len(p), 3))
        if not len(p):
            return out, which, bary
        cells, back = np.unique(pack(np.floor(p / self.CELL)), return_inverse=True)
        cells = unpack(cells)
        order = np.argsort(back, kind="stable")
        edge = np.searchsorted(back[order], np.arange(len(cells) + 1))
        for i, c in enumerate(cells.tolist()):
            ids = self.bins.get(tuple(c))
            if ids is None:
                continue
            for at in range(edge[i], edge[i + 1], 1024):
                r = order[at:min(at + 1024, edge[i + 1])]
                e1, e2 = self.e1[ids][None], self.e2[ids][None]
                way, s = d[r][:, None], p[r][:, None] - self.a[ids][None]
                h = np.cross(way, e2)
                det = (e1 * h).sum(-1)
                inv = np.where(np.abs(det) > 1e-7, 1 / np.where(np.abs(det) > 1e-7, det, 1), 0)
                u = (s * h).sum(-1) * inv
                q = np.cross(s, e1)
                v = (way * q).sum(-1) * inv
                t = (e2 * q).sum(-1) * inv
                t = np.where((inv != 0) & (u > -1e-4) & (v > -1e-4) & (u + v < 1.0001) & (t >= 0) & (t <= length), t, np.inf)
                k = t.argmin(1); n = np.arange(len(r))
                good = np.isfinite(t[n, k])
                out[r] = t[n, k]
                which[r] = np.where(good, ids[k], -1)
                bary[r] = np.column_stack([1 - u[n, k] - v[n, k], u[n, k], v[n, k]]) * good[:, None]
        return out, which, bary


# ---- openings ------------------------------------------------------------

HOLES = re.compile(r"window|door|porte|gate|vitr|glass|arch|[0-9]win|facade")


def openings(name, known, cache={}):
    """(mask of windows, doors and arches in the picture, uv factor) or None: nothing there.
    The mask comes from the shapes the facade bodies are made of."""
    key = mesh.original_name(mesh._cleanpath(name) or name).replace("/", "_")
    if key in cache:
        return cache[key]
    out = None
    pair = mesh.vmt_pair(name)
    if pair and max(pair[0].size) > 16:
        colour, normal = pair
        shapes, how = kits.shapes_of(key, colour.convert("RGB"), normal.convert("RGB") if normal is not None else None, known)
        W, H = colour.size
        mask = np.zeros((128, 128), bool)
        for row in shapes:
            if not ("panel" in row or "rib" in row):
                continue
            pts = np.concatenate([p for p, _ in kits.strips(row, (W, H), 8)])
            copies = [pts + np.array(s) for s in [(0, 0), *row.get("repeat", ())]]
            if "mirror" in row:
                copies += [p * [-1, 1] + [2 * row["mirror"], 0] for p in copies]
            for p in copies:
                (x0, y0), (x1, y1) = np.floor(p.min(0) / [W, H] * 128).astype(int), np.ceil(p.max(0) / [W, H] * 128).astype(int)
                mask[np.ix_(np.arange(y0, max(y1, y0 + 1)) % 128, np.arange(x0, max(x1, x0 + 1)) % 128)] = True
        if not mask.any() and how != "drawn" and HOLES.search(key.rsplit("_", 1)[-1] if "facade" not in key else key):
            mask[:] = True             # a picture of an opening nobody has outlined
        if mask.any():
            out = mask
    cache[key] = out
    return out


def in_mask(mask, uv):
    q = (uv % 1 * 128).astype(int) % 128
    return mask[q[:, 1], q[:, 0]]


# ---- one map -------------------------------------------------------------

def clock(label, last=[time.time()]):
    if os.environ.get("RB_IVY_LOG"):
        print(f"   {time.time() - last[0]:6.1f} s {label}", flush=True)
    last[0] = time.time()


class Site:
    def __init__(self, name, cfg):
        clock("start")
        self.cfg, self.name = cfg, name
        world = self.world = veg.World(name)
        clock("mapa")
        veg.Material.cache.clear()
        openings.__defaults__[0].clear()
        known = kits.data()
        W = cfg["wall"]
        names = [s[0] for s in world.surfaces]
        self.labels = [mesh.original_name(n).rsplit("/", 1)[-1] for n in names]
        solid = np.concatenate(world.solid)
        own = np.concatenate([np.full(len(s[1]), i) for i, s in enumerate(world.surfaces)])
        # World faces come first in world.solid, in the order of world.surfaces.
        first = len(own)
        assert np.array_equal(solid[:first:997], np.concatenate([s[1] for s in world.surfaces])[::997])
        self.owner = np.r_[own, np.full(len(solid) - first, -1)]
        uv = np.concatenate([s[2] * (veg.Material.get(s[0]).scale) for s in world.surfaces])
        self.uv = np.concatenate([uv, np.zeros((len(solid) - first, 3, 2))])
        self.weight = np.concatenate([s[3] for s in world.surfaces])
        n = unit(np.cross(solid[:, 1] - solid[:, 0], solid[:, 2] - solid[:, 0]))
        # Terrain and plain faces of world.surfaces face outwards already.
        stone = np.array([bool(re.search(W["match"], l)) and not re.search(W["not"], l) for l in self.labels])
        self.wall = np.r_[stone[own], np.zeros(len(solid) - first, bool)] & (np.abs(n[:, 2]) < W["steep"])
        reach = veg.origins(world, cfg["reach"]["match"], cfg["reach"]["up"] / CM)

        rows = np.where(self.wall)[0]
        p, t, b = spread(solid[rows], 40 / CM)
        # Triangles share their edges: one sample in 20 cm is enough.
        _, one = np.unique(pack(np.floor(p / 8)), return_index=True)
        p, t = p[one], t[one]
        ok = veg.near(p, reach, cfg["reach"]["radius"] / CM) < cfg["reach"]["radius"] / CM
        self.p, self.t = p[ok], rows[t[ok]]
        clock("próbki murów")
        wanted = cells_of(self.p, Grid.CELL)
        move = np.stack(np.meshgrid(*[[-1, 0, 1]] * 3), -1).reshape(-1, 3)
        wanted = unpack(np.unique(pack((wanted[:, None] + move).reshape(-1, 3))))
        beside = np.unique(pack((cells_of(self.p, 24.)[:, None] + move).reshape(-1, 3)))
        self.grid = Grid(solid, wanted)
        self.normal = self.grid.normal
        clock("siatka promieni")
        codes = np.sort(pack(wanted))

        # Forbidden places: models, brush entities, other materials and the openings of the pictures.
        centre = np.floor(solid.mean(1) / Grid.CELL).astype(int)
        big = np.linalg.norm(solid - np.roll(solid, 1, 1), axis=2).max(1) > Grid.CELL
        close = big | np.isin(pack(centre), codes)
        other = ~self.wall & (np.abs(n[:, 2]) < .75)
        other[:first] &= np.array([bool(re.search(r"window|door|glass|gate|grill|illum|metal|vitr", l)) for l in self.labels])[own]
        keep = []
        rows = np.where(other & close)[0]
        for part in np.array_split(rows, len(rows) // 50000 + 1):
            q = spread(solid[part], VOX)[0]
            keep.append(cells_of(q[np.isin(pack(np.floor(q / 24.)), beside)], VOX))
        self.masks = {}
        clock("przeszkody")
        for i, (surface, l) in enumerate(zip(names, self.labels)):
            if stone[i] and surface not in self.masks:
                self.masks[surface] = openings(surface, known)
        clock("otwory w obrazach")
        masked = np.array([self.masks.get(s) is not None for s in names])
        rows = np.where(self.wall[:first] & masked[own] & close[:first])[0]
        for part in np.array_split(rows, max(1, len(rows) // 4000)):
            q, k, b = spread(solid[part], VOX)
            uv_ = (self.uv[part[k]] * b[..., None]).sum(1)
            bad = np.zeros(len(q), bool)
            who = own[part[k]]
            for i in np.unique(who):
                r = who == i
                bad[r] = in_mask(self.masks[names[i]], uv_[r])
            keep.append(cells_of(q[bad], VOX))
        v = unpack(np.unique(pack(np.concatenate(keep))))
        r = cfg["opening_margin"] / CM / VOX
        k = int(math.ceil(r)) + 1
        ball = np.stack(np.meshgrid(*[np.arange(-k, k + 1)] * 3), -1).reshape(-1, 3)
        ball = ball[np.linalg.norm(np.maximum(np.abs(ball) - .5, 0), axis=1) <= r]
        codes = np.unique(np.concatenate([pack(v + o) for o in ball])) if len(v) else np.zeros(0, np.int64)
        self.banned = codes
        self.names, self.masked = names, masked

        clock("zakazane miejsca")
        self.zones = []
        for z in cfg["keepout"]:
            self.zones.append((veg.origins(world, z["match"]), veg.brushes(world, z["match"]), z["radius"] / CM, z["up"] / CM))
        z = cfg["keepout_models"]
        spots = [o for m, o, _ in world._static() if re.search(z["match"], m.lower().rsplit("/", 1)[-1])]
        for e in world.entities:
            if e.get("origin") and re.search(z["match"], e.get("model", "").lower().replace("\\", "/").rsplit("/", 1)[-1]):
                spots.append([float(v) for v in e["origin"].split()[:3]])
        self.zones.append((np.array(spots, float).reshape(-1, 3), [], z["radius"] / CM, z["up"] / CM))

        cover = [solid] + [t for t, _ in world.cover]
        kind = np.concatenate([np.zeros(len(solid), int)] + [np.full(len(t), 1 if k == "sky" else 2) for t, k in world.cover])
        flat = set(map(tuple, np.unique(wanted[:, :2], axis=0).tolist()))
        self.above = veg.Up(np.concatenate(cover), kind, flat)
        clock("niebo")

    def forbidden(self, p):
        code = pack(np.floor(p / VOX))
        i = np.searchsorted(self.banned, code)
        bad = (i < len(self.banned)) & (self.banned[np.minimum(i, len(self.banned) - 1)] == code) if len(self.banned) else np.zeros(len(p), bool)
        return bad | self.zoned(p)

    def zoned(self, p):
        bad = np.zeros(len(p), bool)
        for points, boxes, radius, up in self.zones:
            for at in range(0, len(points), 256):
                o = points[at:at + 256, :3]
                bad |= ((np.linalg.norm(p[:, None, :2] - o[None, :, :2], axis=2) < radius) & (np.abs(p[:, None, 2] - o[None, :, 2]) < up)).any(1)
            for box in boxes:
                bad |= ((p > box[0] - radius) & (p < box[1] + radius)).all(1)
        return bad

    def sky(self, p, n):
        """Open sky before the wall: right there, or a little further, past the eaves."""
        ok = np.zeros(len(p), bool)
        for d in self.cfg["open_sky"]:
            ok |= self.above.hits(p + unit(n * [1, 1, 0]) * d / CM, .2)[1] == 1
        return ok

    def soil(self, tri, b):
        """Share of ground in which ivy takes root, and is it there at all."""
        out = np.zeros(len(tri))
        for i in np.unique(self.owner[tri]):
            if i < 0:
                continue
            r = self.owner[tri] == i
            m = veg.Material.get(self.names[i])
            a = np.clip((self.weight[tri[r]] * b[r]).sum(1), 0, 1)
            share = [1 - a, a] if len(m.layers) == 2 else [np.ones(r.sum())]
            out[r] = sum(s * (l["rule"]["name"] in self.cfg["soil"]) for s, l in zip(share, m.layers)) if m.grows else 0
        return out

    def roots(self, rand):
        n = self.normal[self.t]
        flat = unit(n * [1, 1, 0])
        start = self.p + flat * 8
        d, t, b = self.grid.cast(start, np.tile([0., 0, -1], (len(start), 1)), 40 / CM + 2)
        hit = (t >= 0) & (self.normal[t][:, 2] > .6)
        hit[hit] = self.soil(t[hit], b[hit]) >= self.cfg["soil_share"]
        p, n, d, flat = self.p[hit], n[hit], d[hit], flat[hit]
        p = p + [0, 0, 1] * np.maximum(4 - d, 0)[:, None]
        # Same height everywhere: 10 cm above the soil.
        p[:, 2] -= np.maximum(d[:] - 4, 0)
        d, t, _ = self.grid.cast(p + n * 10, -n, 16)
        ok = (t >= 0) & self.wall[t]
        p = p + n * 10 - n * np.where(ok, d, 0)[:, None]
        ok &= ~self.forbidden(p)
        # A kerb or a low plinth would only carry a garland.
        up = unit(np.array([0., 0, 1]) - n * n[:, [2]])
        for part in (.5, 1):
            d, t, _ = self.grid.cast(p + up * self.cfg["grow"]["wall"] / CM * part + n * 10, -n, 20)
            ok &= (t >= 0) & self.wall[t]
        self.found = dict(styk_z_gruntem=int(hit.sum()), wolne=int(ok.sum()))
        p, n = p[ok], n[ok]
        ok = self.sky(p + [0, 0, 30], n)
        p, n = p[ok], n[ok]
        self.found["pod_niebem"] = len(p)
        order = rand.permutation(len(p))
        lo, hi = self.cfg["spacing"]
        kept = np.zeros((0, 3)); gap = np.zeros(0); rows = []
        for i in order:
            g = rand.uniform(lo, hi) / CM
            if len(kept) and (np.linalg.norm(kept - p[i], axis=1) < g).any():
                continue
            kept = np.vstack([kept, p[i]]); gap = np.r_[gap, g]; rows.append(i)
        self.found["korzenie"] = len(rows)
        return p[rows], n[rows]

    def try_step(self, p, n, ang, step):
        up = unit(np.array([0., 0, 1]) - n * n[:, [2]])
        side = np.cross(up, n)
        way = up * np.cos(ang)[:, None] + side * np.sin(ang)[:, None]
        q = p + way * step
        d, t, _ = self.grid.cast(q + n * 10, -n, 20)
        m = self.normal[t]
        ok = (t >= 0) & self.wall[t] & ((m * n).sum(1) > .55)
        q = q + n * (10 - np.where(ok, d, 0))[:, None]
        ok &= ~self.forbidden(q)
        # Wall on every side and nothing in the way: a leaf never hangs over an edge.
        c = self.cfg["grow"]["clear"] / CM
        i = np.where(ok)[0]
        good = np.ones(len(i), bool)
        for off in (side[i] * c, -side[i] * c, way[i] * c, up[i] * c):
            at = q[i] + off
            d, t, _ = self.grid.cast(at + m[i] * 9, -m[i], 15)
            good &= (t >= 0) & self.wall[t] & ~self.forbidden(at)
            d, _, _ = self.grid.cast(q[i] + m[i] * 4, unit(off), c)
            good &= ~np.isfinite(d)
        ok[i] = good
        return ok, q, m

    def grow(self, rand):
        """Stem points of all plants: position, normal, parent, plant, age along the stem, stem length."""
        G = self.cfg["grow"]
        step = G["step"] / CM
        root, rn = self.roots(rand)
        clock("korzenie")
        P, N, parent, plant, age = [root], [rn], [np.full(len(root), -1)], [np.arange(len(root))], [np.zeros(len(root))]
        total = len(root)
        cap = rand.uniform(0, 1, len(root)) ** 1.3 * (G["height"][1] - G["height"][0]) + G["height"][0]
        who = np.repeat(np.arange(len(root)), rand.integers(G["stems"][0], G["stems"][1] + 1, len(root)))
        lean = np.radians(rand.uniform(*G["spread"], len(who))) * np.where(np.arange(len(who)) % 2, 1, -1)
        T = dict(p=root[who], n=rn[who], ang=lean.copy(), want=lean, left=rand.uniform(*G["length"], len(who)) / CM * (.45 + .55 * cap[who] / G["height"][1]),
                 at=who.copy(), plant=who, age=np.zeros(len(who)), top=cap[who] * rand.uniform(.45, 1, len(who)), forced=np.zeros(len(who)))
        for _ in range(int(G["length"][1] / G["step"]) + 40):
            m = len(T["p"])
            if not m:
                break
            T["ang"] = T["ang"] + rand.normal(0, .24, m) + .16 * (T["want"] - T["ang"])
            ok, q, n = np.zeros(m, bool), T["p"].copy(), T["n"].copy()
            turn = np.where(rand.random(m) < .5, 1, -1)
            for bend in (0, .7, -.7, 1.4, -1.4):
                i = np.where(~ok)[0]
                if not len(i):
                    break
                a = np.clip(T["ang"][i] + bend * turn[i], -1.9, 1.9)
                good, q_, n_ = self.try_step(T["p"][i], T["n"][i], a, step)
                good &= (q_[:, 2] - root[T["plant"][i], 2]) * CM > 6
                j = i[good]
                T["forced"][j] += bend != 0
                ok[j], q[j], n[j], T["ang"][j] = True, q_[good], n_[good], a[good]
            T["left"] = T["left"] - step
            ok &= T["left"] > 0
            # No stem runs on along an edge or a ceiling as if drawn with a ruler: it ends there.
            T["forced"] = np.maximum(T["forced"] - .12, 0)
            ok &= (T["forced"] < 3.5) & ((q[:, 2] - root[T["plant"], 2]) * CM < T["top"])
            i = np.where(ok)[0]
            P.append(q[i]); N.append(n[i]); parent.append(T["at"][i]); plant.append(T["plant"][i]); age.append(T["age"][i] + step)
            T = {k: v[i] for k, v in T.items()}
            T["p"], T["n"], T["at"], T["age"] = q[i], n[i], total + np.arange(len(i)), T["age"] + step
            total += len(i)
            new = np.where((rand.random(len(i)) < G["branch"]) & (T["left"] > 25))[0]
            if len(new):
                extra = {k: v[new].copy() for k, v in T.items()}
                extra["ang"] = extra["ang"] + np.where(rand.random(len(new)) < .5, 1, -1) * rand.uniform(.6, 1.2, len(new))
                extra["want"] = np.clip(extra["ang"], -1.5, 1.5)
                extra["forced"] = extra["forced"] * 0
                extra["left"] = extra["left"] * rand.uniform(.25, .7, len(new))
                T = {k: np.concatenate([T[k], extra[k]]) for k in T}
        P, N, parent, plant, age = (np.concatenate(v) for v in (P, N, parent, plant, age))
        clock("pędy")
        # No sky, no stem; what grew on from there goes too. Parents always come first.
        ok = self.sky(P, N)
        # Wider than high, or it reads as a ladder: what stands above is cut.
        flat = np.linalg.norm(P[:, :2] - root[plant, :2], axis=1) * np.where(((P - root[plant]) * np.cross(rn[plant], [0., 0, 1])).sum(1) < 0, -1, 1)
        left, right = np.zeros(len(root)), np.zeros(len(root))
        np.minimum.at(left, plant, flat); np.maximum.at(right, plant, flat)
        ok &= (P[:, 2] - root[plant, 2]) * CM < np.maximum(G["low"], G["slender"] * (right - left)[plant] * CM)
        for i in range(len(P)):
            if parent[i] >= 0 and not ok[parent[i]]:
                ok[i] = False
        new = np.cumsum(ok) - 1
        parent = np.where(parent >= 0, new[parent], -1)
        return P[ok], N[ok], parent[ok], plant[ok], age[ok]


def leaves(site, S, rand, base):
    """Leaves along the stems: dict of arrays."""
    L = site.cfg["leaf"]
    P, N, parent, plant, _ = S
    far = np.zeros(len(P))                      # way left to the tip of the stem
    for i in range(len(P) - 1, -1, -1):
        if parent[i] >= 0:
            far[parent[i]] = max(far[parent[i]], far[i] + 1)
    # Uneven: thick patches, bare pieces of stem, hardly anything at the tips and the old foot.
    patch = veg.smooth(P[:, 0] + P[:, 2] * .7, P[:, 1] - P[:, 2] * .9, 24, 17)
    high = (P[:, 2] - base[plant, 2]) * CM
    dense = L["per_step"] * np.clip((patch - .22) * 2.1, .06, 1.35) * np.clip((far + 2) / 9, .3, 1) * np.clip(.45 + high / 60, 0, 1)
    k = np.repeat(np.arange(len(P)), rand.poisson(dense))
    m = len(k)
    n = N[k]
    up = unit(np.array([0., 0, 1]) - n * n[:, [2]])
    side = np.cross(up, n)
    off = np.clip(rand.normal(0, L["wide"], (m, 2)), -13, 13) / CM
    g = rand.random(m)
    out = (L["out"][0] + (L["out"][1] - L["out"][0]) * g ** 1.25 * (.45 + .55 * np.clip(dense[k] / L["per_step"], 0, 1))) / CM
    foot = P[k] + side * off[:, [0]] + up * off[:, [1]] + n * out[:, None]
    size = rand.uniform(0, 1, m) ** 1.2 * (L["size"][1] - L["size"][0]) + L["size"][0]
    size *= np.clip((far[k] + 4) / 9, .6, 1) / CM
    face = unit(n + side * rand.normal(0, L["tilt"], (m, 1)) + up * (rand.normal(0, L["tilt"] * .7, (m, 1)) + .3))
    axis = -up + side * rand.normal(0, .75, (m, 1)) + n * rand.uniform(0, .5, (m, 1))
    axis = unit(axis - face * (axis * face).sum(1)[:, None])
    shade = np.clip((out * CM - L["out"][0]) / (L["out"][1] - L["out"][0]) * 1.5, 0, 1)
    F = dict(foot=foot, n=n, face=face, axis=axis, size=size, shade=shade, cell=rand.integers(0, LEAVES, m), k=k, g=rand.random((m, 4)))
    mid = foot + axis * size[:, None] * .5
    good = ~site.forbidden(mid - n * out[:, None])
    # Stems that wander about one place must not make a cushion: a few leaves in 10 cm.
    code = pack(np.floor(mid / 4))
    order = np.lexsort((F["g"][:, 3], code))
    start = np.r_[True, np.diff(code[order]) != 0]
    rank = np.zeros(m, int)
    rank[order] = np.arange(m) - np.maximum.accumulate(np.where(start, np.arange(m), 0))
    good &= rank < L["crowd"]
    return {a: v[good] for a, v in F.items()}


def corners(F):
    wide = np.cross(F["axis"], F["face"]) * F["size"][:, None] * .5
    tip = F["axis"] * F["size"][:, None]
    return np.stack([F["foot"] - wide, F["foot"] + wide, F["foot"] + tip - wide, F["foot"] + tip + wide, F["foot"] + tip * .5], 1)


def crossings(site, F):
    """Leaves with a corner over a window, a door, a model or past the wall. Casts its own
    rays and reads the pictures without the margin, so it does not repeat the rule above."""
    q = corners(F)
    bad = np.zeros(len(q), bool)
    for c in range(5):
        p = q[:, c]
        d, t, b = site.grid.cast(p + F["n"] * 1.5, -F["n"], 14)
        bad |= t < 0
        i = np.where(t >= 0)[0]
        o = site.owner[t[i]]
        bad[i[o < 0]] = True
        i, o = i[o >= 0], o[o >= 0]
        uv = (site.uv[t[i]] * b[i][..., None]).sum(1)
        for s in np.unique(o):
            r = o == s
            l = site.labels[s]
            if re.search(r"window|door|glass|gate|grill|illum", l) and site.masks.get(site.names[s]) is None:
                bad[i[r]] = True
            elif site.masks.get(site.names[s]) is not None:
                bad[i[r]] |= in_mask(site.masks[site.names[s]], uv[r])
    return bad


# ---- meshes --------------------------------------------------------------

def rect(cell):
    r, c = np.divmod(cell, CELLS)
    e = 2 / 256
    return (c + e) / CELLS, (r + e) / CELLS, (c + 1 - e) / CELLS, (r + 1 - e) / CELLS


def leaf_mesh(F, tint, fold, level):
    """Level 0: folded along the midrib, 4 triangles. Level 1: half the leaves, larger, 2."""
    if level:
        keep = F["g"][:, 3] < .55
        F = {k: v[keep] for k, v in F.items()}
        tint = tint[keep]
    size = F["size"][:, None] * (1.38 if level else 1)
    u0, v0, u1, v1 = rect(F["cell"])
    wide = np.cross(F["axis"], F["face"]) * size * .5
    tip = F["axis"] * size
    drop = F["face"] * size * fold * .5
    m = len(size)
    if level:
        p = np.stack([F["foot"] - wide, F["foot"] + wide, F["foot"] + tip - wide, F["foot"] + tip + wide], 1)
        uv = np.stack([np.stack([u0, v1], -1), np.stack([u1, v1], -1), np.stack([u0, v0], -1), np.stack([u1, v0], -1)], 1)
        nn = np.repeat(F["face"][:, None], 4, 1)
        f = np.array([[0, 1, 3], [0, 3, 2]])
    else:
        um = (u0 + u1) / 2
        p = np.stack([F["foot"] - wide - drop, F["foot"], F["foot"] + wide - drop,
                      F["foot"] + tip - wide - drop * 1.6, F["foot"] + tip - drop * .8, F["foot"] + tip + wide - drop * 1.6], 1)
        uv = np.stack([np.stack([u, v], -1) for v in (v1, v0) for u in (u0, um, u1)], 1)
        a = unit(np.cross(F["axis"], F["face"]))
        nn = np.stack([unit(F["face"] - a * fold), F["face"], unit(F["face"] + a * fold)] * 2, 1)
        f = np.array([[0, 1, 4], [0, 4, 3], [1, 2, 5], [1, 5, 4]])
    v = p.shape[1]
    # Lit mostly as the wall behind it, or single leaves flash.
    nn = unit(nn * .65 + F["n"][:, None] * .35)
    shade = np.repeat(F["shade"][:, None], v, 1)
    return (p.reshape(-1, 3), nn.reshape(-1, 3), uv.reshape(-1, 2), np.column_stack([shade.ravel(), np.repeat(F["g"][:, 2], v)]),
            np.repeat(tint, v, 0), (f[None] + (np.arange(m) * v)[:, None, None]).reshape(-1, 3))


def stem_mesh(S, rows, tint, width, level):
    """A low ridge along each piece of stem: two faces up close, one further off."""
    P, N, parent, _, _ = S
    rows = rows[parent[rows] >= 0]
    a, b = parent[rows], rows
    if not len(rows):
        return None
    lift = .8 / CM
    w = width[:, None] / CM / 2
    flow = np.zeros_like(P); flow[b] = unit(P[b] - P[a])
    first = np.where(parent[a] >= 0, 1, 0)[:, None]
    wa = unit(flow[a] * first + flow[b])
    sa, sb = np.cross(wa, N[a]), np.cross(flow[b], N[b])
    pa, pb = P[a] + N[a] * lift * .3, P[b] + N[b] * lift * .3
    ridge = .9
    if level:
        p = np.stack([pa - sa * w[a], pa + sa * w[a], pb - sb * w[b], pb + sb * w[b]], 1)
        nn = np.stack([N[a], N[a], N[b], N[b]], 1); us = (0, 1, 0, 1); vs = (0, 0, 1, 1)
        f = np.array([[0, 1, 3], [0, 3, 2]])
    else:
        p = np.stack([pa - sa * w[a], pa + N[a] * w[a] * ridge, pa + sa * w[a], pb - sb * w[b], pb + N[b] * w[b] * ridge, pb + sb * w[b]], 1)
        nn = np.stack([unit(N[a] - sa), N[a], unit(N[a] + sa), unit(N[b] - sb), N[b], unit(N[b] + sb)], 1)
        us, vs = (0, .5, 1, 0, .5, 1), (0, 0, 0, 1, 1, 1)
        f = np.array([[0, 1, 4], [0, 4, 3], [1, 2, 5], [1, 5, 4]])
    u0, v0, u1, v1 = (float(x) for x in rect(np.array(CELLS * CELLS - 1)))
    uv = np.column_stack([u0 + (u1 - u0) * np.array(us), v0 + (v1 - v0) * np.array(vs)])
    m, v = len(rows), p.shape[1]
    return (p.reshape(-1, 3), nn.reshape(-1, 3), np.tile(uv, (m, 1)), np.tile([.55, .5], (m * v, 1)), np.repeat(tint, v, 0),
            (f[None] + (np.arange(m) * v)[:, None, None]).reshape(-1, 3))


def write(path, parts, name):
    """Map units -> glTF, as gl() of Tools/mesh.py. UV1: shade, chance. UV2, UV3: tint r g, b."""
    at, cols, faces = 0, [], []
    for part in parts:
        if part is None:
            continue
        cols.append(part[:5]); faces.append(part[5] + at); at += len(part[0])
    p, n, uv, h, c = (np.concatenate(v) for v in zip(*cols))
    f = np.concatenate(faces)
    turn = lambda v: v[:, [0, 2, 1]] * [1, 1, -1]
    # Every face looks the way its normals do.
    w = np.cross(p[f[:, 1]] - p[f[:, 0]], p[f[:, 2]] - p[f[:, 0]])
    flip = (w * n[f].sum(1)).sum(1) < 0
    f[flip] = f[flip][:, ::-1]
    pos = (turn(p - ORIGIN) * .0254).astype("<f4")
    data = [pos, turn(n).astype("<f4"), uv.astype("<f4"), h.astype("<f4"), c[:, :2].astype("<f4"), np.column_stack([c[:, 2], h[:, 1]]).astype("<f4"), f.astype("<u4")]
    views, at = [], 0
    for b in data:
        views.append(dict(buffer=0, byteOffset=at, byteLength=b.nbytes)); at += b.nbytes
    acc = [dict(bufferView=i, componentType=5126, count=len(p), type=t) for i, t in enumerate(("VEC3", "VEC3", "VEC2", "VEC2", "VEC2", "VEC2"))]
    acc[0].update(min=pos.min(0).tolist(), max=pos.max(0).tolist())
    acc.append(dict(bufferView=6, componentType=5125, count=int(f.size), type="SCALAR"))
    keys = dict(POSITION=0, NORMAL=1, TEXCOORD_0=2, TEXCOORD_1=3, TEXCOORD_2=4, TEXCOORD_3=5)
    j = dict(asset=dict(version="2.0"), scene=0, scenes=[dict(nodes=[0])], nodes=[dict(mesh=0, name=name)],
             meshes=[dict(name=name, primitives=[dict(attributes=keys, indices=6)])], buffers=[dict(byteLength=at)], bufferViews=views, accessors=acc)
    text = json.dumps(j).encode(); text += b" " * (-len(text) % 4)
    path.write_bytes(struct.pack("<4sIIII", b"glTF", 2, 28 + len(text) + at, len(text), 0x4E4F534A) + text + struct.pack("<II", at, 0x004E4942) + b"".join(d.tobytes() for d in data))
    return len(f)


def sector_of(p):
    return np.floor(p / 1300).astype(int)


def run(name):
    t0 = time.time()
    cfg = veg.merge(CONFIG, CONFIG["maps"].get(name.upper(), {}))
    tag = tag_of(name.upper())
    out = ROOT / "Private" / f"{tag}Ivy"
    out.mkdir(parents=True, exist_ok=True)
    for old in [*out.glob("*.glb"), out / "ready"]:
        old.unlink(missing_ok=True)
    report = dict(map=name.upper(), sectors=[])
    notes = ROOT / "Private" / f"{tag}Veg/report.json"
    ground = json.loads(notes.read_text()) if notes.is_file() else {}
    why = "wyłączona w ivy.json" if cfg.get("off") else "podziemie" if cfg.get("underground", ground.get("underground", False)) else ""
    meta = dict(map=name.upper(), sectors=[], why=why)
    if not why:
        rand = np.random.default_rng(zlib.crc32(name.encode()))
        site = Site(name, cfg)
        S = site.grow(rand)
        P, N, parent, plant, age = S
        report["roots"] = site.found
        if len(P):
            first = np.zeros((plant.max() + 1, 3)); first[plant[::-1]] = P[::-1]
            F = leaves(site, S, rand, first)
            # Colour of the wall at every root.
            count = np.bincount(plant, minlength=len(first))
            hue = np.ones((len(first), 3)) * .1
            at = np.unique(plant, return_index=True)[1]
            _, t, _ = site.grid.cast(P[at] + N[at] * 10, -N[at], 20)
            for a, k in zip(at, t):
                if k >= 0 and site.owner[k] >= 0 and veg.Material.get(site.names[site.owner[k]]).layers:
                    hue[plant[a]] = veg.Material.get(site.names[site.owner[k]]).layers[0]["mean"]
            C = cfg["colour"]
            lum = hue @ [.2126, .7152, .0722]
            level = np.clip(lum * C["light"], *C["range"])
            olive = np.array(C["olive"]) / (np.array(C["olive"]) @ [.2126, .7152, .0722])
            vine = olive * (1 - C["wall"]) + hue / lum[:, None] * C["wall"]
            vine = vine * level[:, None] * (1 + C["vary"] * (2 * rand.random((len(first), 1)) - 1))
            pl = plant[F["k"]]
            tint = vine[pl] * (1 + C["vary"] * 1.5 * (2 * F["g"][:, [0]] - 1))
            tint *= 1 + np.array([.16, 0, -.12]) * (2 * F["g"][:, [1]] - 1)
            tint[F["g"][:, 2] < cfg["leaf"]["turned"]] *= C["turned"]
            bark = np.array(C["stem"]) * level[:, None] * .75
            before = crossings(site, F)
            report["crossings_dropped"] = int(before.sum())
            F = {k: v[~before] for k, v in F.items()}; tint = tint[~before]; pl = pl[~before]
            after = int(crossings(site, F).sum())
            report["crossings"] = after
            deep = np.zeros(len(P))
            for i in range(len(P) - 1, -1, -1):
                if parent[i] >= 0:
                    deep[parent[i]] = max(deep[parent[i]], deep[i] + 1)
            w0, w1 = cfg["stem"]["width"]
            width = w0 + (w1 - w0) * np.clip(deep / 45, 0, 1)
            # Cover of a sector: shadow of the leaves on the wall over all outer wall there.
            area = np.linalg.norm(np.cross(site.grid.e1, site.grid.e2), axis=1) / 2 * CM * CM / 1e4
            used = np.unique(site.t)
            walls = collections.Counter()
            for s, a in zip(map(tuple, sector_of(site.grid.tri[used].mean(1)).tolist()), area[used]):
                walls[s] += a
            home = sector_of(first)
            leaf_area = .55 * (F["size"] * CM / 100) ** 2
            for s in np.unique(home[np.unique(plant)], axis=0):
                mine = np.where((home == s).all(1) & (count > 0))[0]
                wall_m2 = max(walls.get(tuple(s.tolist()), 0), 1.)
                per = np.array([leaf_area[pl == i].sum() for i in mine])
                while len(mine) and per.sum() > cfg["cover"] * wall_m2:
                    mine, per = mine[:-1], per[:-1]
                # A stump with a few leaves is no plant.
                good = np.array([(pl == i).sum() >= 40 for i in mine], bool)
                mine, per = mine[good], per[good]
                if not len(mine):
                    continue
                label = "%s_Ivy%03d" % (tag, len(meta["sectors"]))
                q = np.isin(pl, mine); rows = np.where(np.isin(plant, mine))[0]
                G = {k: v[q] for k, v in F.items()}
                tris = []
                for lod in (0, 1):
                    seg = rows[parent[rows] >= 0]
                    tris.append(write(out / f"{label}_L{lod}.glb", [leaf_mesh(G, tint[q], cfg["leaf"]["fold"], lod), stem_mesh(S, rows, bark[plant[seg]], width, lod)], label))
                meta["sectors"].append(dict(name=label, area=round(float(per.sum()), 2)))
                report["sectors"].append(dict(name=label, plants=len(mine), leaves=int(q.sum()), wall_m2=round(wall_m2), cover=round(per.sum() / wall_m2, 4), tris=tris,
                                              at=[[round(float(v), 1) for v in first[i]] + [round(float(v), 2) for v in N[at[np.searchsorted(plant[at], i)]][:2]] + [round(float((P[plant == i, 2].max() - first[i, 2]) * CM)), int((pl == i).sum())] for i in mine]))
    report["seconds"] = round(time.time() - t0, 1)
    report["why"] = why
    (out / "report.json").write_text(json.dumps(report, indent=1, ensure_ascii=False) + "\n")
    (out / "meta.json").write_text(json.dumps(meta, indent=1, ensure_ascii=False) + "\n")
    r = report["sectors"]
    print(f"{name.upper()} sektory={len(r)} rośliny={sum(s['plants'] for s in r)} liście={sum(s['leaves'] for s in r)} tris={sum(s['tris'][0] for s in r)}/{sum(s['tris'][1] for s in r)}"
          f" pokrycie_max={max([s['cover'] for s in r], default=0):.3f} przecięcia={report.get('crossings', 0)} (odrzucone {report.get('crossings_dropped', 0)}) {report.get('roots', '')} {why} {report['seconds']} s", flush=True)
    if report.get("crossings"):
        raise SystemExit("odbiór: liście na otworach")
    (out / "ready").write_text("ready\n")


if __name__ == "__main__":
    todo = [m.lower() for m in (MAPS if sys.argv[1:] == ["all"] else sys.argv[1:])]
    failed = []
    for m in todo:
        try:
            run(m)
        except SystemExit as e:
            failed.append(f"{m}: {e}")
    if failed:
        raise SystemExit("\n".join(failed))
