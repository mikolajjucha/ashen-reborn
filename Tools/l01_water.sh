#!/usr/bin/env bash
set -euo pipefail
cd -P "$(dirname "$0")/.."
export RB_MAP=${1:-${RB_MAP:-l01_a}}; RB_TAG=$(python3 Tools/maps.py); export RB_TAG
source .local.sh
mkdir -p Runs
exec 8>Runs/ue.lock
flock -w 120 8 || exit 3
export RB_HOST RB_PRIVATE="$PWD/Private" RB_OUT="$(mktemp -d "$PWD/Runs/water-XXXXXXXX")"
export HOME="${RB_HOME:-$PWD/Private/home}"
export XDG_CONFIG_HOME="$HOME/.config" XDG_CACHE_HOME="$HOME/.cache" XDG_DATA_HOME="$HOME/.local/share"
echo "$RB_OUT"
python3 Tools/l01_water.py
"$UE_ROOT/Engine/Binaries/Linux/UnrealEditor" "$PWD/Unreal/Ashen02.uproject" \
 -nosplash -nop4 -NoSound -NoAnalytics -NoLiveCoding -NoAutoLoadPackages -NoCrashDialog \
 -unattended -stdout -FullStdOutLogOutput -NoSaveConfig -nullrhi "-abslog=$RB_OUT/engine.log" \
 -ini:EditorPerProjectUserSettings:[/Script/ModelContextProtocol.ModelContextProtocolSettings]:bAutoStartServer=False \
 "-ExecutePythonScript=$PWD/Unreal/Content/Python/l01_water_import.py" 8>&- >"$RB_OUT/output.log" 2>&1
test -f "$RB_OUT/ready"
