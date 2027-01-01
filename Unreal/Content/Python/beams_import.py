"""/Game/Beams: materials of AshenBeams.h (shared by all maps, no game data).

Instance data of M_Beam: 0 strength, 1-3 colour, 4 start width / end width,
5 near fade distance (cm), 6 seed, 7 where the fade to the end starts (0-1). M_Mote: 0 strength, 1-3 colour.
The streak noise is generated here. Run by Tools/beams_import.sh.
"""
import os
import random
import struct
import traceback
import zlib
from pathlib import Path

import unreal as u

edit, lib = u.MaterialEditingLibrary, u.EditorAssetLibrary
tools = u.AssetToolsHelpers.get_asset_tools()
folder = "/Game/Beams"
out = Path(os.environ["RB_OUT"])


def noise_png(path, size=256):
    """Tileable value noise of three octaves, grey."""
    rand = random.Random(7)
    grids = [(n, [[rand.random() for _ in range(n)] for _ in range(n)], amp) for n, amp in ((8, .55), (16, .3), (32, .15))]

    def value(x, y):
        total = 0.0
        for n, g, amp in grids:
            fx, fy = x * n / size, y * n / size
            i, j = int(fx), int(fy)
            tx, ty = fx - i, fy - j
            tx, ty = tx * tx * (3 - 2 * tx), ty * ty * (3 - 2 * ty)
            a = g[j % n][i % n] * (1 - tx) + g[j % n][(i + 1) % n] * tx
            b = g[(j + 1) % n][i % n] * (1 - tx) + g[(j + 1) % n][(i + 1) % n] * tx
            total += amp * (a * (1 - ty) + b * ty)
        return total

    raw = b"".join(b"\0" + bytes(int(255 * value(x, y)) for x in range(size)) for y in range(size))

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 0, 0, 0, 0)) +
                     chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def material(name):
    path = folder + "/" + name
    m = lib.load_asset(path) if lib.does_asset_exist(path) else \
        tools.create_asset(name, folder, u.Material, u.MaterialFactoryNew())
    edit.delete_all_material_expressions(m)
    for k, v in dict(blend_mode=u.BlendMode.BLEND_ADDITIVE, shading_model=u.MaterialShadingModel.MSM_UNLIT,
                     two_sided=True, used_with_instanced_static_meshes=True).items():
        m.set_editor_property(k, v)
    return m


def node(m, kind, x, y, **settings):
    n = edit.create_material_expression(m, getattr(u, "MaterialExpression" + kind), x, y)
    for k, v in settings.items():
        n.set_editor_property(k, v)
    return n


def link(a, b, pin, out_name=""):
    if not edit.connect_material_expressions(a, out_name, b, pin):
        raise RuntimeError("Cannot connect " + pin)


def output(n, prop):
    if not edit.connect_material_property(n, "", prop):
        raise RuntimeError(str(prop))


def custom(m, x, y, code, kind, sources):
    n = node(m, "Custom", x, y)
    inputs = []
    for name, _, _ in sources:
        i = u.CustomInput()
        i.set_editor_property("input_name", name)
        inputs.append(i)
    n.set_editor_property("inputs", inputs)
    n.set_editor_property("code", code)
    n.set_editor_property("output_type", kind)
    for name, source, pin in sources:
        link(source, n, name, pin)
    return n


def data(m, index, y, value=0.0):
    return node(m, "PerInstanceCustomData", -1400, y, data_index=index, const_default_value=value)


def save(asset):
    if not lib.save_loaded_asset(asset, False):
        raise RuntimeError(asset.get_name())


