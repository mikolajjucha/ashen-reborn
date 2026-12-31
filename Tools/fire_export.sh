#!/usr/bin/env bash
# Export the fires from the marked RB_HOST maps to Private/Fire and import the
# flipbooks into /Game/Fire from nothing (a reimport over old assets keeps
# their first settings, as in Tools/l00_smoke.sh).
set -euo pipefail
cd -P "$(dirname "$0")/.."
root=$PWD
if [[ ${RB_UE_LOCKED:-0} != 1 ]]; then
  mkdir -p Runs
  exec env RB_UE_LOCKED=1 flock -w 900 -o -E 3 Runs/ue.lock bash "$root/Tools/fire_export.sh"
fi
source .local.sh
export RB_HOST RB_PBR
python3 Tools/fire_export.py
run_dir=$root/Runs/fire-$(date +%Y%m%d-%H%M%S)-$$
mkdir -p "$run_dir/old"
export RB_OUT="$run_dir" RB_PRIVATE="$root/Private"
export HOME="${RB_HOME:-$root/Private/home}"
mkdir -p "$HOME"
export XDG_CONFIG_HOME="$HOME/.config" XDG_CACHE_HOME="$HOME/.cache" XDG_DATA_HOME="$HOME/.local/share"
rm -f -- Private/Fire/import.ready
if [[ -d Unreal/Content/Fire ]]; then mv -- Unreal/Content/Fire "$run_dir/old/"; fi
if ! "$UE_ROOT/Engine/Binaries/Linux/UnrealEditor" "$root/Unreal/Ashen02.uproject" \
    -nosplash -nop4 -NoSound -NoAnalytics -NoLiveCoding -NoAutoLoadPackages -NoCrashDialog \
    -unattended -stdout -FullStdOutLogOutput -NoSaveConfig -DisablePlugins=AndroidFileServer \
    -nullrhi "-abslog=$run_dir/engine.log" \
    -ini:EditorPerProjectUserSettings:[/Script/ModelContextProtocol.ModelContextProtocolSettings]:bAutoStartServer=False \
    "-ExecutePythonScript=$root/Unreal/Content/Python/fire_import.py" \
    >"$run_dir/output.log" 2>&1 || [[ ! -s Private/Fire/import.ready ]]; then
  rm -rf -- Unreal/Content/Fire
  if [[ -d $run_dir/old/Fire ]]; then mv -- "$run_dir/old/Fire" Unreal/Content/; fi
  echo "error=import (old assets restored) log=$run_dir/output.log"
  exit 5
fi
echo "Fire gotowe • $run_dir"
