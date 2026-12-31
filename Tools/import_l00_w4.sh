#!/usr/bin/env bash
# Export the L00 break parts and weapon marks from the marked RB_HOST copy and import
# them into /Game/L00Shards and /Game/L00Impacts. The caller holds Runs/ue.lock, or this script
# takes it itself (the lock is never inherited by the editor processes).
set -euo pipefail
cd -P "$(dirname "$0")/.."
root=$PWD
if [[ ${RB_UE_LOCKED:-0} != 1 ]]; then
  mkdir -p Runs
  exec env RB_UE_LOCKED=1 flock -n -o -E 3 Runs/ue.lock bash "$root/Tools/import_l00_w4.sh"
fi
source .local.sh
export RB_HOST RB_PBR
export PYTHONPATH="$root/Tools${PYTHONPATH:+:$PYTHONPATH}"
run_dir=$root/Runs/l00-w4-$(date +%Y%m%d-%H%M%S)-$$
mkdir -p "$run_dir"
export RB_OUT="$run_dir"
for script in l00_shards l00_impacts; do
  if ! python3 Tools/$script.py >"$run_dir/$script.log" 2>&1; then
    echo "error=export log=$run_dir/$script.log"
    exit 4
  fi
done
export HOME="${RB_HOME:-$root/Private/home}"
mkdir -p "$HOME"
export XDG_CONFIG_HOME="$HOME/.config" XDG_CACHE_HOME="$HOME/.cache" XDG_DATA_HOME="$HOME/.local/share"
export DOTNET_CLI_TELEMETRY_OPTOUT=1
# Generated folders are rebuilt from nothing every time.
for d in L00Shards L00Impacts; do
  rm -f "$root/Private/$d/ready.json"
  if [[ -d Unreal/Content/$d ]]; then mv Unreal/Content/$d "$run_dir/old-$d"; fi
done
if ! "$UE_ROOT/Engine/Binaries/Linux/UnrealEditor" "$root/Unreal/Ashen02.uproject" \
    -nosplash -nop4 -NoSound -NoAnalytics -NoLiveCoding -NoAutoLoadPackages -NoCrashDialog \
    -unattended -stdout -FullStdOutLogOutput -NoSaveConfig -DisablePlugins=AndroidFileServer \
    -nullrhi \
    "-abslog=$run_dir/engine.log" \
    -ini:EditorPerProjectUserSettings:[/Script/ModelContextProtocol.ModelContextProtocolSettings]:bAutoStartServer=False \
    "-ExecutePythonScript=$root/Unreal/Content/Python/l00_w4_import.py" \
    >"$run_dir/output.log" 2>&1 || [[ ! -s $root/Private/L00Shards/ready.json || ! -s $root/Private/L00Impacts/ready.json ]]; then
  for d in L00Shards L00Impacts; do
    rm -f "$root/Private/$d/ready.json"
    if [[ -d Unreal/Content/$d ]]; then mv Unreal/Content/$d "$run_dir/failed-$d"; fi
    if [[ -d $run_dir/old-$d ]]; then mv "$run_dir/old-$d" Unreal/Content/$d; fi
  done
  echo "error=import log=$run_dir/output.log"
  exit 5
fi
echo "L00Shards i L00Impacts gotowe"
