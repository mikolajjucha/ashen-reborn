#!/usr/bin/env bash
# Export exact L01_A materials from the marked RB_HOST copy and import them
# into /Game/${RB_TAG}Materials. Counterpart of the l00-materials mode in ./ashen.
# The caller holds Runs/ue.lock, or this script takes it itself.
# ASHEN_PROJECT may point at a copy of the project (renders in /tmp).
set -euo pipefail
cd -P "$(dirname "$0")/.."
export RB_MAP=${1:-${RB_MAP:-l01_a}}; RB_TAG=$(python3 Tools/maps.py); export RB_TAG
root=$PWD
if [[ ${RB_UE_LOCKED:-0} != 1 ]]; then
  mkdir -p Runs
  exec env RB_UE_LOCKED=1 flock -n -o -E 3 Runs/ue.lock bash "$root/Tools/l01_materials.sh"
fi
source .local.sh
export RB_HOST RB_PBR
export PYTHONPATH="$root/Tools${PYTHONPATH:+:$PYTHONPATH}"
run_dir=$root/Runs/l01-materials-$(date +%Y%m%d-%H%M%S)-$$
mkdir -p "$run_dir"
export RB_OUT="$run_dir"
export RB_BASE="$root/Private"
proj=${ASHEN_PROJECT:-$root/Unreal/Ashen02.uproject}
rm -f Private/${RB_TAG}Materials/ready.json
if ! python3 Tools/l01_materials.py >"$run_dir/export.log" 2>&1; then
  echo "error=export log=$run_dir/export.log"; exit 4
fi
export HOME="${RB_HOME:-$root/Private/home}"
mkdir -p "$HOME"
export XDG_CONFIG_HOME="$HOME/.config" XDG_CACHE_HOME="$HOME/.cache" XDG_DATA_HOME="$HOME/.local/share"
export DOTNET_CLI_TELEMETRY_OPTOUT=1
"$UE_ROOT/Engine/Binaries/Linux/UnrealEditor" "$proj" \
    -nosplash -nop4 -NoSound -NoAnalytics -NoLiveCoding -NoAutoLoadPackages -NoCrashDialog \
    -unattended -stdout -FullStdOutLogOutput -NoSaveConfig -DisablePlugins=AndroidFileServer \
    -nullrhi \
    "-abslog=$run_dir/engine.log" \
    -ini:EditorPerProjectUserSettings:[/Script/ModelContextProtocol.ModelContextProtocolSettings]:bAutoStartServer=False \
    "-ExecutePythonScript=$root/Unreal/Content/Python/l01_materials_import.py" \
    >"$run_dir/output.log" 2>&1
[[ -s Private/${RB_TAG}Materials/ready.json ]] || { echo "error=import log=$run_dir/output.log"; exit 5; }
echo "${RB_TAG}Materials gotowe. Raport: Private/${RB_TAG}Materials/substitutes.txt (run: $run_dir)"
