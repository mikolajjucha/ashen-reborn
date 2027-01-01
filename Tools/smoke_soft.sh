#!/usr/bin/env bash
# Materiał obszarów dymu /Game/SharedMats/M_smoke_soft (wspólny, raz na projekt). Bez gry i bez danych mapy.
set -euo pipefail
cd -P "$(dirname "$0")/.."
source .local.sh
mkdir -p Runs
exec 8>Runs/ue.lock
flock -w 900 8 || exit 3
export RB_OUT="$(mktemp -d "$PWD/Runs/smoke-soft-XXXXXXXX")"
export HOME="${RB_HOME:-$PWD/Private/home}"
export XDG_CONFIG_HOME="$HOME/.config" XDG_CACHE_HOME="$HOME/.cache" XDG_DATA_HOME="$HOME/.local/share"
"$UE_ROOT/Engine/Binaries/Linux/UnrealEditor" "$PWD/Unreal/Ashen02.uproject" \
 -nosplash -nop4 -NoSound -NoAnalytics -NoLiveCoding -NoAutoLoadPackages -NoCrashDialog \
 -unattended -stdout -FullStdOutLogOutput -NoSaveConfig -nullrhi "-abslog=$RB_OUT/engine.log" \
 -ini:EditorPerProjectUserSettings:[/Script/ModelContextProtocol.ModelContextProtocolSettings]:bAutoStartServer=False \
 "-ExecutePythonScript=$PWD/Tools/smoke_soft.ue.py" 8>&- >"$RB_OUT/output.log" 2>&1 || true
[[ -f $RB_OUT/ready ]] || { echo "error=import log=$RB_OUT/output.log"; exit 5; }
echo "M_smoke_soft gotowy"
