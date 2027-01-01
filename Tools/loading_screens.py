#!/usr/bin/env python3
"""Original loading screens and the game logo for the UE menu (local game data).

Reads vgui/chapters/loading_*_widescreen and console/menu_3d_lb from the VPKs of
RB_HOST, upscales them 2x with a local checkpoint and writes to <out> (default
$RB_BASE/Loading): loading_<map>.jpg (2560x1440) and logo.png (with alpha).
The widescreen textures are a 16:9 picture squeezed into 1024x1024.

The output is game data: keep it under Private/, never publish it.

  RB_HOST=... <python with torch+spandrel> Tools/loading_screens.py \
      --model ../work/r1models/2xAoMR_mosr.pth [--out DIR] [--mix 0.65]

Without --model (or without torch) the pictures are resized with Lanczos only.
"""
import argparse, os, shutil, sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from PIL import Image, ImageChops, ImageDraw, ImageFilter
from assets import files, get
from codec import decode

SIZE = (2560, 1440)
CHAPTERS = 'materials/vgui/chapters/loading_'
LOGO = 'mm/materials/console/menu_3d_lb.vtf'
LOGO_BOX = (170, 190, 2000, 1040)  # in the 2048x1536 (4:3) upscaled menu picture
LOGO_WIDTH = 1150  # about 1.2-2x the size on screen; Slate has no mip maps here


def upscaler(path):
    """Image -> image of twice the size."""
    lanczos = lambda im: im.resize((im.width * 2, im.height * 2), Image.LANCZOS)
    if not path:
        return lanczos
    import numpy as np
    import torch
    import torch.nn.functional as F
    from spandrel import ModelLoader
    device = 'cuda' if torch.cuda.is_available() else 'cpu'
    weights = torch.load(path, map_location='cpu', weights_only=True)
    model = ModelLoader().load_from_state_dict(weights)
    assert model.scale == 2
    net = model.model.eval().to(device=device, dtype=torch.float32)

    @torch.inference_mode()
    def run(im):
        x = torch.from_numpy(np.array(im.convert('RGB'))).permute(2, 0, 1)
        x = x.unsqueeze(0).to(device, torch.float32) / 255
        halo, span = 48, 512
        h, w = x.shape[2:]
        pad = F.pad(x, (halo,) * 4, mode='reflect')
        out = torch.empty((1, 3, h * 2, w * 2), device=device)
        for iy in range(0, h, span):
            for ix in range(0, w, span):
                dy, dx = min(span, h - iy), min(span, w - ix)
                z = net(pad[:, :, iy:iy + dy + 2 * halo, ix:ix + dx + 2 * halo].contiguous())
                out[:, :, iy * 2:(iy + dy) * 2, ix * 2:(ix + dx) * 2] = z[:, :, 2 * halo:-2 * halo, 2 * halo:-2 * halo]
        rgb = (out.clamp(0, 1) * 255).round().byte()[0].permute(1, 2, 0).cpu().numpy()
        return Image.fromarray(rgb)
    return run


def picture(key):
    return decode(get(key)).convert('RGB')


def screen(key, up, mix):
    src = picture(key)
    big = up(src)
    if mix < 1:
        big = Image.blend(src.resize(big.size, Image.LANCZOS), big, mix)
    return big.resize(SIZE, Image.LANCZOS)


