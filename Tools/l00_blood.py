"""Export blood / spark / dust textures to Private/L00Blood/blood.json.

Textures come from the marked local RB_HOST copy through Tools/mesh.py
(the same VMT/VTF resolution as l00_smoke.py); a texture that cannot be
resolved exactly is reported, never silently replaced. Output stays in
Private/ (game data, never published).

The splat atlas used by the deferred decals, the drop/chip/blade materials
and their import are original procedural work and live here too.

Run from the repo root:  RB_HOST=<marked copy> python3 Tools/l00_blood.py
Atlas only (no game data):  python3 Tools/l00_blood.py --splats
Inside the editor (Tools/l00_blood.sh) the same file imports everything.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
OUT = PROJECT / "Private" / "L00Blood"

# key -> (Source material, how the PNG is made, additive, what AshenBlood uses it for)
# "plain": RGBA exactly as decoded.
# "modulate": Source decals with $decal and flat alpha 255 are grey-neutral
#   modulate images; alpha is derived from the darkness against the border
#   grey and colour is set to the stain's own mean (documented, not guessed).
SOURCES = {
    "blood_drop":   ("effects/blood_drop",        "plain",    False, "flying droplet / spatter streak"),
    "blood_mist":   ("effects/blood_core",        "plain",    False, "fine mist at the wound"),
    "blood_blot":   ("effects/blood_part_001",    "plain",    False, "small blot where a droplet lands"),
    "blood_streak": ("decals/flesh/blood1",       "plain",    False, "wall / floor streak"),
    "blood_stain":  ("decals/blood_big_3",        "modulate", False, "large splat on floor and wall"),
    "spark":        ("effects/spark",             "plain",    True,  "spark streak (block, blade on stone/metal)"),
    "spark_flash":  ("effects/yellowflare",       "plain",    True,  "flash at the strike"),
    "dust":         ("particle/smoke_white_thick", "plain",   False, "dust puff (kick against a wall)"),
}


def fail(message):
    print("l00-blood:", message, flush=True)
    raise SystemExit(1)


def modulate_to_rgba(image):
    import numpy as np
    from PIL import Image
    arr = np.asarray(image.convert("RGB")).astype("float32")
    h, w, _ = arr.shape
    border = np.concatenate([arr[0], arr[-1], arr[:, 0], arr[:, -1]])
    ground = border.mean(axis=0)  # the neutral grey of a modulate decal
    lum = arr @ np.array([.299, .587, .114], dtype="float32")
    gl = float(ground @ np.array([.299, .587, .114], dtype="float32"))
    alpha = np.clip((gl - lum) / max(gl * .55, 1.0), 0.0, 1.0)
    alpha = np.clip(alpha * 1.25, 0.0, 1.0) ** .8
    mean = arr[alpha > .5].mean(axis=0) if (alpha > .5).any() else arr.mean(axis=(0, 1))
    out = np.zeros((h, w, 4), dtype="uint8")
    out[..., :3] = np.clip(mean, 0, 255).astype("uint8")
    out[..., 3] = (alpha * 255).astype("uint8")
    return Image.fromarray(out, "RGBA")


# --- procedural splat atlas (original art) -----------------------------------
CELL = 512
# cell index -> shape; AshenBlood.h picks cells by the same numbers.
CELLS = ("splat", "splat", "spray", "spray", "dots", "drip", "pool", "pool")


def _noise(rnd, n, octaves):
    """Periodic 1-D noise over an angle table, about -1..1."""
    import math
    waves = [(k, rnd.uniform(0, 2 * math.pi), rnd.uniform(.4, 1.0) / (k ** .7)) for k in octaves]
    total = sum(w[2] for w in waves)
    return [sum(a * math.sin(k * 2 * math.pi * i / n + p) for k, p, a in waves) / total for i in range(n)]


def _cell(kind, seed):
    """One coverage mask, CELL x CELL, drawn at 3x and reduced for clean edges."""
    import math
    import random
    from PIL import Image, ImageDraw
    rnd = random.Random(seed)
    s = CELL * 3
    img = Image.new("L", (s, s), 0)
    d = ImageDraw.Draw(img)

    def blob(cx, cy, r, rough, spikes=(2, 3, 5, 9, 17)):
        n = 180
        wave = _noise(rnd, n, spikes)
        d.polygon([((cx + math.cos(i * 2 * math.pi / n) * r * (1 + rough * wave[i])) * s,
                    (cy + math.sin(i * 2 * math.pi / n) * r * (1 + rough * wave[i])) * s)
                   for i in range(n)], fill=255)

    def drop(x, y, r, angle, stretch):
        # teardrop: round head away from the origin, thin tail towards it
        ca, sa = math.cos(angle), math.sin(angle)
        pts = []
        for i in range(24):
            t = i * 2 * math.pi / 24
            u, v = math.cos(t), math.sin(t)
            u = u * (1 if u > 0 else stretch)
            w = 1.0 if u > 0 else max(.15, 1 + u / stretch)
            pts.append(((x + (u * ca - v * w * sa) * r) * s, (y + (u * sa + v * w * ca) * r) * s))
        d.polygon(pts, fill=255)

    def margin(x, y, r):
        return .03 + r < x < .97 - r and .03 + r < y < .97 - r

    if kind == "splat":
        blob(.5, .5, .17, .42)
        for _ in range(7):
            blob(.5 + rnd.uniform(-.12, .12), .5 + rnd.uniform(-.12, .12), rnd.uniform(.04, .1), .5)
        for _ in range(22):
            a = rnd.uniform(0, 2 * math.pi)
            reach = rnd.uniform(.22, .42)
            w = rnd.uniform(.006, .018)
            tip = (.5 + math.cos(a) * reach, .5 + math.sin(a) * reach)
            d.polygon([((.5 + math.cos(a + 1.57) * w * 2) * s, (.5 + math.sin(a + 1.57) * w * 2) * s),
                       (tip[0] * s, tip[1] * s),
                       ((.5 - math.cos(a + 1.57) * w * 2) * s, (.5 - math.sin(a + 1.57) * w * 2) * s)], fill=255)
            drop(tip[0], tip[1], w * rnd.uniform(.7, 1.5), a, rnd.uniform(1.5, 3.5))
        for _ in range(150):
            a = rnd.uniform(0, 2 * math.pi)
            reach = .2 + .28 * rnd.random() ** .8
            r = .003 + .016 * rnd.random() ** 4
            x, y = .5 + math.cos(a) * reach, .5 + math.sin(a) * reach
            if margin(x, y, r):
                drop(x, y, r, a, rnd.uniform(1.0, 2.2))
    elif kind == "spray":  # flung towards +U
        ox, oy = .12, .5
        blob(ox + .08, oy, .075, .55)
        for _ in range(8):
            t = rnd.random()
            blob(ox + .1 + t * .3, oy + rnd.gauss(0, .035), .05 * (1 - t) + .012, .6)
        for _ in range(260):
            reach = .08 + .76 * rnd.random() ** 1.15
            a = rnd.gauss(0, .2)
            r = (.003 + .022 * rnd.random() ** 3) * (1.15 - reach * .55)
            x, y = ox + math.cos(a) * reach, oy + math.sin(a) * reach
            if margin(x, y, r * 3):
                drop(x, y, r, a, rnd.uniform(1.8, 5.0))
    elif kind == "dots":
        for _ in range(55):
            x, y = .5 + rnd.gauss(0, .17), .5 + rnd.gauss(0, .17)
            r = .006 + .032 * rnd.random() ** 3
            if margin(x, y, r * 2):
                blob(x, y, r, .25, (2, 3, 5))
    elif kind == "drip":  # runs towards +V (down a wall)
        blob(.5, .2, .13, .45)
        for _ in range(6):
            blob(.5 + rnd.uniform(-.17, .17), .2 + rnd.uniform(-.07, .07), rnd.uniform(.03, .07), .5)
        for i in range(8):
            x = .34 + i * .046 + rnd.uniform(-.012, .012)
            length = rnd.uniform(.12, .68)
            w = rnd.uniform(.007, .02)
            y, px = .22, x
            while y < .22 + length:
                nx = px + rnd.uniform(-.003, .003)
                d.line([(px * s, y * s), (nx * s, (y + .02) * s)], fill=255,
                       width=max(3, int(w * s * (1.25 - .5 * (y - .22) / length))))
                px, y = nx, y + .02
            blob(px, y, w * rnd.uniform(.75, 1.05), .15, (2, 3))
        for _ in range(60):
            x, y, r = .5 + rnd.gauss(0, .16), .2 + rnd.gauss(0, .1), .004 + .012 * rnd.random() ** 3
            if margin(x, y, r):
                blob(x, y, r, .2, (2, 3))
    else:  # pool: one smooth-edged irregular body
        blob(.5, .5, .3, .22, (2, 3, 4, 6, 9, 13))
        for _ in range(7):
            a = rnd.uniform(0, 2 * math.pi)
            blob(.5 + math.cos(a) * .23, .5 + math.sin(a) * .23, rnd.uniform(.08, .15), .25, (2, 3, 5, 7))
    return img.resize((CELL, CELL), Image.LANCZOS)


def splats():
    """splat_mask.png: R coverage, G thickness."""
    import numpy as np
    from PIL import Image, ImageFilter
    (OUT / "textures").mkdir(parents=True, exist_ok=True)
    w, h = CELL * 4, CELL * 2
    mask = np.zeros((h, w, 3), dtype="uint8")
    for i, kind in enumerate(CELLS):
        cover = _cell(kind, 1231 + i * 17)
        near = np.asarray(cover.filter(ImageFilter.GaussianBlur(4))).astype("float32") / 255
        wide = np.asarray(cover.filter(ImageFilter.GaussianBlur(20))).astype("float32") / 255
        a = np.asarray(cover).astype("float32") / 255
        yy, xx = np.mgrid[0:CELL, 0:CELL].astype("float32") / CELL
        mottle = (np.sin(xx * 23 + 4 * np.sin(yy * 11 + i)) * np.sin(yy * 19 + 3 * np.sin(xx * 13))) * .12
        thick = np.clip(a * (.25 * near + .75 * wide ** 1.5 + mottle * wide), 0, 1)
        ys, xs = (i // 4) * CELL, (i % 4) * CELL
        mask[ys:ys + CELL, xs:xs + CELL, 0] = np.asarray(cover)
        mask[ys:ys + CELL, xs:xs + CELL, 1] = (thick * 255).astype("uint8")
    Image.fromarray(mask, "RGB").save(OUT / "textures" / "splat_mask.png")
    print("L00Blood atlas 8 plam", flush=True)


# --- editor side --------------------------------------------------------------
def import_decals():
    import unreal as u
    base = Path(os.environ["RB_PRIVATE"]).resolve() / "L00Blood"
    tools = u.AssetToolsHelpers.get_asset_tools()
    edit = u.MaterialEditingLibrary
    lib = u.EditorAssetLibrary
    prop = u.MaterialProperty
    folder = "/Game/L00Blood/Decals"
    textures = {}
    for name in ("splat_mask",):
        task = u.AssetImportTask()
        task.filename = str(base / "textures" / (name + ".png"))
        task.destination_path = folder
        task.automated = task.replace_existing = task.save = True
        tools.import_asset_tasks([task])
        tex = lib.load_asset(folder + "/" + name)
        if not isinstance(tex, u.Texture2D):
            raise RuntimeError("Missing atlas texture " + name)
        tex.set_editor_property("srgb", False)
        tex.set_editor_property("compression_settings", u.TextureCompressionSettings.TC_MASKS)
        if not lib.save_loaded_asset(tex, False):
            raise RuntimeError("Could not save " + name)
        textures[name] = tex

    def material(name):
        path = folder + "/" + name
        m = lib.load_asset(path) if lib.does_asset_exist(path) else \
            tools.create_asset(name, folder, u.Material, u.MaterialFactoryNew())
        edit.delete_all_material_expressions(m)
        return m, path

    def node(m, cls, **props):
        e = edit.create_material_expression(m, cls, -600, 0)
        for k, v in props.items():
            e.set_editor_property(k, v)
        return e

    def link(a, b, pin, out=""):
        if not edit.connect_material_expressions(a, out, b, pin):
            raise RuntimeError("wire " + pin + " " + b.get_name())

    def out(a, p, pin=""):
        if not edit.connect_material_property(a, pin, p):
            raise RuntimeError("wire output " + str(p))

    def scalar(m, name, value):
        return node(m, u.MaterialExpressionScalarParameter, parameter_name=name, default_value=value)

    def colour(m, r, g, b):
        return node(m, u.MaterialExpressionConstant3Vector, constant=u.LinearColor(r, g, b, 1))

    def const(m, v):
        return node(m, u.MaterialExpressionConstant, r=v)

    def two(m, cls, a, b, oa="", ob=""):
        e = node(m, cls)
        link(a, e, "A", oa)
        link(b, e, "B", ob)
        return e

    def mix(m, a, b, t, ot=""):
        e = node(m, u.MaterialExpressionLinearInterpolate)
        link(a, e, "A")
        link(b, e, "B")
        link(t, e, "Alpha", ot)
        return e

    mul, add = u.MaterialExpressionMultiply, u.MaterialExpressionAdd

    def finish(m, path):
        if not lib.save_loaded_asset(m, False):
            raise RuntimeError("Could not save " + path)

    # Wet blood lying on a surface. Lit, so it can never glow in the dark.
    m, path = material("M_BloodDecal")
    m.set_editor_property("material_domain", u.MaterialDomain.MD_DEFERRED_DECAL)
    m.set_editor_property("blend_mode", u.BlendMode.BLEND_TRANSLUCENT)
    uv = node(m, u.MaterialExpressionTextureCoordinate)
    size = node(m, u.MaterialExpressionConstant2Vector, r=.25, g=.5)
    offset = two(m, u.MaterialExpressionAppendVector, scalar(m, "CellU", 0), scalar(m, "CellV", 0))
    at = two(m, add, two(m, mul, uv, size), offset)
    mask = node(m, u.MaterialExpressionTextureSample, texture=textures["splat_mask"],
                sampler_type=u.MaterialSamplerType.SAMPLERTYPE_MASKS)
    link(at, mask, "UVs")
    age = scalar(m, "Age", 0)
    tint = node(m, u.MaterialExpressionVectorParameter, parameter_name="Tint",
                default_value=u.LinearColor(1, 1, 1, 1))
    wet = mix(m, colour(m, .22, .004, .002), colour(m, .07, .001, .0008), mask, "G")
    dried = mix(m, const(m, 1), const(m, .38), age)
    out(two(m, mul, two(m, mul, wet, dried), tint), prop.MP_BASE_COLOR)
    out(mix(m, scalar(m, "Wet", .36), const(m, .7), age), prop.MP_ROUGHNESS)
    out(const(m, .12), prop.MP_SPECULAR)
    # No normal output on purpose: the blood keeps the relief of what it lies on.
    out(two(m, mul, mask, scalar(m, "Alpha", 1), "R"), prop.MP_OPACITY)
    finish(m, path)

    # Flying drops and bone chips: opaque lit instanced meshes.
    for name, rgb, rough in (("M_BloodDrop", (.34, .006, .003), .14), ("M_BoneChip", (.30, .24, .15), .65)):
        m, path = material(name)
        m.set_editor_property("used_with_instanced_static_meshes", True)
        dark = node(m, u.MaterialExpressionPerInstanceCustomData, data_index=0, const_default_value=1.0)
        out(two(m, mul, colour(m, *rgb), dark), prop.MP_BASE_COLOR)
        out(const(m, rough), prop.MP_ROUGHNESS)
        finish(m, path)

    # Thrown sheet of blood and fine mist: lit translucent quads.
    # Custom data: 0 alpha, 1 darkness, 2 cell U, 3 cell V.
    m, path = material("M_BloodSpray")
    m.set_editor_property("blend_mode", u.BlendMode.BLEND_TRANSLUCENT)
    m.set_editor_property("two_sided", True)
    m.set_editor_property("used_with_instanced_static_meshes", True)
    m.set_editor_property("translucency_lighting_mode",
                          u.TranslucencyLightingMode.TLM_VOLUMETRIC_NON_DIRECTIONAL)

    def data(i, v):
        return node(m, u.MaterialExpressionPerInstanceCustomData, data_index=i, const_default_value=v)

    uv = node(m, u.MaterialExpressionTextureCoordinate)
    size = node(m, u.MaterialExpressionConstant2Vector, r=.25, g=.5)
    at = two(m, add, two(m, mul, uv, size), two(m, u.MaterialExpressionAppendVector, data(2, .5), data(3, 0)))
    mask = node(m, u.MaterialExpressionTextureSample, texture=textures["splat_mask"],
                sampler_type=u.MaterialSamplerType.SAMPLERTYPE_MASKS)
    link(at, mask, "UVs")
    out(two(m, mul, colour(m, .42, .008, .004), data(1, 1)), prop.MP_BASE_COLOR)
    out(two(m, mul, mask, data(0, 0), "R"), prop.MP_OPACITY)
    finish(m, path)

    # Blood on the blade: vertex alpha says where, Amount how much.
    m, path = material("M_BloodBlade")
    m.set_editor_property("blend_mode", u.BlendMode.BLEND_TRANSLUCENT)
    m.set_editor_property("translucency_lighting_mode",
                          u.TranslucencyLightingMode.TLM_SURFACE_PER_PIXEL_LIGHTING)
    vc = node(m, u.MaterialExpressionVertexColor)
    out(colour(m, .09, .002, .001), prop.MP_BASE_COLOR)
    out(const(m, .26), prop.MP_ROUGHNESS)
    out(const(m, .5), prop.MP_SPECULAR)
    cover = node(m, u.MaterialExpressionSaturate)
    link(two(m, mul, two(m, u.MaterialExpressionSubtract,
                         two(m, add, scalar(m, "Amount", 0), vc, "", "A"), const(m, 1)),
             const(m, 6)), cover, "")
    out(two(m, mul, cover, const(m, .9)), prop.MP_OPACITY)
    finish(m, path)
    u.log("L00Blood decal assets ready")


def main():
    splats()
    if "--splats" in sys.argv:
        return
    host = Path(os.environ.get("RB_HOST", "")).expanduser()
    if not (host / ".ashen-l00-sandbox").is_file():
        fail("RB_HOST nie wskazuje oznaczonej lokalnej kopii (brak .ashen-l00-sandbox)")
    if not (host / "game" / "ashen_r2" / "maps" / "l00.bsp").is_file():
        fail("brak l00.bsp w RB_HOST")
    os.environ.setdefault("RB_HOST", str(host))
    sys.path.insert(0, str(PROJECT / "Tools"))
    import mesh  # same resolution as the base conversion

    (OUT / "textures").mkdir(parents=True, exist_ok=True)
    materials, unresolved = [], []
    for key, (vmt, mode, additive, use) in SOURCES.items():
        pair = mesh.vmt_pair(vmt)
        if pair is None:
            unresolved.append(vmt)
            continue
        image = pair[0].convert("RGBA")
        if mode == "modulate":
            image = modulate_to_rgba(image)
        image.save(OUT / "textures" / f"{key}.png")
        materials.append(dict(
            key=key, source_material=vmt, mode=mode, additive=additive, use=use,
            size=list(image.size), texture=f"textures/{key}.png",
            ue_texture=f"/Game/L00Blood/Textures/{key}.{key}",
            ue_material=f"/Game/L00Blood/Materials/M_{key}.M_{key}"))
    doc = dict(version=1, count=len(materials), materials=materials,
               unresolved_materials=unresolved)
    part = OUT / "blood.json.part"
    part.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n")
    os.replace(part, OUT / "blood.json")
    print(f"L00Blood materialy={len(materials)} nierozwiazane={len(unresolved)}")
    for row in materials:
        print("  %-13s %-28s %-8s %s" % (row["key"], row["source_material"], row["mode"], row["size"]))
    for name in unresolved:
        print("  BRAK", name)
    if unresolved:
        raise SystemExit(2)


if __name__ == "__main__":
    try:
        import unreal  # noqa: F401  (inside the editor: import, do not export)
    except ImportError:
        main()
    else:
        import runpy
        ready = Path(os.environ["RB_PRIVATE"]) / "L00Blood" / "import.ready"
        runpy.run_path(str(PROJECT / "Unreal/Content/Python/l00_blood_import.py"))
        ready.unlink(missing_ok=True)
        import_decals()
        ready.write_text("ok\n")
