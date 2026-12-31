#!/usr/bin/env bash
# Build /Game/L00Bones: relief and loose bones on the CPU, then a headless import.
# Usage: bash Tools/l00_bones.sh [project dir with Ashen02.uproject]
# Needs a finished ./ashen l00-materials and l00-entities. RB_BONES=0 disables it in game.
# RB_BONES_IMPORT_ONLY=1 skips the export.
set -euo pipefail
root=$(cd -P "$(dirname "$0")/.." && pwd)
source "$root/.local.sh"
export RB_HOST RB_PBR
project=$(cd -P "${1:-$root/Unreal}" && pwd)
[[ -s $root/Private/L00Materials/ready.json ]] || { echo 'Najpierw: ./ashen l00-materials'; exit 1; }
out=$root/Runs/l00-bones-$(date +%Y%m%d-%H%M%S)-$$
mkdir -p "$out"
if [[ ${RB_BONES_IMPORT_ONLY:-0} != 1 ]];then
 (cd "$root/Private" && python3 -B ../Tools/l00_bones.py) | tee "$out/export.log"
fi
script=$project/Content/Python/l00_bones_import.py
[[ -s $script ]] || cp "$root/Unreal/Content/Python/l00_bones_import.py" "$script"
export HOME="${RB_HOME:-$root/Private/home}"
export XDG_CONFIG_HOME="$HOME/.config" XDG_CACHE_HOME="$HOME/.cache" XDG_DATA_HOME="$HOME/.local/share" DOTNET_CLI_TELEMETRY_OPTOUT=1
mkdir -p "$HOME"
# A copy of the project uses the agents' lock; ue.lock belongs to the game.
if [[ $project == "$root/Unreal" ]];then lock=$root/Runs/ue.lock;else lock=$root/Runs/agents.lock;fi
game='if pgrep -x mm.exe >/dev/null || pgrep -f "ashen (l00|play-game|play-render)|Bridge/(play|game).sh" >/dev/null;then echo "Gra działa - przerywam." >&2;exit 3;fi;exec "$@"'
RB_BASE=$root/Private RB_OUT=$out flock -o -w 900 "$lock" bash -c "$game" _ \
 "$UE_ROOT/Engine/Binaries/Linux/UnrealEditor" "$project/Ashen02.uproject" -nosplash -nop4 -NoSound \
 -NoAnalytics -NoLiveCoding -NoAutoLoadPackages -NoCrashDialog -unattended -stdout -FullStdOutLogOutput \
 -NoSaveConfig -DisablePlugins=AndroidFileServer "-abslog=$out/engine.log" -nullrhi \
 -ini:EditorPerProjectUserSettings:[/Script/ModelContextProtocol.ModelContextProtocolSettings]:bAutoStartServer=False \
 "-ExecutePythonScript=$script" >"$out/output.log" 2>&1 || true
cat "$out/report"
grep -q '^READY' "$out/report"
