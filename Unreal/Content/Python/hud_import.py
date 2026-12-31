"""Import the exported HUD panel textures into /Game/Hud. No scene reimport."""
import json
import os
from pathlib import Path
import unreal as u

src = Path(os.environ["RB_PRIVATE"]) / "Hud"
manifest = json.loads((src / "hud.json").read_text())
folder = "/Game/Hud"
assets = u.EditorAssetLibrary
tools = u.AssetToolsHelpers.get_asset_tools()

for stem, row in sorted(manifest.items()):
    task = u.AssetImportTask()
    for k, v in dict(filename=str(src / row["file"]), destination_path=folder,
                     destination_name="T_" + stem, automated=True,
                     replace_existing=True, save=True).items():
        task.set_editor_property(k, v)
    tools.import_asset_tasks([task])
    tex = assets.load_asset(folder + "/T_" + stem)
    if tex is None:
        raise RuntimeError("HUD texture import failed: " + stem)
    tex.set_editor_property("srgb", True)
    assets.save_loaded_asset(tex, False)
    print("HUD imported", tex.get_path_name(), tex.get_editor_property("srgb"))

(Path(os.environ["RB_OUT"]) / "ready").touch()
