#!/usr/bin/env bash
# One-shot local L00 combat clip pipeline: export GLB from the marked
# RB_HOST copy, then import it into /Game/L00Combat with -nullrhi.
# Stdout carries only per-clip frame counts or a short error code.
set -euo pipefail
cd -P "$(dirname "$0")/.."
root=$PWD
source .local.sh
export RB_HOST RB_PBR

mkdir -p Runs
exec 9>Runs/ue.lock
if ! flock -n 9; then
  echo "error=ue-locked"
  exit 3
fi

run_dir=$root/Runs/l00-combat-$(date +%Y%m%d-%H%M%S)-$$
mkdir -p "$run_dir"
export RB_OUT="$run_dir"
export RB_BASE="$root/Private/L00Combat"
export PYTHONPATH="$root/Tools${PYTHONPATH:+:$PYTHONPATH}"

if ! (cd Private && python3 ../Tools/l00_combat.py >"$run_dir/export.log" 2>&1); then
  echo "error=export"
  exit 4
fi

export HOME="${RB_HOME:-$root/Private/home}"
mkdir -p "$HOME"
export XDG_CONFIG_HOME="$HOME/.config" XDG_CACHE_HOME="$HOME/.cache" XDG_DATA_HOME="$HOME/.local/share"
export DOTNET_CLI_TELEMETRY_OPTOUT=1
if ! "$UE_ROOT/Engine/Binaries/Linux/UnrealEditor" "$root/Unreal/Ashen02.uproject" \
    -nosplash -nop4 -NoSound -NoAnalytics -NoLiveCoding -NoAutoLoadPackages -NoCrashDialog \
    -unattended -stdout -FullStdOutLogOutput -NoSaveConfig -DisablePlugins=AndroidFileServer \
    -nullrhi \
    "-abslog=$run_dir/engine.log" \
    -ini:EditorPerProjectUserSettings:[/Script/ModelContextProtocol.ModelContextProtocolSettings]:bAutoStartServer=False \
    "-ExecutePythonScript=$root/Unreal/Content/Python/l00_combat_import.py" \
    >"$run_dir/output.log" 2>&1; then
  echo "error=import"
  exit 5
fi
cat "$run_dir/report"
