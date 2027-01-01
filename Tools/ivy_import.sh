#!/usr/bin/env bash
# Bluszcz /Game/Ivy: atlas, materiał i siatki sektorów podanych map (tagi jak w Private: L01 L02 L03A).
#   python3 -I Tools/ivy.py --fetch && python3 Tools/ivy.py --atlas
#   RB_HOST=... python3 Tools/ivy.py l01_a l02_a l03_a
#   Runs/ue-slot.sh import bash Tools/ivy_import.sh L01 L02 L03A
# RB_IVY_ONLY=material: sam materiał.
set -euo pipefail
cd -P "$(dirname "$0")/.."
source .local.sh
[[ -s Private/Ivy/atlas.png ]] || { echo "error=najpierw Tools/ivy.py --fetch i --atlas"; exit 2; }
export RB_TAGS="$*"
export RB_OUT="${RB_OUT:-$PWD/Private/Ivy/import}"
mkdir -p "$RB_OUT"
rm -f "$RB_OUT/ready"
export HOME="${RB_HOME:-$PWD/Private/home}"
export XDG_CONFIG_HOME="$HOME/.config" XDG_CACHE_HOME="$HOME/.cache" XDG_DATA_HOME="$HOME/.local/share"
"$UE_ROOT/Engine/Binaries/Linux/UnrealEditor" "$PWD/Unreal/Ashen02.uproject" \
 -nosplash -nop4 -NoSound -NoAnalytics -NoLiveCoding -NoAutoLoadPackages -NoCrashDialog \
 -unattended -stdout -FullStdOutLogOutput -NoSaveConfig -nullrhi "-abslog=$RB_OUT/engine.log" \
 -ini:EditorPerProjectUserSettings:[/Script/ModelContextProtocol.ModelContextProtocolSettings]:bAutoStartServer=False \
 "-ExecutePythonScript=$PWD/Unreal/Content/Python/ivy_import.py" >"$RB_OUT/output.log" 2>&1 || true
[[ -f $RB_OUT/ready ]] || { echo "error=import log=$RB_OUT/output.log"; grep -a -i -m20 "error\|Traceback" "$RB_OUT/output.log"; exit 5; }
echo "Bluszcz gotowy"
