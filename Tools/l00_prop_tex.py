"""L00PropTex: 2-4x local upscale of the L00 props seen from close up.

Run from the project root with the r1env Python (torch, spandrel). Reads the
exported L00 GLBs, never downloads and never changes them. Writes only
Private/L00PropTex/: colour, normal (and roughness for plain glTF materials)
plus spec.json for the UE import. Colour below a few source texels is taken
from the original, so brightness and hue stay; the added grain has zero mean.
"""
import io
import json
import os
import struct
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from PIL import Image
from spandrel import ModelLoader

BASE = Path('Private')
OUT = BASE / 'L00PropTex'
MODEL = Path(os.environ.get('RB_SR_MODELS', '../../work/r1models')) / 'RealESRGAN_x2plus.pth'
LOOK = '/Game/L00Look/Instances/M_LocalTex%d'
ENTITY = '/Game/L00Entities/Entities/Materials/'
# GLB, material in it, UE parent material, upscale, grain strength.
TARGETS = (
    # Big chest: lid and body use a few hundred texels for 160 cm.
    ('L00Chest/ChestLid.glb', 'M_ChestMaterial00', '/Game/L00Chest/ChestLid/Materials/M_ChestMaterial00', 4, 1.0),
    ('L00Materials/Details.glb', 'M_LocalTex7', LOOK % 7, 4, 1.0),
    # Small crates, including the tunnel one.
    ('L00Tunnel/TunnelCrate.glb', 'M_TunnelCrateMaterial00',
     '/Game/L00Tunnel/TunnelCrate/TunnelCrate/Materials/M_TunnelCrateMaterial00', 4, 1.0),
    ('L00Entities/Entities.glb', 'M_Entity_crated_new_5', ENTITY + 'M_Entity_crated_new_5', 4, 1.0),
    # Coffin with its lid, tomb, lead coffins.
    ('L00Materials/Details.glb', 'M_LocalTex17', LOOK % 17, 2, .7),
    ('L00Materials/Details.glb', 'M_LocalTex18', LOOK % 18, 2, .7),
    ('L00Materials/Details.glb', 'M_LocalTex19', LOOK % 19, 2, .7),
    ('L00Materials/Details.glb', 'M_LocalTex33', LOOK % 33, 2, .6),
    ('L00Materials/Details.glb', 'M_LocalTex34', LOOK % 34, 2, .6),
)
# Close-up stone and doors that only had their relief painted on. relief: gain
# of the original normal map; micro: shallow height from the colour; cavity:
# darkening of the carved grooves. The door plate is 2 x 8 m with 512 x 1024.
DOOR = '/Game/L00Entrance/Entrance/Materials/M_Entrance_magicdoor_01_2'
LEVER = '/Game/L00Gate/Gate/Materials/M_Gate_levergeneric_m_1'
STONE = (
    ('L00Entrance/assets/Entrance.glb', 'M_Entrance_magicdoor_01_2', DOOR, 2, .8,
     dict(relief=2.2, micro=2.5, cavity=.2)),
    # Sword statue (the "column"), jamb wall beside the last door, arches.
    ('L00Materials/Details.glb', 'M_LocalTex47', LOOK % 47, 2, 1., dict(relief=1.3, micro=3.)),
    ('L00Materials/L00Stone.glb', 'M_generic_l05_l05_templeceiling',
     '/Game/L00Look/Instances/M_generic_l05_l05_templeceiling', 2, .7, dict(relief=1.4, micro=3.)),
    ('L00Materials/Details.glb', 'M_LocalTex15', LOOK % 15, 2, 1., dict(relief=1.4, micro=3.)),
    ('L00Materials/Details.glb', 'M_LocalTex46', LOOK % 46, 2, .8, dict(relief=1.4, micro=2.5)),
    # Stone doors: already 1024 x 2048 with a flat normal, so grain and a
    # normal from the colour only.
    ('L00Materials/Details.glb', 'M_LocalTex22', LOOK % 22, 1, .8, dict(relief=1.0, micro=4.)),
    ('L00Materials/Fittings.glb', 'M_Fitting_ventail01_1',
     '/Game/L00Look/Instances/M_Fitting_ventail01_1', 2, .7, dict(relief=1.4, micro=1.5)),
    ('L00Gate/assets/Gate.glb', 'M_Gate_levergeneric_m_1', LEVER, 2, .7, dict(relief=1.4, micro=1.5)),
)


