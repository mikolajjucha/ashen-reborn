#!/usr/bin/env bash
# Export and import local rope templates with the project's UE lock.
set -euo pipefail
cd -P "$(dirname "$0")/.."
export RB_MAP=${1:-${RB_MAP:-l01_a}}; RB_TAG=$(python3 Tools/maps.py); export RB_TAG
root=$PWD
source .local.sh
export RB_HOST
mkdir -p Runs
exec 8>Runs/ue.lock
flock -w 120 8
run=$(mktemp -d "$root/Runs/l01-ropes-import-XXXXXXXX")
export RB_OUT="$run" RB_ROPES_BASE="$root/Private/${RB_TAG}Ropes"
python3 Tools/l01_ropes.py | tee "$run/export.log"
export HOME="${RB_HOME:-$root/Private/home}"
export XDG_CONFIG_HOME="$HOME/.config" XDG_CACHE_HOME="$HOME/.cache" XDG_DATA_HOME="$HOME/.local/share"
"$UE_ROOT/Engine/Binaries/Linux/UnrealEditor" "$root/Unreal/Ashen02.uproject" \
    -nosplash -nop4 -NoSound -NoAnalytics -NoLiveCoding -NoAutoLoadPackages -NoCrashDialog \
    -unattended -stdout -FullStdOutLogOutput -NoSaveConfig -DisablePlugins=AndroidFileServer \
    -nullrhi "-abslog=$run/engine.log" \
    -ini:EditorPerProjectUserSettings:[/Script/ModelContextProtocol.ModelContextProtocolSettings]:bAutoStartServer=False \
    "-ExecutePythonScript=$root/Unreal/Content/Python/l01_ropes_import.py" \
    >"$run/output.log" 2>&1
[[ -s $run/ready ]]
echo "$run"
