#!/usr/bin/env bash
# Export the overlays and infodecals of L01_A from the marked RB_HOST copy and import
# them into /Game/${RB_TAG}Decals of this tree.
# Takes Runs/ue.lock (a caller that holds it sets RB_UE_LOCKED=1). No game launch.
set -euo pipefail
cd -P "$(dirname "$0")/.."
export RB_MAP=${1:-${RB_MAP:-l01_a}}; RB_TAG=$(python3 Tools/maps.py); export RB_TAG
root=$PWD
if [[ ${RB_UE_LOCKED:-0} != 1 ]]; then
  mkdir -p Runs
  exec env RB_UE_LOCKED=1 flock -n -o -E 3 Runs/ue.lock bash "$root/Tools/l01_decals.sh"
fi
source .local.sh
export RB_HOST RB_PBR
export PYTHONPATH="$root/Tools"
run_dir=$root/Runs/l01-decals-$(date +%Y%m%d-%H%M%S)-$$
mkdir -p "$run_dir"
export RB_OUT="$run_dir" RB_BASE="$root/Private/${RB_TAG}Decals"
rm -f "$RB_BASE/ready.json"
python3 Tools/l01_decals.py >"$run_dir/export.log" 2>&1 || { echo "error=export log=$run_dir/export.log"; exit 4; }
export HOME="${RB_HOME:-$root/Private/home}"
mkdir -p "$HOME"
export XDG_CONFIG_HOME="$HOME/.config" XDG_CACHE_HOME="$HOME/.cache" XDG_DATA_HOME="$HOME/.local/share"
export DOTNET_CLI_TELEMETRY_OPTOUT=1
rm -rf -- "$root/Unreal/Content/${RB_TAG}Decals"
if ! "$UE_ROOT/Engine/Binaries/Linux/UnrealEditor" "$root/Unreal/Ashen02.uproject" \
    -nosplash -nop4 -NoSound -NoAnalytics -NoLiveCoding -NoAutoLoadPackages -NoCrashDialog \
    -unattended -stdout -FullStdOutLogOutput -NoSaveConfig -DisablePlugins=AndroidFileServer -nullrhi \
    "-abslog=$run_dir/engine.log" \
    -ini:EditorPerProjectUserSettings:[/Script/ModelContextProtocol.ModelContextProtocolSettings]:bAutoStartServer=False \
    "-ExecutePythonScript=$root/Unreal/Content/Python/l01_decals_import.py" \
    >"$run_dir/output.log" 2>&1 || [[ ! -s $RB_BASE/ready.json ]]; then
  echo "error=import log=$run_dir/output.log"; exit 5
fi
echo "${RB_TAG}Decals gotowe: $(cat "$RB_BASE/ready.json")"
