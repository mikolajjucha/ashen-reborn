#!/usr/bin/env bash
# Far-background material (/Game/L00Far). Usage from repo root:
#   Runs/ue-slot.sh import bash Tools/l00_far.sh [project dir]
set -euo pipefail
script=$(cd "$(dirname "$0")" && pwd -P)
root=${RB_ROOT:-$PWD}
source "$root/.local.sh"
project=$(cd "${1:-$root/Unreal}" && pwd)
mkdir -p "$root/Runs"
run=$(mktemp -d "$root/Runs/l00-far-import-XXXXXXXX")
export RB_OUT="$run"
export HOME="${RB_HOME:-$root/Private/home}"
export XDG_CONFIG_HOME="$HOME/.config" XDG_CACHE_HOME="$HOME/.cache" XDG_DATA_HOME="$HOME/.local/share"
# ue.lock belongs to the main project; copies of the project use agents.lock.
if [[ $(realpath "$project") == "$(realpath "$root")/Unreal" ]];then lock=$root/Runs/ue.lock;else lock=$root/Runs/agents.lock;fi
flock -o -w 900 "$lock" "$UE_ROOT/Engine/Binaries/Linux/UnrealEditor" "$project/Ashen02.uproject" \
    -nosplash -nop4 -NoSound -NoAnalytics -NoLiveCoding -NoAutoLoadPackages -NoCrashDialog \
    -unattended -stdout -FullStdOutLogOutput -NoSaveConfig -DisablePlugins=AndroidFileServer \
    -nullrhi "-abslog=$run/engine.log" \
    -ini:EditorPerProjectUserSettings:[/Script/ModelContextProtocol.ModelContextProtocolSettings]:bAutoStartServer=False \
    "-ExecutePythonScript=$project/Content/Python/l00_far_import.py" \
    >"$run/output.log" 2>&1
[[ -s $run/ready ]] || { grep -m5 -iE "error|Traceback" "$run/output.log"; exit 1; }
echo "$run"
