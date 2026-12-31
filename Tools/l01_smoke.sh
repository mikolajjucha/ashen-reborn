#!/usr/bin/env bash
# Import the exported L00 smokestack textures/materials from nothing.
# A reimport over old assets keeps their first settings, as in
# Tools/import_l00_props.sh.
set -euo pipefail
cd -P "$(dirname "$0")/.."
root=$PWD
if [[ ${RB_UE_LOCKED:-0} != 1 ]]; then
  mkdir -p Runs
  exec env RB_UE_LOCKED=1 flock -n -o -E 3 Runs/ue.lock bash "$root/Tools/l01_smoke.sh"
fi
source .local.sh
[[ -s Private/L01Smoke/smoke.json ]] || { echo "error=missing Private/L01Smoke/smoke.json (run Tools/l01_smoke.py)"; exit 4; }
run_dir=$root/Runs/l01-smoke-$(date +%Y%m%d-%H%M%S)-$$
mkdir -p "$run_dir/old"
export RB_OUT="$run_dir" RB_PRIVATE="$root/Private"
export HOME="${RB_HOME:-$root/Private/home}"
mkdir -p "$HOME"
export XDG_CONFIG_HOME="$HOME/.config" XDG_CACHE_HOME="$HOME/.cache" XDG_DATA_HOME="$HOME/.local/share"
rm -f -- Private/L01Smoke/import.ready
if [[ -d Unreal/Content/L01Smoke ]]; then mv -- Unreal/Content/L01Smoke "$run_dir/old/"; fi
if ! "$UE_ROOT/Engine/Binaries/Linux/UnrealEditor" "$root/Unreal/Ashen02.uproject" \
    -nosplash -nop4 -NoSound -NoAnalytics -NoLiveCoding -NoAutoLoadPackages -NoCrashDialog \
    -unattended -stdout -FullStdOutLogOutput -NoSaveConfig -DisablePlugins=AndroidFileServer \
    -nullrhi "-abslog=$run_dir/engine.log" \
    -ini:EditorPerProjectUserSettings:[/Script/ModelContextProtocol.ModelContextProtocolSettings]:bAutoStartServer=False \
    "-ExecutePythonScript=$root/Unreal/Content/Python/l01_smoke_import.py" \
    >"$run_dir/output.log" 2>&1 || [[ ! -s Private/L01Smoke/import.ready ]]; then
  rm -rf -- Unreal/Content/L01Smoke
  if [[ -d $run_dir/old/L01Smoke ]]; then mv -- "$run_dir/old/L01Smoke" Unreal/Content/; fi
  echo "error=import (old assets restored) log=$run_dir/output.log"
  exit 5
fi
echo "L01Smoke gotowe • $run_dir"
