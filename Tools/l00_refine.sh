#!/usr/bin/env bash
# Tools/l00_refine.sh route [--spacing 13]
set -euo pipefail
cd -P "$(dirname "$0")/.."
root=$PWD
source .local.sh
export RB_HOST
export ASHEN_PROJECT="${ASHEN_PROJECT:-$root/Unreal/Ashen02.uproject}"
export RB_BASE="$root/Private"
export RB_OUT="$root/Runs/look-20261231/geometria/import-$(date +%Y%m%d-%H%M%S)-$$"
mkdir -p "$RB_OUT" "$RB_BASE/L00Refine"
# Keep the selected GLBs and selection.json together while queued for UE.
exec 9>"$RB_BASE/L00Refine/export.lock"
flock -w 900 9
if [[ ${RB_REFINE_IMPORT_ONLY:-0} != 1 ]]; then
    python3 -B Tools/l00_refine.py "$@" | tee "$RB_OUT/export.log"
fi
# ue.lock belongs to the main project (game, build); copies use agents.lock.
if [[ $(realpath "$ASHEN_PROJECT") == "$root/Unreal/Ashen02.uproject" ]];then lock=Runs/ue.lock;else lock=Runs/agents.lock;fi
exec 8>"$lock"
flock -w 900 8
if pgrep -x mm.exe || pgrep UnrealEditor || pgrep -f 'ashen (l00|play-game|play-render)|Bridge/(play|game).sh'; then
    echo 'UE lub Source działa. Odłożono import.' >&2
    exit 3
fi
export HOME="${RB_HOME:-$root/Private/home}"
export XDG_CONFIG_HOME=$HOME/.config XDG_CACHE_HOME=$HOME/.cache XDG_DATA_HOME=$HOME/.local/share
echo "Import: $RB_OUT/output.log"
"$UE_ROOT/Engine/Binaries/Linux/UnrealEditor" "$ASHEN_PROJECT" \
    -nosplash -nop4 -NoSound -NoAnalytics -NoLiveCoding -NoAutoLoadPackages -NoCrashDialog \
    -unattended -stdout -FullStdOutLogOutput -NoSaveConfig -nullrhi \
    "-abslog=$RB_OUT/engine.log" \
    "-ini:EditorPerProjectUserSettings:[/Script/ModelContextProtocol.ModelContextProtocolSettings]:bAutoStartServer=False" \
    "-ExecutePythonScript=$root/Unreal/Content/Python/l00_refine_import.py" \
    >"$RB_OUT/output.log" 2>&1
[[ -s $RB_OUT/ready.json ]]
