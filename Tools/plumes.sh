#!/usr/bin/env bash
# Shared particle materials. Run through Runs/ue-slot.sh import.
set -euo pipefail
cd -P "$(dirname "$0")/.."
root=$PWD
if [[ ${RB_UE_LOCKED:-0} != 1 ]]; then
  mkdir -p Runs
  exec env RB_UE_LOCKED=1 flock -w 900 -o -E 3 Runs/ue.lock bash "$root/Tools/plumes.sh"
fi
source .local.sh
run_dir=$root/Runs/plumes-$(date +%Y%m%d-%H%M%S)-$$
mkdir -p "$run_dir"
export RB_OUT="$run_dir"
export HOME="${RB_PLUME_HOME:-${RB_HOME:-$root/Private/home}}"
mkdir -p "$HOME"
export XDG_CONFIG_HOME="$HOME/.config" XDG_CACHE_HOME="$HOME/.cache" XDG_DATA_HOME="$HOME/.local/share"
export DOTNET_CLI_TELEMETRY_OPTOUT=1
if ! "$UE_ROOT/Engine/Binaries/Linux/UnrealEditor" "$root/Unreal/Ashen02.uproject" \
    -nosplash -nop4 -NoSound -NoAnalytics -NoLiveCoding -NoAutoLoadPackages -NoCrashDialog \
    -unattended -stdout -FullStdOutLogOutput -NoSaveConfig -DisablePlugins=AndroidFileServer \
    -nullrhi \
    "-abslog=$run_dir/engine.log" \
    "-ExecutePythonScript=$root/Tools/plumes.ue.py" \
    >"$run_dir/output.log" 2>&1 || ! grep -q 'PLUMES ready' "$run_dir/output.log"; then
  echo "error=import log=$run_dir/output.log"
  exit 5
fi
echo "Plumes gotowe log=$run_dir"
