#!/usr/bin/env bash
# Import the exported L00 planks, tunnel crate and chest GLBs from nothing.
# A reimport over old assets keeps their first textures and materials.
set -euo pipefail
cd -P "$(dirname "$0")/.."
root=$PWD
if [[ ${RB_UE_LOCKED:-0} != 1 ]]; then
  mkdir -p Runs
  exec env RB_UE_LOCKED=1 flock -n -o -E 3 Runs/ue.lock bash "$root/Tools/import_l00_props.sh"
fi
source .local.sh
for f in L00Planks/assets/Planks.glb L00Planks/planks.json L00Tunnel/TunnelCrate.glb \
    L00Tunnel/tunnel.json L00Chest/ChestLid.glb L00Chest/ChestSword.glb L00Chest/chest.json; do
  [[ -s Private/$f ]] || { echo "error=missing Private/$f"; exit 4; }
done
run_dir=$root/Runs/l00-props-$(date +%Y%m%d-%H%M%S)-$$
mkdir -p "$run_dir/old"
export RB_OUT="$run_dir" RB_PRIVATE="$root/Private"
export HOME="${RB_HOME:-$root/Private/home}"
mkdir -p "$HOME"
export XDG_CONFIG_HOME="$HOME/.config" XDG_CACHE_HOME="$HOME/.cache" XDG_DATA_HOME="$HOME/.local/share"
rm -f -- Private/l00-props.ready
for g in L00Planks L00Tunnel L00Chest; do
  if [[ -d Unreal/Content/$g ]]; then mv -- "Unreal/Content/$g" "$run_dir/old/"; fi
done
if ! "$UE_ROOT/Engine/Binaries/Linux/UnrealEditor" "$root/Unreal/Ashen02.uproject" \
    -nosplash -nop4 -NoSound -NoAnalytics -NoLiveCoding -NoAutoLoadPackages -NoCrashDialog \
    -unattended -stdout -FullStdOutLogOutput -NoSaveConfig -DisablePlugins=AndroidFileServer \
    -nullrhi "-abslog=$run_dir/engine.log" \
    -ini:EditorPerProjectUserSettings:[/Script/ModelContextProtocol.ModelContextProtocolSettings]:bAutoStartServer=False \
    "-ExecutePythonScript=$root/Unreal/Content/Python/l00_props_import.py" \
    >"$run_dir/output.log" 2>&1 || [[ ! -s Private/l00-props.ready ]]; then
  for g in L00Planks L00Tunnel L00Chest; do
    rm -rf -- "Unreal/Content/$g"
    if [[ -d $run_dir/old/$g ]]; then mv -- "$run_dir/old/$g" Unreal/Content/; fi
  done
  echo "error=import (old assets restored) log=$run_dir/output.log"
  exit 5
fi
echo "L00Props gotowe • $run_dir"
