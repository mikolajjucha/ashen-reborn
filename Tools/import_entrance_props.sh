#!/usr/bin/env bash
set -euo pipefail
cd -P "$(dirname "$0")/.."
root=$PWD
if [[ ${RB_UE_LOCKED:-0} != 1 ]]; then
  mkdir -p Runs
  exec env RB_UE_LOCKED=1 flock -n -o -E 3 Runs/ue.lock bash "$root/Tools/import_entrance_props.sh"
fi
source .local.sh
export RB_HOST RB_PBR
export PYTHONPATH="$root/Tools${PYTHONPATH:+:$PYTHONPATH}"
python3 Tools/entrance_props.py

export RB_BASE="$root/Private/L00Entrance"
export HOME="${RB_HOME:-$root/Private/home}"
mkdir -p "$HOME"
export XDG_CONFIG_HOME="$HOME/.config" XDG_CACHE_HOME="$HOME/.cache" XDG_DATA_HOME="$HOME/.local/share"
export DOTNET_CLI_TELEMETRY_OPTOUT=1
log=$root/Runs/import_entrance_props-$(date +%Y%m%d-%H%M%S)-$$.log
"$UE_ROOT/Engine/Binaries/Linux/UnrealEditor" "$root/Unreal/Ashen02.uproject" \
    -nosplash -nop4 -NoSound -NoAnalytics -NoLiveCoding -NoAutoLoadPackages -NoCrashDialog \
    -unattended -stdout -FullStdOutLogOutput -NoSaveConfig -DisablePlugins=AndroidFileServer \
    -nullrhi \
    -ini:EditorPerProjectUserSettings:[/Script/ModelContextProtocol.ModelContextProtocolSettings]:bAutoStartServer=False \
    "-ExecutePythonScript=$root/Unreal/Content/Python/entrance_import.py" \
    >"$log" 2>&1
grep -q 'L00Entrance imported' "$log" || { echo "error=import log=$log"; exit 5; }
