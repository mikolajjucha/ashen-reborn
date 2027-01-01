"""RIG1 files of the map's prop_ragdoll bodies: Private/<TAG>Rig (rig_export.py --corpses)."""
import sys

import rig_export

sys.argv = [sys.argv[0], "--corpses"]
sys.exit(rig_export.main())