try:
    noise_png(out / "T_BeamNoise.png")
    task = u.AssetImportTask()
    for k, v in dict(filename=str(out / "T_BeamNoise.png"), destination_path=folder,
                     automated=True, replace_existing=True, save=True).items():
        task.set_editor_property(k, v)
    tools.import_asset_tasks([task])
    noise = lib.load_asset(folder + "/T_BeamNoise")
    noise.set_editor_property("srgb", False)
    noise.set_editor_property("compression_settings", u.TextureCompressionSettings.TC_GRAYSCALE)
    save(noise)
    float1, float2, float3 = u.CustomMaterialOutputType.CMOT_FLOAT1, u.CustomMaterialOutputType.CMOT_FLOAT2, u.CustomMaterialOutputType.CMOT_FLOAT3

    m = material("M_Beam")
    uv = node(m, "TextureCoordinate", -1400, -300)
    time = node(m, "Time", -1400, -200)
    seed = data(m, 6, -100)
    # Two layers of streaks, long in the direction of the light, drifting slowly
    # against each other: the shaft is never a flat sheet.
    uv1 = custom(m, -1100, -300, "return float2(UV.x*1.7+Seed*7.3+T*0.006, UV.y*0.22-T*0.011+Seed);", float2,
                 [("UV", uv, ""), ("T", time, ""), ("Seed", seed, "")])
    uv2 = custom(m, -1100, -150, "return float2(UV.x*3.9+Seed*3.1-T*0.013, UV.y*0.55+T*0.007);", float2,
                 [("UV", uv, ""), ("T", time, ""), ("Seed", seed, "")])
    n1 = node(m, "TextureSample", -900, -300, texture=noise, sampler_type=u.MaterialSamplerType.SAMPLERTYPE_LINEAR_GRAYSCALE)
    n2 = node(m, "TextureSample", -900, -100, texture=noise, sampler_type=u.MaterialSamplerType.SAMPLERTYPE_LINEAR_GRAYSCALE)
    link(uv1, n1, "UVs")
    link(uv2, n2, "UVs")
    # Across: a bell, narrower near the source. Along: rises out of the window,
    # dies before the floor. Near the eye: nothing.
    shape = custom(m, -600, 0, """
float half_ = lerp(Ratio, 1.0, smoothstep(0.0, 1.0, UV.y));
float x = (UV.x * 2.0 - 1.0) / max(half_, 0.05);
float core = saturate(1.0 - x * x);
core = core * core * (0.7 + 0.3 * core);
float along = smoothstep(0.0, 0.14, UV.y) * (1.0 - smoothstep(End, 1.0, UV.y)) * lerp(1.15, 0.8, UV.y);
float streak = saturate((A * 0.62 + B * 0.38 - 0.5) * 2.0 + 0.55) * 1.0 + 0.45;
float close = saturate((Depth - 40.0) / max(Near, 1.0));
return Strength * core * along * streak * close * close;""", float1,
                   [("UV", uv, ""), ("Ratio", data(m, 4, 100, 1.0), ""), ("A", n1, "R"), ("B", n2, "R"),
                    ("Depth", node(m, "PixelDepth", -1400, 200), ""), ("Near", data(m, 5, 300, 250.0), ""),
                    ("Strength", data(m, 0, 400), ""), ("End", data(m, 7, 800, 0.5), "")])
    colour = custom(m, -300, 100, "return float3(R,G,B)*S;", float3,
                    [("R", data(m, 1, 500, 1.0), ""), ("G", data(m, 2, 600, 1.0), ""), ("B", data(m, 3, 700, 1.0), ""),
                     ("S", shape, "")])
    output(colour, u.MaterialProperty.MP_EMISSIVE_COLOR)
    output(node(m, "DepthFade", -200, 400, fade_distance_default=130.0), u.MaterialProperty.MP_OPACITY)
    save(m)

    m = material("M_Mote")
    uv = node(m, "TextureCoordinate", -1400, -300)
    dot = custom(m, -700, 0, """
float d = saturate(1.0 - length(UV * 2.0 - 1.0));
return Strength * d * d * 2.5;""", float1, [("UV", uv, ""), ("Strength", data(m, 0, 100), "")])
    colour = custom(m, -300, 100, "return float3(R,G,B)*S;", float3,
                    [("R", data(m, 1, 200, 1.0), ""), ("G", data(m, 2, 300, 1.0), ""), ("B", data(m, 3, 400, 1.0), ""),
                     ("S", dot, "")])
    output(colour, u.MaterialProperty.MP_EMISSIVE_COLOR)
    output(node(m, "DepthFade", -200, 400, fade_distance_default=15.0), u.MaterialProperty.MP_OPACITY)
    save(m)
    (out / "ready").touch()
    u.log("Beams imported")
except Exception:
    u.log_error(traceback.format_exc())
    raise