def logo(up, mix):
    """Cut the logo and its glow out of the dark stone behind it."""
    src = picture(LOGO)
    big = up(src)
    if mix < 1:
        big = Image.blend(src.resize(big.size, Image.LANCZOS), big, mix)
    art = big.resize((2048, 1536), Image.LANCZOS).crop(LOGO_BOX)
    r, g, b = art.split()
    value = ImageChops.lighter(ImageChops.lighter(r, g), b)
    # Solid letters: bright pixels, closed, with every enclosed hole filled.
    solid = art.convert('L').point(lambda v: 255 if v > 124 else 0)
    solid = solid.filter(ImageFilter.MaxFilter(9)).filter(ImageFilter.MinFilter(9))
    outside = Image.new('L', (solid.width + 2, solid.height + 2), 0)
    outside.paste(solid, (1, 1))
    ImageDraw.floodfill(outside, (0, 0), 128)
    holes = outside.crop((1, 1, solid.width + 1, solid.height + 1))
    solid = holes.point(lambda v: 0 if v == 128 else 255)
    # Small bright specks of the stone are not part of the logo.
    core = solid.filter(ImageFilter.MinFilter(7)).filter(ImageFilter.MaxFilter(15))
    solid = ImageChops.darker(solid, core).filter(ImageFilter.GaussianBlur(1.2))
    # Glow: soft alpha from brightness, only near the letters.
    near = solid.filter(ImageFilter.MaxFilter(45)).filter(ImageFilter.GaussianBlur(16))
    near = near.point(lambda v: min(255, v * 2))
    glow = value.filter(ImageFilter.GaussianBlur(1.5)).point(lambda v: max(0, min(255, int((v - 36) * 255 / 170))))
    glow = ImageChops.multiply(glow, near)
    alpha = ImageChops.lighter(solid, glow)
    out = art.convert('RGBA')
    out.putalpha(alpha)
    # Take the stone back out of the half transparent glow.
    px = out.load()
    back = (20, 19, 21)
    for y in range(out.height):
        for x in range(out.width):
            cr, cg, cb, a = px[x, y]
            if 0 < a < 255:
                k = a / 255
                px[x, y] = tuple(max(0, min(255, int((c - (1 - k) * bc) / k)))
                                 for c, bc in zip((cr, cg, cb), back)) + (a,)
    box = alpha.point(lambda v: 255 if v > 6 else 0).getbbox()
    out = out.crop(box)
    return out.resize((LOGO_WIDTH, round(out.height * LOGO_WIDTH / out.width)), Image.LANCZOS)


def menu(out):
    resource = Path(os.environ["RB_HOST"]) / "game/mm/resource"
    shutil.copyfile(resource / "DM.ttf", out / "DM.ttf")
    # The original menu's astronomical engraving, cut out of its black backing.
    ink = picture("mm/materials/console/menu_3d_bkg_widescreen.vtf").convert("L")
    ink = ink.resize((1920, 1080), Image.LANCZOS)
    engraving = Image.new("RGBA", ink.size, (184, 146, 63, 0))
    engraving.putalpha(ink.point(lambda x: min(105, x * 2)))
    engraving.save(out / "runes.png")
    # Backups only for slots for which Source has not written a TGA.
    for key in ("l00", "l01_a", "l02_b1"):
        im = picture("mm/" + CHAPTERS + key + "_widescreen.vtf")
        im = im.resize((512, 288), Image.LANCZOS).crop((32, 0, 480, 252))
        im.resize((288, 162), Image.LANCZOS).save(out / ("thumb_" + key[:3] + ".jpg"), quality=92)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--out', help='default: $RB_BASE/Loading')
    p.add_argument('--model', help='2x checkpoint (.pth)')
    p.add_argument('--mix', type=float, default=0.65, help='share of the model in the result')
    p.add_argument("--menu-only", action="store_true", help="export font, engraving and save thumbnails only")
    a = p.parse_args()
    out = Path(a.out or Path(os.environ['RB_BASE']) / 'Loading')
    out.mkdir(parents=True, exist_ok=True)
    menu(out)
    if a.menu_only:
        return
    up = upscaler(a.model)
    keys = sorted(k for k in files if CHAPTERS in k and k.endswith('_widescreen.vtf'))
    if not keys:
        sys.exit('Brak obrazów ładowania w VPK (RB_HOST).')
    for key in keys:
        start = time.monotonic()
        name = key.split('/')[-1][:-len('_widescreen.vtf')]
        screen(key, up, a.mix).save(out / (name + '.jpg'), quality=95, subsampling=0)
        print(name, f'{time.monotonic() - start:.1f} s', flush=True)
    logo(up, a.mix).save(out / 'logo.png', optimize=True)
    print('logo', '->', out)


if __name__ == '__main__':
    main()
