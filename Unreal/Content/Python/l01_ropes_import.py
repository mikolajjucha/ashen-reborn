"""Import the three private mesh templates used by the L01 rope renderer."""
import os
from pathlib import Path

import unreal as u


base = Path(os.environ["RB_ROPES_BASE"])
tag = os.environ.get("RB_TAG", "L01")  # Tools/maps.py
ready = Path(os.environ["RB_OUT"]) / "ready"
tools = u.AssetToolsHelpers.get_asset_tools()
for name in ("ChainLink", "RopeTube", "CableTube"):
    task = u.AssetImportTask()
    task.filename = str(base / (name + ".glb"))
    task.destination_path = f"/Game/{tag}Ropes"
    task.automated = True
    task.replace_existing = True
    task.save = True
    tools.import_asset_tasks([task])
    expected = f"/Game/{tag}Ropes/{name}/StaticMeshes/{name}.{name}"
    asset = u.EditorAssetLibrary.load_asset(expected)
    if not isinstance(asset, u.StaticMesh) or not asset.get_material(0):
        raise RuntimeError(f"Invalid rope import {expected}")
    folder = f"/Game/{tag}Ropes/{name}"
    material_folder = f"{folder}/Materials"
    material_name = f"M_{name}_Surface"
    material = u.EditorAssetLibrary.load_asset(f"{material_folder}/{material_name}")
    if material is None:
        material = tools.create_asset(material_name, material_folder, u.Material, u.MaterialFactoryNew())
    edit = u.MaterialEditingLibrary
    edit.delete_all_material_expressions(material)
    for suffix, prop, sampler in (
        ("D", u.MaterialProperty.MP_BASE_COLOR, u.MaterialSamplerType.SAMPLERTYPE_COLOR),
        ("N", u.MaterialProperty.MP_NORMAL, u.MaterialSamplerType.SAMPLERTYPE_NORMAL),
    ):
        texture = u.EditorAssetLibrary.load_asset(f"{folder}/Textures/{name}_{suffix}")
        if texture is None:
            if suffix == "D":
                raise RuntimeError(f"No base texture for {expected}")
            continue
        if suffix == "N":
            texture.set_editor_property("compression_settings", u.TextureCompressionSettings.TC_NORMALMAP)
            texture.set_editor_property("srgb", False)
            u.EditorAssetLibrary.save_loaded_asset(texture, False)
        node = edit.create_material_expression(material, u.MaterialExpressionTextureSample)
        node.set_editor_property("texture", texture)
        node.set_editor_property("sampler_type", sampler)
        edit.connect_material_property(node, "RGB", prop)
    for value, prop in (
        (0.82 if name == "ChainLink" else 0.0, u.MaterialProperty.MP_METALLIC),
        (0.9 if name == "ChainLink" else 0.81, u.MaterialProperty.MP_ROUGHNESS),
    ):
        node = edit.create_material_expression(material, u.MaterialExpressionConstant)
        node.set_editor_property("r", value)
        edit.connect_material_property(node, "", prop)
    material.set_editor_property("used_with_instanced_static_meshes", True)
    if not u.AshenMaterialLibrary.ensure_nanite_usage(material):
        raise RuntimeError(f"Cannot enable Nanite usage for {expected}")
    asset.set_material(0, material)
    for obj in (material, asset):
        if not u.EditorAssetLibrary.save_loaded_asset(obj, False):
            raise RuntimeError(f"Cannot save material or mesh for {expected}")
    u.log(f"{tag}Ropes {expected} bounds={asset.get_bounding_box()}")
ready.write_text("ok\n")
