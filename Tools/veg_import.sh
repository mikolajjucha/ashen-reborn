#!/usr/bin/env bash
# Roślinność /Game/Veg (wspólna dla wszystkich map, tylko części CC0, bez danych gry):
#   python3 -I Tools/veg_fetch.py && python3 -I Tools/veg_meshes.py && python3 -I Tools/veg_wood.py
#   Runs/ue-slot.sh import bash Tools/veg_import.sh
# Dane map: RB_HOST=... python3 Tools/veg.py <mapa>|all (zapisuje Private/<Tag>Veg).
set -euo pipefail
cd -P "$(dirname "$0")/.."
source .local.sh
[[ -s Private/Veg/meshes.json && -s Private/Veg/wood.json ]] || { echo "error=najpierw Tools/veg_fetch.py i Tools/veg_meshes.py"; exit 2; }
export RB_OUT="${RB_OUT:-$PWD/Private/Veg/import}"
mkdir -p "$RB_OUT"
rm -f "$RB_OUT/ready"
export HOME="${RB_HOME:-$PWD/Private/home}"
export XDG_CONFIG_HOME="$HOME/.config" XDG_CACHE_HOME="$HOME/.cache" XDG_DATA_HOME="$HOME/.local/share"
"$UE_ROOT/Engine/Binaries/Linux/UnrealEditor" "$PWD/Unreal/Ashen02.uproject" \
 -nosplash -nop4 -NoSound -NoAnalytics -NoLiveCoding -NoAutoLoadPackages -NoCrashDialog \
 -unattended -stdout -FullStdOutLogOutput -NoSaveConfig -nullrhi "-abslog=$RB_OUT/engine.log" \
 -ini:EditorPerProjectUserSettings:[/Script/ModelContextProtocol.ModelContextProtocolSettings]:bAutoStartServer=False \
 "-ExecutePythonScript=$PWD/Unreal/Content/Python/veg_import.py" >"$RB_OUT/output.log" 2>&1 || true
[[ -f $RB_OUT/ready ]] || { echo "error=import log=$RB_OUT/output.log"; grep -a -i -m20 "error\|Traceback" "$RB_OUT/output.log"; exit 5; }
echo "Veg gotowe"
