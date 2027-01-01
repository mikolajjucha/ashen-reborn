"""Import Private/L01Decals (Tools/l01_decals.py) into /Game/L01Decals.

L00 counterpart: l00_extras_import.py. Deferred mesh decals except mod2x, which
filters the lit scene. One instance per texture and tint, Nanite stays off, it cannot draw mesh decals.
"""
import hashlib
import json
import os
import traceback
from pathlib import Path

import unreal as u

base = Path(os.environ["RB_BASE"]).resolve()
if Path(u.Paths.convert_relative_path_to_full(u.Paths.project_dir())).resolve() != Path(__file__).resolve().parents[2]:
    raise RuntimeError("wrong project")

assets = u.EditorAssetLibrary
tools = u.AssetToolsHelpers.get_asset_tools()
edit = u.MaterialEditingLibrary


def save(asset):
    if not assets.save_loaded_asset(asset, False):
        raise RuntimeError(asset.get_name())


def run_import(filename, destination):
    task = u.AssetImportTask()
    for k, v in dict(filename=str(filename), destination_path=destination,
                     automated=True, replace_existing=True, save=True).items():
        task.set_editor_property(k, v)
    tools.import_asset_tasks([task])
    return task.get_objects()


def parent(folder, name, default, mode):
    path = folder + "/Look/" + name
    if assets.does_asset_exist(path):
        m = assets.load_asset(path)
        edit.delete_all_material_expressions(m)
    else:
        m = tools.create_asset(name, folder + "/Look", u.Material, u.MaterialFactoryNew())
    if mode == "mod2x":
        # DBuffer forces modulate decals to translucent. Filter the destination
        # on the existing lifted mesh after lighting, with no fog on the factor.
        m.set_editor_property("blend_mode", u.BlendMode.BLEND_MODULATE)
        m.set_editor_property("shading_model", u.MaterialShadingModel.MSM_UNLIT)
        m.set_editor_property("use_translucency_vertex_fog", False)
        m.set_editor_property("two_sided", True)
    else:
        m.set_editor_property("material_domain", u.MaterialDomain.MD_DEFERRED_DECAL)
        m.set_editor_property("blend_mode", u.BlendMode.BLEND_TRANSLUCENT)

    def node(kind, x, y, **settings):
        n = edit.create_material_expression(m, getattr(u, "MaterialExpression" + kind), x, y)
        for k, v in settings.items():
            n.set_editor_property(k, v)
        return n

    def output(n, pin, prop):
        if not edit.connect_material_property(n, pin, getattr(u.MaterialProperty, "MP_" + prop)):
            raise RuntimeError(prop)

    sample = node("TextureSampleParameter2D", -700, 0, parameter_name="Tex", texture=default)
    tint = node("VectorParameter", -700, 300, parameter_name="Tint",
                default_value=u.LinearColor(1, 1, 1, 1))
    colour = node("Multiply", -400, 100)
    if not (edit.connect_material_expressions(sample, "RGB", colour, "A")
            and edit.connect_material_expressions(tint, "", colour, "B")):
        raise RuntimeError("tint")
    if mode == "mod2x":
        sample.set_editor_property("sampler_type", u.MaterialSamplerType.SAMPLERTYPE_LINEAR_COLOR)
        factor = node("Multiply", -200, 100, const_b=255.0 / 128)
        if not edit.connect_material_expressions(colour, "", factor, "A"):
            raise RuntimeError("mod2x")
        output(factor, "", "EMISSIVE_COLOR")
    elif mode in ("add", "add_alpha"):
        # Emissive-only deferred decals blend SrcAlpha, One. Connecting even a
        # constant black base colour would overwrite the receiving surface.
        gain = node("ScalarParameter", -400, 350, parameter_name="Gain", default_value=.2)
        glow = node("Multiply", -200, 100)
        if not (edit.connect_material_expressions(colour, "", glow, "A")
                and edit.connect_material_expressions(gain, "", glow, "B")):
            raise RuntimeError("gain")
        output(glow, "", "EMISSIVE_COLOR")
    elif mode == "unlit":
        # Source draws these unlit: take the wall out and add the texture.
        output(node("Constant", -300, 350, r=0.0), "", "BASE_COLOR")
        dim = node("Multiply", -200, 100, const_b=.6)
        edit.connect_material_expressions(colour, "", dim, "A")
        output(dim, "", "EMISSIVE_COLOR")
    else:
        output(colour, "", "BASE_COLOR")
        output(node("Constant", -300, 350, r=.9), "", "ROUGHNESS")
        output(node("ScalarParameter", -300, 450, parameter_name="Gloss", default_value=.5), "", "SPECULAR")
    if mode not in ("mod2x", "add"):
        output(sample, "A", "OPACITY")
    save(m)
    return m


