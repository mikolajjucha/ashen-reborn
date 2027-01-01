"""Relief of character skin: height, denser displaced geometry, 2x maps.

Used by rig_look.py (chapter rigs). Height comes from the original normal map
(integrated) and from the paint; it moves the vertices, steepens the normal,
darkens the hollows and splits the skin into wet flesh, dry skin and bone.
Everything is in texels and centimetres of the model itself, so a 6 m cyclops
and a villager go the same way. Needs torch and spandrel (work/r1env).
"""
from pathlib import Path
import os
import numpy as np
import torch
import torch.nn.functional as F
from PIL import Image, ImageDraw

MODEL = Path(os.environ.get("RB_SR_MODELS", "/nonexistent")) / "RealESRGAN_x2plus.pth"
LUM = (.299, .587, .114)
# gain: slope of the original normal; paint: relief read from the colour;
# lift: displacement against the true height; limit: cm per metre of height;
# pore: strength of the tiled detail; tile: its size in cm per metre of height;
# wet: red parts are bare flesh (0: cloth, hair and leather); steel: grey parts are metal.
KINDS = {
    "flesh": dict(gain=1.55, paint=1.5, lift=1.35, limit=1.05, cavity=.62, pore=.55, tile=7., wet=1.),
    "people": dict(gain=1.3, paint=.9, lift=1., limit=.45, cavity=.4, pore=.12, tile=7., wet=0.),
    "armour": dict(gain=1.3, paint=.9, lift=1., limit=.45, cavity=.5, pore=.12, tile=7., wet=0., steel=.75),
}


def blur(x, sigma):
    """Gaussian over the two last axes, tiled."""
    fy = torch.fft.fftfreq(x.shape[-2], device=x.device)[:, None]
    fx = torch.fft.rfftfreq(x.shape[-1], device=x.device)[None]
    return torch.fft.irfft2(torch.fft.rfft2(x) * torch.exp(-2 * (np.pi * sigma) ** 2 * (fx * fx + fy * fy)), s=x.shape[-2:])


def grad(h):
    return (torch.roll(h, -1, -1) - torch.roll(h, 1, -1)) / 2, (torch.roll(h, -1, -2) - torch.roll(h, 1, -2)) / 2


def ramp(x, a, b):
    t = ((x - a) / (b - a)).clamp(0, 1)
    return t * t * (3 - 2 * t)


def islands(rig, name, wide, high, dev):
    """Texels used by the triangles of one material, without their rim."""
    size = np.array([wide, high])
    im = Image.new("L", (wide, high))
    draw = ImageDraw.Draw(im)
    uv = rig["verts"][:, 6:8].astype(float)
    for mat, first, count in rig["sections"]:
        if mat != name:
            continue
        for tri in rig["indices"][first:first + count].reshape(-1, 3):
            t = uv[tri]
            t = (t - np.floor(t.mean(0))) * size
            for dx in (-wide, 0, wide):
                for dy in (-high, 0, high):
                    q = t + (dx, dy)
                    if (q.max(0) > 0).all() and (q.min(0) < size).all():
                        draw.polygon([tuple(x) for x in q], fill=1)
    return torch.from_numpy(np.asarray(im, np.float32).copy()).to(dev)


def fill(x, mask, rim):
    """Replace the dashed rim of the islands and the unused texels by their inside."""
    inside = -F.max_pool2d(-mask[None, None], 2 * rim + 1, 1, rim)[0, 0]
    out, have = x * inside, inside.clone()
    for sigma in (1.5, 4, 12, 40, 160):
        w = blur(inside, sigma).clamp_min(0)
        near = (1 - have) * (w > 2e-3)
        out = out + near * blur(x * inside, sigma) / w.clamp_min(2e-3)
        have = have + near
    return out + (1 - have) * (x * inside).sum((-2, -1), keepdim=True) / inside.sum().clamp_min(1), inside


def integrate(p, q):
    wy = 2 * np.pi * torch.fft.fftfreq(p.shape[0], device=p.device)[:, None]
    wx = 2 * np.pi * torch.fft.fftfreq(p.shape[1], device=p.device)[None]
    d = wx * wx + wy * wy
    d[0, 0] = 1
    z = (-1j * wx * torch.fft.fft2(p) - 1j * wy * torch.fft.fft2(q)) / d
    z[0, 0] = 0
    return torch.fft.ifft2(z).real