def height(normal):
    """Frankot-Chellappa integration of a glTF (+Y up) normal in [-1, 1]."""
    nz = normal[0, 2].clamp_min(.2)
    p, q = -normal[0, 0] / nz, normal[0, 1] / nz
    wy = 2 * np.pi * torch.fft.fftfreq(p.shape[0], device=p.device)[:, None]
    wx = 2 * np.pi * torch.fft.fftfreq(p.shape[1], device=p.device)[None, :]
    d = wx * wx + wy * wy
    d[0, 0] = 1
    z = (-1j * wx * torch.fft.fft2(p) - 1j * wy * torch.fft.fft2(q)) / d
    z[0, 0] = 0
    return torch.fft.ifft2(z).real[None, None]


def relieve(n, lum, gain, micro):
    """Steeper slopes of the original normal plus a fine colour height field."""
    slope = n[:, :2] / n[:, 2:].clamp_min(.35) * gain
    h = blur(lum, .8) - blur(lum, 6)
    dx = (torch.roll(h, -1, 3) - torch.roll(h, 1, 3)) / 2
    dy = (torch.roll(h, -1, 2) - torch.roll(h, 1, 2)) / 2
    slope = (slope + torch.cat((-dx, dy), 1) * micro).clamp(-1.6, 1.6)
    return F.normalize(torch.cat((slope, torch.ones_like(lum)), 1), dim=1)


def glb(path, cache={}):
    if path not in cache:
        data = path.read_bytes()
        size = struct.unpack_from('<I', data, 12)[0]
        cache[path] = json.loads(data[20:20 + size]), data[28 + size:]
    return cache[path]


def image(doc, blob, ref):
    view = doc['bufferViews'][doc['images'][doc['textures'][ref['index']]['source']]['bufferView']]
    start = view.get('byteOffset', 0)
    return Image.open(io.BytesIO(blob[start:start + view['byteLength']])).convert('RGB')


def tensor(im):
    return torch.from_numpy(np.asarray(im).copy()).permute(2, 0, 1)[None].float().cuda() / 255


def save(x, path):
    Image.fromarray((x[0].clamp(0, 1) * 255).round().byte().permute(1, 2, 0).cpu().numpy()).save(path)


def blur(x, sigma):
    r = max(1, int(3 * sigma))
    k = torch.exp(-torch.arange(-r, r + 1, device=x.device).float() ** 2 / (2 * sigma * sigma))
    k = k / k.sum()
    c = x.shape[1]
    x = F.pad(x, (r, r, r, r), mode='reflect')
    x = F.conv2d(x, k.view(1, 1, 1, -1).repeat(c, 1, 1, 1), groups=c)
    return F.conv2d(x, k.view(1, 1, -1, 1).repeat(c, 1, 1, 1), groups=c)


def resize(x, size):
    return F.interpolate(x, size=size, mode='bicubic', align_corners=False, antialias=True).clamp(0, 1)


def network(net, x, tile=256, halo=24):
    """One 2x pass in tiles with real context around each."""
    h, w = x.shape[2:]
    padded = F.pad(x, (halo, halo + (-w) % 2, halo, halo + (-h) % 2), mode='reflect')
    out = torch.empty((1, 3, h * 2, w * 2), device=x.device)
    for y in range(0, h, tile):
        for z in range(0, w, tile):
            dy, dx = min(tile, h - y), min(tile, w - z)
            part = net(padded[:, :, y:y + dy + 2 * halo, z:z + dx + 2 * halo])
            out[:, :, y * 2:(y + dy) * 2, z * 2:(z + dx) * 2] = \
                part[:, :, halo * 2:(halo + dy) * 2, halo * 2:(halo + dx) * 2]
    return out.clamp(0, 1)


def unit(a):
    return (a - a.mean()) / a.std().clamp_min(1e-6)


def grain(colour, seed):
    """Zero-mean fine grain that follows planks and speckles flat metal."""
    lum = (colour * torch.tensor([.299, .587, .114], device=colour.device).view(1, 3, 1, 1)).sum(1, True)
    soft = blur(lum, 1.5)
    gx = torch.roll(soft, -1, 3) - torch.roll(soft, 1, 3)
    gy = torch.roll(soft, -1, 2) - torch.roll(soft, 1, 2)
    xx, yy, xy = blur(gx * gx, 10), blur(gy * gy, 10), blur(gx * gy, 10)
    theta = .5 * torch.atan2(2 * xy, xx - yy) + np.pi / 2
    coherence = (torch.sqrt((xx - yy) ** 2 + 4 * xy * xy) / (xx + yy + 1e-7)).clamp(0, 1)
    h, w = lum.shape[2:]
    gen = torch.Generator(device=colour.device).manual_seed(seed)
    noise = blur(torch.randn(lum.shape, device=colour.device, generator=gen), .6)
    py, px = torch.meshgrid(torch.arange(h, device=colour.device), torch.arange(w, device=colour.device), indexing='ij')
    streak = torch.zeros_like(noise)
    for k in range(-9, 10):
        sx = px + torch.cos(theta[0, 0]) * k * 1.4
        sy = py + torch.sin(theta[0, 0]) * k * 1.4
        grid = torch.stack(((sx + .5) / w * 2 - 1, (sy + .5) / h * 2 - 1), -1)[None]
        streak += F.grid_sample(noise, grid, padding_mode='reflection', align_corners=False)
    return unit(unit(streak) * coherence + unit(noise) * (1 - coherence)), lum


