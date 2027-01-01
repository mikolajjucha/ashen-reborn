"""Material rows of SurfaceLook for the ground of the given maps (Tools/new_ground.sh)."""
import json
import sys
from pathlib import Path

import map_look_mats_surface as look
from joint_campaign import PRIVATE, read

shared, looks = read(PRIVATE / 'SharedMeta/materials.json')['assets'], read(PRIVATE / 'SharedMeta/look.json')
plan = {}
for name in sys.argv[2:]:
    level = next(l for l in look.LEVELS if l.name.lower() == name.lower())
    spec = read(PRIVATE / 'NewGround' / level.tag / 'spec.json')
    rows = look.prepare(level, shared, looks)
    plan[level.tag] = {key: next(rows[k] for k in (level.tag + '_Relief_' + key, level.tag + '_' + key, 'Shared_' + key) if k in rows)
                       for key in spec['materials']}
Path(sys.argv[1]).write_text(json.dumps(dict(rows=plan), indent=1))
print('plan', {k: len(v) for k, v in plan.items()})
