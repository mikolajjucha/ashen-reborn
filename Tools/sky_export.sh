#!/usr/bin/env bash
# Export the L00/L01_A sky from the marked RB_HOST copy and import it into
# /Game/Sky. ASHEN_PROJECT may point at a copy of the project (e.g. in /tmp).
set -euo pipefail
cd -P "$(dirname "$0")/.."
export RB_MAP=${1:-${RB_MAP:-l01_a}}; RB_TAG=$(python3 Tools/maps.py); export RB_TAG
source .local.sh
mkdir -p Runs
if [[ $RB_MAP == l01_a ]]; then export RB_SKY_DIR=Sky; else export RB_SKY_DIR=${RB_TAG}Sky; fi
export RB_HOST RB_PBR RB_PRIVATE="$PWD/Private" PYTHONPATH="$PWD/Tools"
export RB_OUT="$(mktemp -d "$PWD/Runs/sky-XXXXXXXX")"
echo "$RB_OUT"
python3 Tools/sky_export.py
exec 8>Runs/ue.lock
flock -w 900 8 || exit 3
# Replaced wholesale: a reimport would keep stale texture settings and graphs.
proj=${ASHEN_PROJECT:-$PWD/Unreal/Ashen02.uproject}
sky=${proj%/*}/Content/$RB_SKY_DIR
if [[ -d $sky ]]; then mv -- "$sky" "$RB_OUT/old-Sky"; fi
export HOME="${RB_HOME:-$PWD/Private/home}"
export XDG_CONFIG_HOME="$HOME/.config" XDG_CACHE_HOME="$HOME/.cache" XDG_DATA_HOME="$HOME/.local/share"
"$UE_ROOT/Engine/Binaries/Linux/UnrealEditor" "$proj" \
 -nosplash -nop4 -NoSound -NoAnalytics -NoLiveCoding -NoAutoLoadPackages -NoCrashDialog \
 -unattended -stdout -FullStdOutLogOutput -NoSaveConfig -nullrhi "-abslog=$RB_OUT/engine.log" \
 -ini:EditorPerProjectUserSettings:[/Script/ModelContextProtocol.ModelContextProtocolSettings]:bAutoStartServer=False \
 "-ExecutePythonScript=$PWD/Unreal/Content/Python/sky_import.py" 8>&- >"$RB_OUT/output.log" 2>&1 || true
if [[ ! -f $RB_OUT/ready ]]; then
 rm -rf -- "$sky"
 if [[ -d $RB_OUT/old-Sky ]]; then mv -- "$RB_OUT/old-Sky" "$sky"; fi
 echo "error=import (old assets restored) log=$RB_OUT/output.log"; exit 5
fi
