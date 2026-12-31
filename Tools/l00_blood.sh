#!/usr/bin/env bash
# Import the exported L00 blood, spark and dust textures/materials from nothing.
# A reimport over old assets keeps their first settings, as in
# Tools/import_l00_props.sh.
set -euo pipefail
cd -P "$(dirname "$0")/.."
root=$PWD
if [[ ${RB_UE_LOCKED:-0} != 1 ]]; then
  mkdir -p Runs
  exec env RB_UE_LOCKED=1 flock -n -o -E 3 Runs/ue.lock bash "$root/Tools/l00_blood.sh"
fi
source .local.sh
[[ -s Private/L00Blood/blood.json ]] || { echo "error=missing Private/L00Blood/blood.json (run Tools/l00_blood.py)"; exit 4; }
[[ -s Private/L00Blood/textures/splat_mask.png ]] || python3 Tools/l00_blood.py --splats
run_dir=$root/Runs/l00-blood-$(date +%Y%m%d-%H%M%S)-$$
mkdir -p "$run_dir/old"
export RB_OUT="$run_dir" RB_PRIVATE="$root/Private"
export HOME="${RB_HOME:-$root/Private/home}"
mkdir -p "$HOME"
export XDG_CONFIG_HOME="$HOME/.config" XDG_CACHE_HOME="$HOME/.cache" XDG_DATA_HOME="$HOME/.local/share"
rm -f -- Private/L00Blood/import.ready
if [[ -d Unreal/Content/L00Blood ]]; then mv -- Unreal/Content/L00Blood "$run_dir/old/"; fi
if ! "$UE_ROOT/Engine/Binaries/Linux/UnrealEditor" "$root/Unreal/Ashen02.uproject" \
    -nosplash -nop4 -NoSound -NoAnalytics -NoLiveCoding -NoAutoLoadPackages -NoCrashDialog \
    -unattended -stdout -FullStdOutLogOutput -NoSaveConfig -DisablePlugins=AndroidFileServer \
    -nullrhi "-abslog=$run_dir/engine.log" \
    -ini:EditorPerProjectUserSettings:[/Script/ModelContextProtocol.ModelContextProtocolSettings]:bAutoStartServer=False \
    "-ExecutePythonScript=$root/Tools/l00_blood.py" \
    >"$run_dir/output.log" 2>&1 || [[ ! -s Private/L00Blood/import.ready ]]; then
  rm -rf -- Unreal/Content/L00Blood
  if [[ -d $run_dir/old/L00Blood ]]; then mv -- "$run_dir/old/L00Blood" Unreal/Content/; fi
  echo "error=import (old assets restored) log=$run_dir/output.log"
  exit 5
fi
echo "L00Blood gotowe • $run_dir"
