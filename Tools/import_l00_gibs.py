"""Import the private L00 break fragment meshes and enable Nanite usage."""
import json
import os
import traceback
from pathlib import Path

import unreal as u

base = Path(os.environ["RB_BASE"]).resolve()
if Path(u.Paths.convert_relative_path_to_full(u.Paths.project_dir())).resolve() != Path(__file__).resolve().parents[1] / "Unreal":
    raise RuntimeError("wrong project")

try:
    ready = base / "ready.json"
    ready.unlink(missing_ok=True)
    doc = json.loads((base / "gibs.json").read_text(encoding="utf-8"))
    expected = {"/Game/L00Gibs/Gibs/StaticMeshes/{0}.{0}".format(name) for name in doc["models"]}
    task = u.AssetImportTask()
    task.filename = str(base / "Gibs.glb")
    task.destination_path = "/Game/L00Gibs"
    task.automated = True
    task.replace_existing = True
    task.save = True
    u.AssetToolsHelpers.get_asset_tools().import_asset_tasks([task])
    imported = {a.get_path_name() for a in task.get_objects() if isinstance(a, u.StaticMesh)}
    missing = sorted(expected - imported)
    if missing:
        raise RuntimeError("Missing imported meshes: " + repr(missing[:5]))
    library = u.EditorAssetLibrary
    fixed = 0
    for path in library.list_assets("/Game/L00Gibs", recursive=True, include_folder=False):
        if "/Materials/" not in path:
            continue
        asset = library.load_asset(path)
        if isinstance(asset, (u.Material, u.MaterialInstanceConstant)):
            if not u.AshenMaterialLibrary.ensure_nanite_usage(asset):
                raise RuntimeError("Could not set Nanite usage: " + path)
            if not library.save_loaded_asset(asset, True):
                raise RuntimeError("Could not save material: " + path)
            fixed += 1
    if not fixed:
        raise RuntimeError("No materials imported")
    # Soft-edged dust spheres. A grazing view through the shell has zero opacity.
    dust = u.AssetToolsHelpers.get_asset_tools().create_asset(
        "Dust", "/Game/L00Gibs", u.Material, u.MaterialFactoryNew())
    dust.set_editor_property("blend_mode", u.BlendMode.BLEND_TRANSLUCENT)
    dust.set_editor_property("shading_model", u.MaterialShadingModel.MSM_UNLIT)
    ed = u.MaterialEditingLibrary
    def node(cls, x, y):
        return ed.create_material_expression(dust, cls, x, y)
    tint = node(u.MaterialExpressionConstant3Vector, -300, -200)
    tint.set_editor_property("constant", u.LinearColor(.24, .18, .12, 1))
    edge = node(u.MaterialExpressionFresnel, -700, 50)
    edge.set_editor_property("exponent", .55)
    inverse = node(u.MaterialExpressionOneMinus, -480, 50)
    alpha = node(u.MaterialExpressionMultiply, -250, 50)
    alpha.set_editor_property("const_b", .24)
    assert ed.connect_material_expressions(edge, "", inverse, "")
    assert ed.connect_material_expressions(inverse, "", alpha, "A")
    assert ed.connect_material_property(alpha, "", u.MaterialProperty.MP_OPACITY)
    assert ed.connect_material_property(tint, "", u.MaterialProperty.MP_EMISSIVE_COLOR)
    if not library.save_loaded_asset(dust, False):
        raise RuntimeError("Dust material")
    # Written last and atomically: the game reads it as "meshes are complete".
    tmp = base / "ready.json.tmp"
    tmp.write_text(json.dumps(dict(meshes=len(expected), materials=fixed)))
    tmp.replace(ready)
    u.log("L00Gibs imported meshes=%d materials=%d" % (len(expected), fixed))
except Exception:
    u.log_error(traceback.format_exc())
    raise