def double(rgb, keep):
    """2x of a 3xHxW picture by the local Real-ESRGAN, bicubic without it.

    The network's picture is kept in a file, so later runs need no GPU."""
    size = (rgb.shape[1] * 2, rgb.shape[2] * 2)
    plain = F.interpolate(rgb[None], size=size, mode="bicubic", align_corners=False)[0].clamp(0, 1)
    if keep.is_file():
        return torch.from_numpy(np.array(Image.open(keep), np.float32) / 255).permute(2, 0, 1).to(rgb.device)
    if not MODEL.is_file() or not torch.cuda.is_available():
        print("rig_relief: no Real-ESRGAN, bicubic")
        return plain
    from spandrel import ModelLoader
    net = ModelLoader().load_from_state_dict(torch.load(MODEL, map_location="cpu", weights_only=True)).model.eval().cuda()
    halo, tile = 24, 256
    src = F.pad(rgb[None].cuda(), (halo,) * 4, mode="circular")
    out = torch.empty((3, *size))
    with torch.inference_mode():
        for y in range(0, rgb.shape[1], tile):
            for x in range(0, rgb.shape[2], tile):
                part = net(src[:, :, y:y + tile + 2 * halo, x:x + tile + 2 * halo])[0, :, 2 * halo:-2 * halo, 2 * halo:-2 * halo]
                out[:, 2 * y:2 * y + part.shape[1], 2 * x:2 * x + part.shape[2]] = part.cpu()
    out = out.to(rgb.device).clamp(0, 1)
    # Only what the original could not show is new.
    out = (out + blur(plain - out, 3.)).clamp(0, 1)
    Image.fromarray(np.uint8(out.permute(1, 2, 0).cpu().numpy() * 255 + .5)).save(keep)
    return out


def fibres(lum, seed):
    """Zero-mean strands along the strokes of the paint, unit deviation; and how stroked it is."""
    gx, gy = grad(blur(lum, 1.6))
    xx, yy, xy = blur(gx * gx, 9), blur(gy * gy, 9), blur(gx * gy, 9)
    theta = .5 * torch.atan2(2 * xy, xx - yy) + np.pi / 2
    along = (torch.sqrt((xx - yy) ** 2 + 4 * xy * xy) / (xx + yy + 1e-7)).clamp(0, 1)
    gen = torch.Generator().manual_seed(seed)
    noise = blur(torch.randn(lum.shape, generator=gen).to(lum.device), .8)
    h, w = lum.shape
    py, px = torch.meshgrid(torch.arange(h, device=lum.device), torch.arange(w, device=lum.device), indexing="ij")
    out = torch.zeros_like(lum)
    for k in range(-12, 13):
        x = ((px + torch.cos(theta) * k * 1.5).round().long()) % w
        y = ((py + torch.sin(theta) * k * 1.5).round().long()) % h
        out += noise[y, x]
    return out / out.std(), along


