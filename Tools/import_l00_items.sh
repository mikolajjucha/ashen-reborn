#!/usr/bin/env bash
# Export the L00 item_crate pieces and contents from the marked RB_HOST copy and import
# them into /Game/L00Items. The caller holds Runs/ue.lock, or this script
# takes it itself (the lock is never inherited by the editor processes).
set -euo pipefail
cd -P "$(dirname "$0")/.."
root=$PWD
if [[ ${RB_UE_LOCKED:-0} != 1 ]]; then
  mkdir -p Runs
  exec env RB_UE_LOCKED=1 flock -n -o -E 3 Runs/ue.lock bash "$root/Tools/import_l00_items.sh"
fi
source .local.sh
export RB_HOST RB_PBR
export PYTHONPATH="$root/Tools${PYTHONPATH:+:$PYTHONPATH}"
run_dir=$root/Runs/l00-items-$(date +%Y%m%d-%H%M%S)-$$
mkdir -p "$run_dir"
export RB_OUT="$run_dir"
export RB_BASE="$root/Private/L00Items"
rm -f "$RB_BASE/ready.json"
if ! python3 Tools/l00_items.py >"$run_dir/export.log" 2>&1; then
  echo "error=export log=$run_dir/export.log"
  exit 4
fi
export HOME="${RB_HOME:-$root/Private/home}"
mkdir -p "$HOME"
export XDG_CONFIG_HOME="$HOME/.config" XDG_CACHE_HOME="$HOME/.cache" XDG_DATA_HOME="$HOME/.local/share"
export DOTNET_CLI_TELEMETRY_OPTOUT=1
# A reimport over old assets keeps their materials and slots (masks stay
# opaque), so this generated folder is rebuilt from nothing every time.
if [[ -d Unreal/Content/L00Items ]]; then mv Unreal/Content/L00Items "$run_dir/old"; fi
if ! "$UE_ROOT/Engine/Binaries/Linux/UnrealEditor" "$root/Unreal/Ashen02.uproject" \
    -nosplash -nop4 -NoSound -NoAnalytics -NoLiveCoding -NoAutoLoadPackages -NoCrashDialog \
    -unattended -stdout -FullStdOutLogOutput -NoSaveConfig -DisablePlugins=AndroidFileServer \
    -nullrhi \
    "-abslog=$run_dir/engine.log" \
    -ini:EditorPerProjectUserSettings:[/Script/ModelContextProtocol.ModelContextProtocolSettings]:bAutoStartServer=False \
    "-ExecutePythonScript=$root/Unreal/Content/Python/l00_items_import.py" \
    >"$run_dir/output.log" 2>&1 || [[ ! -s $RB_BASE/ready.json ]]; then
  if [[ -d Unreal/Content/L00Items ]]; then mv Unreal/Content/L00Items "$run_dir/failed"; fi
  if [[ -d $run_dir/old ]]; then mv "$run_dir/old" Unreal/Content/L00Items; fi
  echo "error=import log=$run_dir/output.log"
  exit 5
fi
echo "L00Items gotowe: $(cat "$RB_BASE/ready.json")"
