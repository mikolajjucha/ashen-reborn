#!/usr/bin/env bash
# Materialy snopow swiatla /Game/Beams (wspolne dla wszystkich map, bez danych gry):
#   Runs/ue-slot.sh import bash Tools/beams_import.sh
# Dane map: python3 -I Tools/beams.py all (zapisuje Private/<Tag>Beams/beams.json).
set -euo pipefail
cd -P "$(dirname "$0")/.."
source .local.sh
export RB_OUT="${RB_OUT:-$PWD/Private/BeamsImport}"
mkdir -p "$RB_OUT"
rm -f "$RB_OUT/ready"
export HOME="${RB_HOME:-$PWD/Private/home}"
export XDG_CONFIG_HOME="$HOME/.config" XDG_CACHE_HOME="$HOME/.cache" XDG_DATA_HOME="$HOME/.local/share"
"$UE_ROOT/Engine/Binaries/Linux/UnrealEditor" "$PWD/Unreal/Ashen02.uproject" \
 -nosplash -nop4 -NoSound -NoAnalytics -NoLiveCoding -NoAutoLoadPackages -NoCrashDialog \
 -unattended -stdout -FullStdOutLogOutput -NoSaveConfig -nullrhi "-abslog=$RB_OUT/engine.log" \
 -ini:EditorPerProjectUserSettings:[/Script/ModelContextProtocol.ModelContextProtocolSettings]:bAutoStartServer=False \
 "-ExecutePythonScript=$PWD/Unreal/Content/Python/beams_import.py" >"$RB_OUT/output.log" 2>&1 || true
[[ -f $RB_OUT/ready ]] || { echo "error=import log=$RB_OUT/output.log"; grep -a -i -m20 "error\|Traceback" "$RB_OUT/output.log"; exit 5; }
echo "Beams gotowe"
