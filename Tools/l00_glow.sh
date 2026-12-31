#!/usr/bin/env bash
# Spider lamp crystal (/Game/L00Glow) and pool water (/Game/L00Water). Usage from repo root:
#   Runs/ue-slot.sh import bash Tools/l00_glow.sh [project dir]
set -euo pipefail
script=$(cd "$(dirname "$0")" && pwd -P)
root=${RB_ROOT:-$PWD}
source "$root/.local.sh"
project=$(cd "${1:-$root/Unreal}" && pwd)
mkdir -p "$root/Runs"
run=$(mktemp -d "$root/Runs/l00-glow-import-XXXXXXXX")
export RB_OUT="$run"
export HOME="${RB_HOME:-$root/Private/home}"
export XDG_CONFIG_HOME="$HOME/.config" XDG_CACHE_HOME="$HOME/.cache" XDG_DATA_HOME="$HOME/.local/share"
# ue.lock belongs to the main project; copies of the project use agents.lock.
if [[ $(realpath "$project") == "$(realpath "$root")/Unreal" ]];then lock=$root/Runs/ue.lock;else lock=$root/Runs/agents.lock;fi
export RB_PRIVATE=$root/Private
for job in glow water;do
rm -f "$run/ready"
flock -o -w 900 "$lock" "$UE_ROOT/Engine/Binaries/Linux/UnrealEditor" "$project/Ashen02.uproject" \
    -nosplash -nop4 -NoSound -NoAnalytics -NoLiveCoding -NoAutoLoadPackages -NoCrashDialog \
    -unattended -stdout -FullStdOutLogOutput -NoSaveConfig -DisablePlugins=AndroidFileServer \
    -nullrhi "-abslog=$run/$job.log" \
    -ini:EditorPerProjectUserSettings:[/Script/ModelContextProtocol.ModelContextProtocolSettings]:bAutoStartServer=False \
    "-ExecutePythonScript=$project/Content/Python/l00_${job}_import.py" \
    >"$run/$job.out" 2>&1
[[ -e $run/ready ]] || { grep -m5 -iE "error|Traceback" "$run/$job.out"; exit 1; }
done
echo "$run"