@torch.inference_mode()
def build(net, row):
    source, name, parent, factor, strength = row[:5]
    opts = row[5] if len(row) > 5 else {}
    doc, blob = glb(BASE / source)
    material = next(m for m in doc['materials'] if m['name'] == name)
    pbr = material['pbrMetallicRoughness']
    key = parent[len('/Game/'):].replace('/', '_')
    original = tensor(image(doc, blob, pbr['baseColorTexture']))
    size = (original.shape[2] * factor, original.shape[3] * factor)
    out = original
    for _ in range({1: 0, 2: 1, 4: 2}[factor]):
        out = network(net, out)
    plain = resize(original, size)
    out = .85 * out + .15 * plain
    # Keep the original's colour and brightness at anything it could show.
    out = out + blur(plain - out, factor * 1.5)
    noise, lum = grain(out, len(key))
    visible = ((blur(lum, 2) - .02) * 25).clamp(0, 1)
    out = (out * (1 + .065 * strength * noise * visible)).clamp(0, 1)
    if opts.get('cavity') and 'normalTexture' in material:
        raw = resize(tensor(image(doc, blob, material['normalTexture'])), size) * 2 - 1
        h = height(raw)
        deep = blur(h, factor * 8) - h
        out = out * (1 - opts['cavity'] * (deep / (3 * deep.std()).clamp_min(1e-3)).clamp(0, 1))
    save(out, OUT / (key + '_D.png'))
    entry = dict(key=key, parent=parent, maps=['D'], source=list(original.shape[:1:-1]), size=[size[1], size[0]])
    if 'normalTexture' in material:
        normal = tensor(image(doc, blob, material['normalTexture']))
        if max(normal.shape[2:]) > 16 or opts:
            n = resize(normal, size) * 2 - 1
            if opts:
                flat = blur(plain, .6)
                n = relieve(F.normalize(n, dim=1), (flat * torch.tensor(
                    [.299, .587, .114], device=flat.device).view(1, 3, 1, 1)).sum(1, True),
                    opts['relief'], opts['micro'])
            # glTF (+Y up) normal, the grain as a shallow height field.
            gx = torch.roll(noise, -1, 3) - torch.roll(noise, 1, 3)
            gy = torch.roll(noise, -1, 2) - torch.roll(noise, 1, 2)
            bump = torch.cat((-gx, gy, torch.zeros_like(gx)), 1) * .07 * strength * visible
            n = F.normalize(n + bump, dim=1)
            save(n * .5 + .5, OUT / (key + '_N.png'))
            entry['maps'].append('N')
    if not parent.startswith('/Game/L00Look/') and 'metallicRoughnessTexture' in pbr:
        orm = image(doc, blob, pbr['metallicRoughnessTexture'])
        if max(orm.size) <= 16:
            half = (size[0] // 2, size[1] // 2)
            r, g, b = orm.getpixel((0, 0))
            tone = resize((noise * .15 + .5).clamp(0, 1).repeat(1, 3, 1, 1), half)[:, :1] - .5
            rough = g / 255 - tone * .35 * strength
            flat = torch.ones_like(rough)
            save(torch.cat((flat * r / 255, rough, flat * b / 255), 1), OUT / (key + '_ORM.png'))
            entry['maps'].append('ORM')
    print(key, entry['source'], '->', entry['size'], entry['maps'], flush=True)
    return entry


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    weights = torch.load(MODEL, map_location='cpu', weights_only=True)
    net = ModelLoader().load_from_state_dict(weights).model.eval().cuda()
    rows = [build(net, row) for row in TARGETS + STONE if (BASE / row[0]).is_file()]
    (OUT / 'spec.json').write_text(json.dumps(rows, indent=1))
    print('l00-prop-tex exported', len(rows), flush=True)


if __name__ == '__main__':
    main()
