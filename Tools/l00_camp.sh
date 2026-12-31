#!/usr/bin/env bash
# Campfire beds (Private/L00Camp, /Game/L00Camp). Usage from repo root:
#   Runs/ue-slot.sh import bash Tools/l00_camp.sh [project dir] [data dir]
set -euo pipefail
script=$(cd "$(dirname "$0")" && pwd -P)
root=${RB_ROOT:-$PWD}
source "$root/.local.sh"
export RB_HOST
project=$(cd "${1:-$root/Unreal}" && pwd)
export RB_CAMP_OUT=${2:-$root/Private/L00Camp}
mkdir -p "$RB_CAMP_OUT" "$root/Runs"
RB_CAMP_OUT=$(cd "$RB_CAMP_OUT" && pwd)
run=$(mktemp -d "$root/Runs/l00-camp-import-XXXXXXXX")
export RB_OUT="$run"
PYTHONPATH="$root/Tools" python3 -B "$script/l00_camp.py" | tee "$run/export.log"
export HOME="${RB_HOME:-$root/Private/home}"
export XDG_CONFIG_HOME="$HOME/.config" XDG_CACHE_HOME="$HOME/.cache" XDG_DATA_HOME="$HOME/.local/share"
# ue.lock belongs to the main project; copies of the project use agents.lock.
if [[ $(realpath "$project") == "$(realpath "$root")/Unreal" ]];then lock=$root/Runs/ue.lock;else lock=$root/Runs/agents.lock;fi
flock -o -w 900 "$lock" "$UE_ROOT/Engine/Binaries/Linux/UnrealEditor" "$project/Ashen02.uproject" \
    -nosplash -nop4 -NoSound -NoAnalytics -NoLiveCoding -NoAutoLoadPackages -NoCrashDialog \
    -unattended -stdout -FullStdOutLogOutput -NoSaveConfig -DisablePlugins=AndroidFileServer \
    -nullrhi "-abslog=$run/engine.log" \
    -ini:EditorPerProjectUserSettings:[/Script/ModelContextProtocol.ModelContextProtocolSettings]:bAutoStartServer=False \
    "-ExecutePythonScript=$project/Content/Python/l00_camp_import.py" \
    >"$run/output.log" 2>&1
[[ -s $run/ready ]] || { grep -m5 -iE "error|Traceback" "$run/output.log"; exit 1; }
echo "$run"
