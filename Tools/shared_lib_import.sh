#!/usr/bin/env bash
# Headless UE import of the shared library into /Game/Shared{Tex,Mats,Props}.
# Usage: bash Tools/shared_lib_import.sh [project dir]. Needs Tools/shared_lib.sh
# first. Parallel work: Runs/ue-slot.sh import bash Tools/shared_lib_import.sh
set -euo pipefail
root=$(cd -P "$(dirname "$0")/.." && pwd)
source "$root/.local.sh"
project=$(cd -P "${1:-$root/Unreal}" && pwd)
[[ -s $root/Private/SharedMeta/manifest.json ]] || { echo "Najpierw: Tools/shared_lib.sh"; exit 1; }
out=$root/Runs/shared-lib-$(date +%Y%m%d-%H%M%S)-$$
mkdir -p "$out"
script=$project/Content/Python/shared_lib_import.py
[[ $project == "$root/Unreal" ]] || cp "$root/Unreal/Content/Python/shared_lib_import.py" "$script"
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
