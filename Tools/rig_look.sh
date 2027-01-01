#!/usr/bin/env bash
# Materials of Phenrig and the player's body with leather and cloth grain
# (/Game/L00RigLook, MI_*_fine): 1 min CPU, then a headless UE import, 1-2 min.
# Usage: bash Tools/rig_look.sh [project dir]. RB_RIG_FINE=0 disables them in game.
# RB_LOOK_IMPORT_ONLY=1 keeps the pictures. Parallel work: Runs/ue-slot.sh import bash Tools/rig_look.sh
set -euo pipefail
root=$(cd -P "$(dirname "$0")/.." && pwd)
source "$root/.local.sh"
export RB_HOST
project=$(cd -P "${1:-$root/Unreal}" && pwd)
[[ ${RB_LOOK_IMPORT_ONLY:-0} == 1 ]] || (cd "$root" && PYTHONPATH="$root/Tools" python3 Tools/rig_look.py --people-only)
out=$root/Runs/rig-look-$(date +%Y%m%d-%H%M%S)-$$
mkdir -p "$out"
export HOME="${RB_HOME:-$root/Private/home}"
export XDG_CONFIG_HOME="$HOME/.config" XDG_CACHE_HOME="$HOME/.cache" XDG_DATA_HOME="$HOME/.local/share" DOTNET_CLI_TELEMETRY_OPTOUT=1
mkdir -p "$HOME"
if [[ $project == "$root/Unreal" ]];then lock=$root/Runs/ue.lock;else lock=$root/Runs/agents.lock;fi
game='if pgrep -x mm.exe >/dev/null;then echo "Gra działa - przerywam." >&2;exit 3;fi;exec "$@"'
RB_RIG_FINE_ONLY=1 RB_BASE=$root/Private RB_PROJECT=$project flock -o -w 900 "$lock" bash -c "$game" _ \
 "$UE_ROOT/Engine/Binaries/Linux/UnrealEditor" "$project/Ashen02.uproject" -nosplash -nop4 -NoSound \
 -NoAnalytics -NoLiveCoding -NoAutoLoadPackages -NoCrashDialog -unattended -stdout -FullStdOutLogOutput \
 -NoSaveConfig -DisablePlugins=AndroidFileServer "-abslog=$out/engine.log" -nullrhi \
 -ini:EditorPerProjectUserSettings:[/Script/ModelContextProtocol.ModelContextProtocolSettings]:bAutoStartServer=False \
 -run=pythonscript "-script=$root/Tools/rig_look.ue.py" >"$out/output.log" 2>&1 || true
grep -a "LOOK READY\|Error:" "$out/output.log" | head
grep -aq "LOOK READY" "$out/output.log"
