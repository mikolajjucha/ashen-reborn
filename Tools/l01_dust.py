"""UE editor script: /Game/L01Bursts/M_BurstDust, the lit smoke sheet of AshenBursts.h.

The unlit material of the smoke emitters glows in dark rooms. This one takes
the light of the place. A picture of one round puff would show as a disc, so
its edge is torn by noise (T_Noise, made here, no game data) that differs
between sheets and eats the puff as it thins out. Custom data of an instance:
0 alpha, 1-3 colour, 4 random 0-1, 5 depth over which it fades at a wall (cm),
6-8 daylight of the street, which the engine gives to opaque surfaces only.
Run once by l01_dust.sh, after l01_smoke.
"""
import os
import random
import struct
import zlib
from pathlib import Path

import unreal as u

FOLDER, NAME = "/Game/L01Bursts", "M_BurstDust"
PICTURE = "/Game/L01Smoke/Textures/smoke_white_thick"
SIZE = 256
edit, lib, prop = u.MaterialEditingLibrary, u.EditorAssetLibrary, u.MaterialProperty


def noise_file(path):
    """Tiling value noise of five octaves as a grey PNG."""
    rng = random.Random(20261231)
    total = [0.0] * (SIZE * SIZE)
    for cells, weight in ((4, .42), (8, .27), (16, .16), (32, .1), (64, .05)):
        grid = [[rng.random() for _ in range(cells)] for _ in range(cells)]
        step = SIZE // cells
        for y in range(SIZE):
            a, b = grid[y // step], grid[(y // step + 1) % cells]
            t = (y % step) / step
            t = t * t * (3 - 2 * t)
            row = [p + (q - p) * t for p, q in zip(a, b)]
            for x in range(SIZE):
                s = (x % step) / step
                s = s * s * (3 - 2 * s)
                left, right = row[x // step], row[(x // step + 1) % cells]
                total[y * SIZE + x] += weight * (left + (right - left) * s)
    low, high = min(total), max(total)
    grey = bytes(int(255 * (v - low) / (high - low) + .5) for v in total)

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    raw = b"".join(b"\0" + grey[i:i + SIZE] for i in range(0, len(grey), SIZE))
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">2I5B", SIZE, SIZE, 8, 0, 0, 0, 0))
                     + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def noise_texture():
    source = Path(os.environ["RB_OUT"]) / "T_Noise.png"
    noise_file(source)
    task = u.AssetImportTask()
    task.filename, task.destination_path = str(source), FOLDER
    task.automated = task.replace_existing = task.save = True
    u.AssetToolsHelpers.get_asset_tools().import_asset_tasks([task])
    texture = lib.load_asset(FOLDER + "/T_Noise")
    texture.set_editor_property("srgb", False)
    texture.set_editor_property("compression_settings", u.TextureCompressionSettings.TC_MASKS)
    if not lib.save_loaded_asset(texture, False):
        raise RuntimeError("Nie zapisano T_Noise")
    return texture


def build():
    picture = lib.load_asset(PICTURE)
    if not picture:
        raise RuntimeError("Brak " + PICTURE)
    noise = noise_texture()
    path = FOLDER + "/" + NAME
    m = lib.load_asset(path) if lib.does_asset_exist(path) else \
        u.AssetToolsHelpers.get_asset_tools().create_asset(NAME, FOLDER, u.Material, u.MaterialFactoryNew())
    edit.delete_all_material_expressions(m)
    m.set_editor_property("blend_mode", u.BlendMode.BLEND_TRANSLUCENT)
    m.set_editor_property("two_sided", True)
    m.set_editor_property("used_with_instanced_static_meshes", True)
    m.set_editor_property("translucency_lighting_mode",
                          u.TranslucencyLightingMode.TLM_VOLUMETRIC_NON_DIRECTIONAL)

    def node(cls, **props):
        e = edit.create_material_expression(m, getattr(u, "MaterialExpression" + cls), -600, 0)
        for k, v in props.items():
            e.set_editor_property(k, v)
        return e

    def wire(source, target, pin, out=""):
        if not edit.connect_material_expressions(source, out, target, pin):
            raise RuntimeError("wire " + pin)

    def data(i, value):
        return node("PerInstanceCustomData", data_index=i, const_default_value=value)

    def custom(code, size, **inputs):
        e = node("Custom", code=code, output_type=getattr(u.CustomMaterialOutputType, "CMOT_FLOAT%d" % size))
        pins = []
        for name in inputs:
            pin = u.CustomInput()
            pin.set_editor_property("input_name", name)
            pins.append(pin)
        e.set_editor_property("inputs", pins)
        for name, source in inputs.items():
            wire(source[0], e, name, source[1])
        return e

    uv, seed = (node("TextureCoordinate"), ""), (data(4, .5), "")

    def grey(code):
        e = node("TextureSample", texture=noise, sampler_type=u.MaterialSamplerType.SAMPLERTYPE_MASKS)
        wire(custom(code, 2, UV=uv, Seed=seed), e, "Coordinates")
        return e, "R"

    broad = grey("return UV*.55+float2(Seed*7.31,Seed*3.77);")
    fine = grey("return UV*1.4+float2(Seed*5.13,Seed*9.41);")
    puff = node("TextureSample", texture=picture)
    wire(custom("return saturate(UV+(float2(Broad,Fine)-.5)*.22);", 2, UV=uv, Broad=broad, Fine=fine),
         puff, "Coordinates")
    # A wide soft falloff that always ends inside the sheet. The noise only
    # moves its density, so neighbours run into one cloud instead of dots.
    alpha = custom(
        "float r=length(UV-.5)*2.+(Broad-.5)*.45;\n"
        "float rim=saturate((1.-length(UV-.5)*2.)*4.);\n"
        "float body=smoothstep(1.,.05,r)*rim;\n"
        "return body*lerp(.3,1.,smoothstep(.3,.7,Broad*.6+Fine*.4))*lerp(.7,1.,Puff)*Alpha;",
        1, UV=uv, Broad=broad, Fine=fine, Puff=(puff, "A"), Alpha=(data(0, 0.0), ""))
    soft = node("DepthFade", fade_distance_default=45.0)
    wire(alpha, soft, "Opacity")
    wire(data(5, 45.0), soft, "FadeDistance")
    tint = custom("return float3(R,G,B)*(.8+.35*Broad);", 3, R=(data(1, 1.0), ""), G=(data(2, 1.0), ""),
                  B=(data(3, 1.0), ""), Broad=broad)
    street = custom("return Tint*float3(R,G,B);", 3, Tint=(tint, ""), R=(data(6, 0.0), ""),
                    G=(data(7, 0.0), ""), B=(data(8, 0.0), ""))
    for source, target in ((tint, prop.MP_BASE_COLOR), (street, prop.MP_EMISSIVE_COLOR), (soft, prop.MP_OPACITY)):
        if not edit.connect_material_property(source, "", target):
            raise RuntimeError("wire " + str(target))
    if not lib.save_loaded_asset(m, False):
        raise RuntimeError("Nie zapisano " + path)
    u.log("L01DUST gotowe " + path)


build()
