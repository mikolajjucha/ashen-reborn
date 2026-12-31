#!/usr/bin/env bash
# Cobweb and debris fixes: piece placement on the CPU, two materials in UE.
# Usage: bash Tools/l00_break.sh [project dir] [private output dir]
# Needs ./ashen l00-materials and l00-gibs. Off in game: RB_WEBS=0, RB_BREAK=0.
set -euo pipefail
root=${RB_ROOT:-$(cd -P "$(dirname "$0")/.." && pwd)}
source "$root/.local.sh"
export RB_HOST RB_PBR
project=$(cd -P "${1:-$root/Unreal}" && pwd)
data=$(mkdir -p "${2:-$root/Private/L00Break}" && cd -P "${2:-$root/Private/L00Break}" && pwd)
out=$root/Runs/l00-break-$(date +%Y%m%d-%H%M%S)-$$
mkdir -p "$out"
script=$(cd -P "$(dirname "$0")" && pwd)
(cd "$root/Private" && PYTHONPATH="$root/Tools" python3 "$script/l00_break.py" "$data")
import=$project/Content/Python/l00_break_import.py
[[ -e $import ]] || cp "$script/../Unreal/Content/Python/l00_break_import.py" "$import"
export HOME="${RB_HOME:-$root/Private/home}"
export XDG_CONFIG_HOME="$HOME/.config" XDG_CACHE_HOME="$HOME/.cache" XDG_DATA_HOME="$HOME/.local/share" DOTNET_CLI_TELEMETRY_OPTOUT=1
mkdir -p "$HOME"
# A copy of the project uses the agents' lock; ue.lock belongs to the game.
if [[ $project == "$root/Unreal" ]];then lock=$root/Runs/ue.lock;else lock=$root/Runs/agents.lock;fi
game='if pgrep -x mm.exe >/dev/null || pgrep -f "ashen (l00|play-game|play-render)|Bridge/(play|game).sh" >/dev/null;then echo "Gra działa - przerywam." >&2;exit 3;fi;exec "$@"'
RB_OUT=$out flock -o -w 900 "$lock" bash -c "$game" _ \
 "$UE_ROOT/Engine/Binaries/Linux/UnrealEditor" "$project/Ashen02.uproject" -nosplash -nop4 -NoSound \
 -NoAnalytics -NoLiveCoding -NoAutoLoadPackages -NoCrashDialog -unattended -stdout -FullStdOutLogOutput \
 -NoSaveConfig -DisablePlugins=AndroidFileServer "-abslog=$out/engine.log" -nullrhi \
 -ini:EditorPerProjectUserSettings:[/Script/ModelContextProtocol.ModelContextProtocolSettings]:bAutoStartServer=False \
 "-ExecutePythonScript=$import" >"$out/output.log" 2>&1
cat "$out/report"
grep -q '^READY' "$out/report"
