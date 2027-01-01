"""Export the frame of the game's own book for the list of objectives (O).

python3 Tools/goals_export.py writes Private/Hud/ui_book.png (713x990). Game data:
it stays local. Without it AshenInventory.h draws a plain gold frame.
"""
from pathlib import Path

import ui_export

out = Path(__file__).resolve().parents[1] / "Private/Hud/ui_book.png"
ui_export.cut(ui_export.rects("textures")["book"]).save(out)
print(out)
