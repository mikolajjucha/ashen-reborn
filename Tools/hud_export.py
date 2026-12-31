"""Export the original HUD panel textures. Run via bash Tools/hud_export.sh.

Uses Tools/mesh.py (VMT/VTF lookup in the game archives) so the UE HUD can
borrow the game's own panel art. Writes PNGs to Private/Hud; the matching
UE import is Unreal/Content/Python/hud_import.py. Missing textures are
reported and skipped: the C++ HUD falls back to a plain dark panel.
"""
import json
import os
from pathlib import Path

host = Path(os.environ["RB_HOST"])
if not (host / ".ashen-l00-sandbox").is_file():
    raise RuntimeError("Missing RB_HOST sandbox marker")
import mesh

# name -> asset stem in /Game/Hud (T_<stem>). almost_dead backs the hurt
# flash, adrenaline is the game's own stamina/adrenaline overlay, and the
# gui atlas documents the original bar art (the bars themselves are drawn
# with tinted brushes, as in Source). hud/hint_bg is not used: its VMT
# resolves to the title logo, not a panel.
WANTED = {
    "hud/fullscreen_almost_dead": "almost_dead",
    "hud/fullscreen_adrenaline": "adrenaline",
    "hud/gui_800_600": "gui",
}

out = Path("Private/Hud")
out.mkdir(parents=True, exist_ok=True)
manifest = {}
for material, stem in WANTED.items():
    pair = mesh.vmt_pair(material)
    if pair is None:
        print("HUD texture missing:", material, mesh.problem(material) or "")
        continue
    image = pair[0].convert("RGBA")
    target = out / ("T_" + stem + ".png")
    image.save(target)
    manifest[stem] = dict(material=material, file=target.name,
                          size=list(image.size))
    print("HUD texture", material, image.size, "->", target)
(out / "hud.json").write_text(json.dumps(manifest, indent=2))
if "almost_dead" not in manifest:
    raise RuntimeError("hud/fullscreen_almost_dead not exported; HUD keeps its colour flash")
print("HUD export done:", sorted(manifest))