def maps(rig, name, rgb, normal, gloss, kind, keep):
    """rgb HxWx3, normal HxWx3 in 0..1, gloss HxW -> dict of arrays at 2x and the height in texels at 1x."""
    o = KINDS[kind]
    dev = "cuda" if torch.cuda.is_available() else "cpu"
    t = lambda a: torch.from_numpy(np.array(a, np.float32)).to(dev)
    high, wide = rgb.shape[:2]
    size = np.sqrt(high * wide)
    used = islands(rig, name, wide, high, dev)
    rim = max(2, int(size // 700))
    rgb, _ = fill(t(rgb).permute(2, 0, 1), used, rim)
    gloss, _ = fill(t(gloss), used, rim)
    n = t(normal).permute(2, 0, 1) * 2 - 1
    slope, inside = fill(-n[:2] / n[2].clamp_min(.25), used, rim)
    lum = (rgb * t(LUM)[:, None, None]).sum(0)
    # Height: broad forms from the normal map, middle ones also from the paint.
    flat = lambda h, s: h - blur(h * used, s) / blur(used, s).clamp_min(.02)
    true = flat(integrate(slope[0] * used, slope[1] * used), size / 40)
    tone = lum / (blur(lum * used, size / 50) / blur(used, size / 50).clamp_min(.02)).clamp_min(.04)
    painted = (blur(tone, 1.2) - blur(tone, size / 110)).clamp(-.7, .7)
    height = (o["gain"] * true + o["paint"] * blur(painted, 1.) * size / 1024) * used

    big = lambda h: F.interpolate(h[None, None], scale_factor=2, mode="bicubic", align_corners=False)[0, 0]
    colour = double(rgb, keep)
    lum2 = (colour * t(LUM)[:, None, None]).sum(0)
    red = blur(colour[0] - .5 * (colour[1] + colour[2]), 2.5)
    level = blur(lum2, 2.5)
    wet = ramp(red / level.clamp_min(.05), .26, .62) * ramp(level, .03, .09) * o["wet"]
    bone = ramp(level, .36, .58) * (1 - ramp(red / level.clamp_min(.05), .30, .55))
    dry = (1 - wet) * (1 - .6 * bone)
    strand, along = fibres(lum2, 7)
    strand = strand * along
    hollow = sum(k * ((blur(height, s) - height) / (.12 * s + .5)).clamp(-1, 1.6)
                 for s, k in ((2.5, .25), (7., .4), (20., .35))) * used
    deep = big(hollow).clamp(0, 1.2)
    top = big(hollow).clamp(-1, 0).abs()
    fine = blur(lum2, .7) - blur(lum2, 5)
    micro = fine * 4. + .17 * strand * (.35 + .9 * wet)
    gx, gy = grad(micro)
    s2 = torch.stack([big(slope[0]), big(slope[1])]) * o["gain"]
    px, py = grad(big(painted) * o["paint"] * size / 1024 * 2)
    s2 = s2 + torch.stack([px + gx, py + gy])
    steep = torch.linalg.norm(s2, dim=0)
    s2 = s2 * (1.9 * torch.tanh(steep / 1.9) / steep.clamp_min(1e-5))     # no cliffs, no clipping
    nz = torch.ones_like(steep) / torch.sqrt(1 + steep.clamp(max=1.9) ** 2)
    out_n = F.normalize(torch.stack([-s2[0] * nz, -s2[1] * nz, nz]), dim=0) * .5 + .5
    shade = 1 - o["cavity"] * deep.clamp(0, 1)
    tone2 = (1 + .05 * strand * (.4 + wet)) * (1 + .16 * top * (.4 + bone))
    sharp = colour + .4 * (colour - blur(colour, 1.6))
    out_d = (sharp * (.35 + .65 * shade) * tone2).clamp(0, 1)
    # The mean stays that of the original.
    keep = (lum2 * big(used)).sum() / ((out_d * t(LUM)[:, None, None]).sum(0) * big(used)).sum()
    out_d = (out_d * keep).clamp(0, 1)
    shine = big(gloss)
    rough = .84 * dry + .31 * wet + .52 * bone * (1 - wet)
    rough = rough / (dry + wet + bone * (1 - wet)).clamp_min(.2) - .16 * (shine - blur(shine, 24)) + .1 * deep - .05 * strand * wet
    # Grey plates and rings against brown leather and skin.
    steel = o.get("steel", 0.) * (1 - ramp(red / level.clamp_min(.05), .16, .42)) * ramp(level, .05, .16)
    out_d = (out_d * (1 + .5 * steel)).clamp(0, 1)
    rough = rough * (1 - steel) + steel * (.44 - .18 * shine + .25 * deep)
    mask = torch.stack([shade.clamp(0, 1), rough.clamp(.2, .95), (dry + .6 * wet + .4 * bone).clamp(0, 1)]
                       + ([1 - steel] if o.get("steel") else []))      # no alpha: no metal
    img = lambda x: np.uint8((x.clamp(0, 1) * 255 + .5).cpu().numpy())
    return dict(D=img(out_d.permute(1, 2, 0)), N=img(out_n.permute(1, 2, 0)),
                M=img(F.avg_pool2d(mask[None], 2)[0].permute(1, 2, 0)),
                H=height.cpu().numpy(), wet=img(wet), bone=img(bone))


def detail(path, edge=1024, seed=5):
    """Tiled pores, creases and scabs: RG slope, B tone."""
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[:edge, :edge].astype(np.float32)

    def cells(n, sy=1.):
        """Distances to the two nearest points of a jittered n x n grid, in cells."""
        pt = rng.random((n, n, 2)).astype(np.float32)
        gx, gy = xx * n / edge, yy * n / edge
        ix, iy = gx.astype(int), gy.astype(int)
        a = np.full((edge, edge), 9., np.float32)
        b = a.copy()
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                q = pt[(iy + dy) % n, (ix + dx) % n]
                d = np.hypot(ix + dx + q[..., 0] - gx, (iy + dy + q[..., 1] - gy) * sy)
                b = np.where(d < a, a, np.minimum(b, d))
                a = np.minimum(a, d)
        return a, b

    h = np.zeros((edge, edge), np.float32)
    for n, k in ((14, 1.), (34, .75), (80, .4)):     # creases between plates of skin
        a, b = cells(n)
        h += k * (np.clip((b - a) * 3.2, 0, 1) ** .6 - .7)
    a, _ = cells(58)
    h -= .9 * np.exp(-(a / .17) ** 2)                 # pores
    a, _ = cells(9)
    scab = np.clip(1 - a / .30, 0, 1) ** .5
    grit = torch.from_numpy(rng.standard_normal((edge, edge)).astype(np.float32))
    h += scab * (.8 + .5 * blur(grit, 3.).numpy() * 10)
    h += .25 * blur(grit, 1.3).numpy() * 4
    h = blur(torch.from_numpy(h), .8).numpy()
    h = (h - h.mean()) / h.std()
    gx, gy = grad(torch.from_numpy(h))
    k = .55
    out = np.dstack([np.clip(.5 - k * gx.numpy(), 0, 1), np.clip(.5 - k * gy.numpy(), 0, 1), np.clip(.5 + .16 * h, 0, 1)])
    Image.fromarray(np.uint8(out * 255 + .5)).save(path)


def sample(image, uv):
    h, w = image.shape
    x, y = uv[:, 0] * w - .5, uv[:, 1] * h - .5
    ix, iy = np.floor(x).astype(int), np.floor(y).astype(int)
    fx, fy = x - ix, y - iy
    g = lambda a, b: image[(iy + b) % h, (ix + a) % w]
    return (g(0, 0) * (1 - fx) + g(1, 0) * fx) * (1 - fy) + (g(0, 1) * (1 - fx) + g(1, 1) * fx) * fy


def weld(p):
    """One number for all copies of a vertex: two shifted grids of .01 inch, joined."""
    grids = [np.unique(np.floor(p * 100 + k).astype(int), axis=0, return_inverse=True)[1].ravel() for k in (.25, .75)]
    label = np.arange(len(p))
    while True:
        new = label
        for g in grids:
            low = np.full(g.max() + 1, len(p))
            np.minimum.at(low, g, new)
            new = low[g]
        if (new == label).all():
            return np.unique(label, return_inverse=True)[1].ravel()
        label = new


def thickness(rig):
    """Inches from each vertex to the other side of the body, along its normal."""
    v = torch.from_numpy(rig["verts"][:, :6].astype(np.float32))
    t = v[torch.from_numpy(rig["indices"].reshape(-1, 3).astype(np.int64)), :3]
    a, e, f = t[:, 0], t[:, 1] - t[:, 0], t[:, 2] - t[:, 0]
    out = []
    for p in v.split(256):
        d = -p[:, None, 3:6]
        o = p[:, None, :3] - a[None]
        h = torch.linalg.cross(d, f[None].expand(len(p), -1, -1))
        det = (e[None] * h).sum(-1)
        k = 1 / torch.where(det.abs() < 1e-9, torch.full_like(det, 1e-9), det)
        x = (o * h).sum(-1) * k
        q = torch.linalg.cross(o, e[None].expand(len(p), -1, -1))
        y = (d * q).sum(-1) * k
        z = (f[None] * q).sum(-1) * k
        hit = (x >= 0) & (y >= 0) & (x + y <= 1) & (z > .02)
        out.append(torch.where(hit, z, torch.full_like(z, 1e3)).amin(1))
    near = torch.cat(out).numpy()
    w = weld(rig["verts"][:, :3])
    low = np.full(w.max() + 1, 1e3)
    np.minimum.at(low, w, near)
    # One ray may slip past a neighbour: take the least of the nearest vertices.
    low = low[w]
    for _ in range(2):
        mean = low.copy()
        tri = rig["indices"].reshape(-1, 3)
        for i in range(3):
            np.minimum.at(mean, tri[:, i], low[tri[:, i - 1]])
            np.minimum.at(mean, tri[:, i - 1], low[tri[:, i]])
        low = np.minimum(low, mean)
        flat = np.full(w.max() + 1, 1e3)
        np.minimum.at(flat, w, low)
        low = flat[w]
    return low


def split(v, sections, parents, limit, room):
    """One round: halve each edge longer than limit (per welded vertex), on all of its sides."""
    w = weld(v[:, :3])
    count = w.max() + 1
    rep = np.full(count, len(v))
    np.minimum.at(rep, w, np.arange(len(v)))
    tri = np.concatenate([t for _, t in sections])
    edges = np.sort(np.concatenate([tri[:, [0, 1]], tri[:, [1, 2]], tri[:, [2, 0]]]), axis=1)
    edges = np.unique(edges, axis=0)
    ends = np.sort(w[edges], axis=1)
    a, b = rep[ends[:, 0]], rep[ends[:, 1]]
    size = np.linalg.norm(v[a, :3] - v[b, :3], axis=1)
    need = size / np.minimum(limit[ends[:, 0]], limit[ends[:, 1]])
    long = need > 1
    if len(v) + long.sum() > room:          # the longest first; copies of an edge stay together
        long = need > np.sort(need)[::-1][max(0, room - len(v))]
    if long.sum() < 50:
        return None
    edges, a, b = edges[long], a[long], b[long]
    new = np.zeros((len(edges), v.shape[1]), dtype="<f4")
    new[:, :3] = (v[a, :3] + v[b, :3]) / 2              # one position for all copies
    n = v[edges[:, 0], 3:6] + v[edges[:, 1], 3:6]
    new[:, 3:6] = n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-8)
    new[:, 6:8] = (v[edges[:, 0], 6:8] + v[edges[:, 1], 6:8]) / 2
    for i, (x, y) in enumerate(zip(a, b)):
        mix = {}
        for q in (x, y):
            for bone, weight in zip(v[q:q + 1, 8:9].view("u1").ravel(), v[q, 9:13]):
                if weight > 0:
                    mix[int(bone)] = mix.get(int(bone), 0) + float(weight) / 2
        best = sorted(mix.items(), key=lambda k: (-k[1], k[0]))[:4]
        total = sum(k[1] for k in best)
        new[i, 9:9 + len(best)] = [k[1] / total for k in best]
        new[i:i + 1, 8:9].view("u1")[0, :len(best)] = [k[0] for k in best]
    at = {(int(x), int(y)): len(v) + i for i, (x, y) in enumerate(edges)}
    length = lambda x, y: np.linalg.norm(full[x, :3] - full[y, :3])
    full = np.vstack([v, new])
    out = []
    for mat, tris in sections:
        rows = []
        for t in tris.tolist():
            mid = [at.get((min(t[i], t[i - 2]), max(t[i], t[i - 2]))) for i in range(3)]
            have = sum(m is not None for m in mid)
            if have == 0:
                rows.append(t)
            elif have == 3:
                rows += [[t[0], mid[0], mid[2]], [t[1], mid[1], mid[0]], [t[2], mid[2], mid[1]], mid]
            else:
                i = next(i for i in range(3) if mid[i] is not None and mid[i - 1] is None)
                p, q, r = t[i:] + t[:i]
                x, y = mid[i], mid[i - 2]
                if y is None:
                    rows += [[p, x, r], [x, q, r]]
                else:
                    rows.append([x, q, y])
                    rows += [[p, x, y], [p, y, r]] if length(p, y) < length(r, x) else [[p, x, r], [x, y, r]]
        out.append((mat, np.array(rows, dtype=int).reshape(-1, 3)))
    return full, out, np.vstack([parents, edges])


def displace(verts, indices, parts, parents, heights, kinds, still, thick, room=40000, step=None):
    """Dense geometry lifted by the height of its material. All units: inches.

    heights: material -> picture in texels; still: points that must not move
    (eyes) with their radius; thick: flesh under each vertex of the .rig
    (thickness()), so that fingers and ears neither swell nor fold. Seams take the mean of their copies, so they
    stay closed; the normals stay, as the normal map holds the same relief.
    """
    v = np.array(verts, dtype="<f4")
    indices = np.asarray(indices).ravel()
    sections = [(m, indices[a:a + n].reshape(-1, 3).astype(int)) for m, a, n in parts]
    tall = np.ptp(v[:, 2])
    step = step or max(tall / 105, 1.)       # below an inch nobody sees the edge, the processor does

    def lift(v, sections, parents):
        """Height of each vertex in inches and its welded mean."""
        h = np.zeros(len(v))
        deep = np.concatenate([thick, np.zeros(len(v) - len(thick))])
        for a in range(len(thick), len(v), 4096):       # parents come first, but may share a block
            for _ in range(3):
                b = min(a + 4096, len(v))
                deep[a:b] = deep[parents[a - len(thick):b - len(thick)]].min(axis=1)
        for mat, tris in sections:
            if mat not in heights or not len(tris):
                continue
            p, uv = v[tris, :3].astype(float), v[tris, 6:8].astype(float)
            area = np.linalg.norm(np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0]), axis=1)
            a, b = uv[:, 1] - uv[:, 0], uv[:, 2] - uv[:, 0]
            flat = np.abs(a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0])
            total, room_ = np.zeros(len(v)), np.zeros(len(v))
            for i in range(3):
                np.add.at(total, tris[:, i], area)
                np.add.at(room_, tris[:, i], flat)
            own = np.unique(tris)
            image = heights[mat]
            texel = np.sqrt(total[own] / np.maximum(room_[own], 1e-12) / image.size)
            texel = np.minimum(texel, 3 * np.median(texel))
            o = KINDS[kinds[mat]]
            x = sample(image, v[own, 6:8].astype(float)) * texel * o["lift"] / o["gain"]
            cap = np.minimum(o["limit"] / 100 * tall, .09 * deep[own]) + 1e-6
            h[own] = cap * np.tanh(x / cap)
        w = weld(v[:, :3])
        mean = np.bincount(w, h) / np.bincount(w)
        for at, radius in still:
            d = np.linalg.norm(v[:, :3] - np.array(at), axis=1)
            k = np.clip((d - radius * 1.15) / (radius * 1.2), 0, 1)
            mean = mean * (np.bincount(w, k) / np.bincount(w))
        return w, mean

    for _ in range(6):
        w, mean = lift(v, sections, parents)
        # Edges shorten where the height changes along them.
        tri = np.concatenate([t for _, t in sections])
        rough = np.zeros(w.max() + 1)
        for i in range(3):
            a, b = w[tri[:, i]], w[tri[:, i - 1]]
            np.maximum.at(rough, a, np.abs(mean[a] - mean[b]))
            np.maximum.at(rough, b, np.abs(mean[a] - mean[b]))
        busy = np.clip(rough / (.10 * step * KINDS["flesh"]["limit"] + 1e-6) / 2.2, 0, 1)
        more = split(v, sections, parents, step * (2.1 - 1.1 * busy), room)
        if more is None:
            break
        v, sections, parents = more
    w, mean = lift(v, sections, parents)
    n = np.stack([np.bincount(w, v[:, 3 + i]) for i in range(3)], 1)
    n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-8)
    v[:, :3] += (n * mean[:, None])[w]
    print("relief verts", len(verts), "->", len(v), "lift cm min/mean/max",
          *(round(float(x) * 2.54, 2) for x in (mean.min(), np.abs(mean).mean(), mean.max())))
    assert all(len(t) for (_, t), (_, _, n) in zip(sections, parts) if n)
    triangles, out, first = [], [], 0
    for mat, t in sections:
        out.append((mat, first, t.size))
        first += t.size
        triangles.append(t)
    return v, np.concatenate(triangles).astype("<u4").ravel(), out, parents
