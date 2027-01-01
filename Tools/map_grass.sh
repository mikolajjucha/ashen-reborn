#!/usr/bin/env bash
# Trawa (detail props) mapy: eksport z oznaczonej kopii RB_HOST i import do
# /Game/<tag>Grass. bash Tools/map_grass.sh [l01_a|l02_a ...]; bez gry.
# Takes Runs/ue.lock (a caller that holds it sets RB_UE_LOCKED=1).
set -euo pipefail
cd -P "$(dirname "$0")/.."
root=$PWD
maps=("${@:-l01_a l02_a}")
if [[ ${RB_UE_LOCKED:-0} != 1 ]]; then
  mkdir -p Runs
  exec env RB_UE_LOCKED=1 flock -n -o -E 3 Runs/ue.lock bash "$root/Tools/map_grass.sh" "$@"
fi
source .local.sh
export RB_HOST
export HOME="${RB_HOME:-$root/Private/home}"
export XDG_CONFIG_HOME="$HOME/.config" XDG_CACHE_HOME="$HOME/.cache" XDG_DATA_HOME="$HOME/.local/share"
export DOTNET_CLI_TELEMETRY_OPTOUT=1
mkdir -p "$HOME" Runs
for map in ${maps[@]}; do
  export RB_MAP=$map; RB_TAG=$(python3 Tools/maps.py); export RB_TAG
  run=$(mktemp -d "$root/Runs/grass-XXXXXXXX")
  export RB_OUT=$run
  python3 Tools/map_grass.py
  "$UE_ROOT/Engine/Binaries/Linux/UnrealEditor" "$root/Unreal/Ashen02.uproject" \
    -nosplash -nop4 -NoSound -NoAnalytics -NoLiveCoding -NoAutoLoadPackages -NoCrashDialog \
    -unattended -stdout -FullStdOutLogOutput -NoSaveConfig -DisablePlugins=AndroidFileServer -nullrhi \
    "-abslog=$run/engine.log" \
    -ini:EditorPerProjectUserSettings:[/Script/ModelContextProtocol.ModelContextProtocolSettings]:bAutoStartServer=False \
    "-ExecutePythonScript=$root/Tools/map_grass.ue.py" >"$run/output.log" 2>&1 || true
  [[ -s Private/${RB_TAG}Grass/ready ]] || { echo "error=import log=$run/output.log"; grep -m20 -E 'Error|error|Traceback|raise' "$run/output.log"; exit 5; }
  echo "${RB_TAG}Grass gotowe"
done
