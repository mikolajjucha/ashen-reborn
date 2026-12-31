#!/usr/bin/env bash
# Export the L01_A brush/prop entities from the marked RB_HOST copy and import
# them into /Game/${RB_TAG}Entities. Takes Runs/ue.lock unless the caller holds it.
set -euo pipefail
cd -P "$(dirname "$0")/.."
export RB_MAP=${1:-${RB_MAP:-l01_a}}; RB_TAG=$(python3 Tools/maps.py); export RB_TAG
root=$PWD
if [[ ${RB_UE_LOCKED:-0} != 1 ]]; then
  mkdir -p Runs
  exec env RB_UE_LOCKED=1 flock -w 900 -o -E 3 Runs/ue.lock bash "$root/Tools/l01_entities.sh"
fi
source .local.sh
export RB_HOST RB_PBR
export PYTHONPATH="$root/Tools${PYTHONPATH:+:$PYTHONPATH}"
[[ -f $RB_HOST/.ashen-l00-sandbox ]] || { echo 'error=RB_HOST bez oznaczenia kopii'; exit 4; }
run_dir=$root/Runs/l01-entities-$(date +%Y%m%d-%H%M%S)-$$
mkdir -p "$run_dir"
export RB_OUT="$run_dir"
rm -f "$root/Private/${RB_TAG}Entities/ready.json"
if ! python3 Tools/l01_entities.py >"$run_dir/export.log" 2>&1; then
  echo "error=export log=$run_dir/export.log"
  exit 4
fi
export HOME="${RB_HOME:-$root/Private/home}"
mkdir -p "$HOME"
export XDG_CONFIG_HOME="$HOME/.config" XDG_CACHE_HOME="$HOME/.cache" XDG_DATA_HOME="$HOME/.local/share"
export DOTNET_CLI_TELEMETRY_OPTOUT=1
# Reimport over old assets keeps their materials: rebuild the folder.
rm -rf -- "$root/Unreal/Content/${RB_TAG}Entities"
if ! "$UE_ROOT/Engine/Binaries/Linux/UnrealEditor" "$root/Unreal/Ashen02.uproject" \
    -nosplash -nop4 -NoSound -NoAnalytics -NoLiveCoding -NoAutoLoadPackages -NoCrashDialog \
    -unattended -stdout -FullStdOutLogOutput -NoSaveConfig -DisablePlugins=AndroidFileServer \
    -nullrhi \
    "-abslog=$run_dir/engine.log" \
    -ini:EditorPerProjectUserSettings:[/Script/ModelContextProtocol.ModelContextProtocolSettings]:bAutoStartServer=False \
    "-ExecutePythonScript=$root/Tools/l01_entities.py" \
    >"$run_dir/output.log" 2>&1 || [[ ! -s $root/Private/${RB_TAG}Entities/ready.json ]]; then
  echo "error=import log=$run_dir/output.log"
  exit 5
fi
echo "${RB_TAG}Entities gotowe: $(cat "$root/Private/${RB_TAG}Entities/ready.json") log=$run_dir"
