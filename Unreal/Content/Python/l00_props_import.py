"""Rebuild the small L00 prop groups (planks, crate, chest) in one editor run."""
import os
import runpy
from pathlib import Path

import unreal as u

here = Path(__file__).resolve().parent
private = Path(os.environ["RB_PRIVATE"]).resolve()
done = private / "l00-props.ready"
done.unlink(missing_ok=True)
for group, script in (("L00Planks", "planks_import.py"),
                      ("L00Tunnel", "tunnel_props_import.py"),
                      ("L00Chest", "chest_props_import.py")):
    os.environ["RB_BASE"] = str(private / group)
    runpy.run_path(str(here / script), run_name="__main__")
done.write_text("ok\n")
u.log("L00Props rebuilt")