def load_texture(folder, directory, key, info, update):
    modulate = info.get("blend") == "mod2x"
    destination = folder + ("/Factors" if modulate else "/Textures")
    path = destination + "/" + key
    if not update or modulate:
        run_import(directory / "textures" / (key + ".png"), destination)
    tex = assets.load_asset(path)
    if not isinstance(tex, u.Texture2D):
        raise RuntimeError(path)
    if not update or modulate:
        address = u.TextureAddress.TA_WRAP if info["wrap"] else u.TextureAddress.TA_CLAMP
        tex.set_editor_property("address_x", address)
        tex.set_editor_property("address_y", address)
        if modulate:
            tex.set_editor_property("srgb", False)
            tex.set_editor_property("compression_settings", u.TextureCompressionSettings.TC_BC7)
        save(tex)
    return tex


def import_map(directory, update):
    if not directory.name.endswith("Decals"):
        raise RuntimeError(f"Expected decal directory: {directory}")
    folder = "/Game/" + directory.name
    doc = json.loads((directory / "decals.json").read_text(encoding="utf-8"))
    ready = directory / "ready.json"
    if not update:
        ready.unlink(missing_ok=True)
        if assets.does_directory_exist(folder):
            assets.delete_directory(folder)
        meshes = {a.get_name(): a for a in run_import(directory / "Decals.glb", folder)
                  if isinstance(a, u.StaticMesh)}
        missing = sorted({p["mesh"] for p in doc["parts"]} - set(meshes))
        if missing:
            raise RuntimeError("Missing imported meshes: " + repr(missing))

    changed = 0
    parents, instances, textures = {}, {}, {}
    script = Path(__file__).read_bytes()
    for part in doc["parts"]:
        texture = part["texture"]
        info = doc["textures"][texture]
        mode = info.get("blend", "unlit" if part["unlit"] else "lit")
        key = (texture, tuple(part["tint"]), bool(part.get("late")))
        if key not in instances:
            name = "MI_%03d_%s" % (len(instances), texture[2:])
            # Count every legacy instance, including ones we leave untouched.
            instances[key] = None
            if update and "blend" not in info:
                continue
            path = folder + "/Look/" + name
            stamp = hashlib.sha256(script + json.dumps([key, info]).encode()
                                   + (directory / "textures" / (texture + ".png")).read_bytes()).hexdigest()
            if update:
                mi = assets.load_asset(path)
                if not isinstance(mi, u.MaterialInstanceConstant):
                    raise RuntimeError("Missing original instance " + path)
                if assets.get_metadata_tag(mi, "AshenDecalBlend") == stamp:
                    continue
            else:
                mi = tools.create_asset(name, folder + "/Look", u.MaterialInstanceConstant,
                                        u.MaterialInstanceConstantFactoryNew())
            if texture not in textures:
                textures[texture] = load_texture(folder, directory, texture, info, update)
            tex = textures[texture]
            if mode not in parents:
                parents[mode] = parent(folder, "M_Decal_" + mode, tex, mode)
            edit.set_material_instance_parent(mi, parents[mode])
            if not edit.set_material_instance_texture_parameter_value(mi, "Tex", tex):
                raise RuntimeError("Tex " + path)
            r, g, b = part["tint"]
            edit.set_material_instance_vector_parameter_value(mi, "Tint", u.LinearColor(r, g, b, 1))
            if mode in ("add", "add_alpha"):
                gain = .6 if part["unlit"] else .2
                edit.set_material_instance_scalar_parameter_value(mi, "Gain", gain)
            if part.get("late") and mode == "lit":
                edit.set_material_instance_scalar_parameter_value(mi, "Gloss", 0.0)
            if "blend" in info:
                assets.set_metadata_tag(mi, "AshenDecalBlend", stamp)
            edit.update_material_instance(mi)
            save(mi)
            changed += 1
            instances[key] = mi
            u.log("DecalBlend " + mode + " " + path)
        if not update:
            mesh = meshes[part["mesh"]]
            nanite = mesh.get_editor_property("nanite_settings")
            nanite.enabled = False
            mesh.set_editor_property("nanite_settings", nanite)
            mesh.set_material(0, instances[key])
            save(mesh)
    if not update:
        tmp = directory / "ready.json.tmp"
        tmp.write_text(json.dumps(dict(meshes=len(meshes), materials=len(instances), textures=len(textures))))
        tmp.replace(ready)
    return changed


try:
    if "RB_DECAL_UPDATE" in os.environ:
        total = 0
        for tag in os.environ["RB_DECAL_UPDATE"].split():
            total += import_map(base / (tag + "Decals"), True)
            u.SystemLibrary.collect_garbage()
        (Path(os.environ["RB_OUT"]) / "updated.txt").write_text(str(total))
    else:
        import_map(base, False)
except Exception:
    u.log_error(traceback.format_exc())
    raise
