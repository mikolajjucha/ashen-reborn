#!/usr/bin/env bash
# Build /Game/<Tag>Look for a map after L00: masks on the CPU, then a headless
# UE import. Usage: bash Tools/map_look_mats.sh [map, default l01_a] [project dir]
# Needs Tools/l01_materials.sh for that map. RB_LOOK_MATS=0 disables it in game.
# RB_LOOK_IMPORT_ONLY=1 keeps the masks. Parallel work:
# Runs/ue-slot.sh import bash Tools/map_look_mats.sh ...
set -euo pipefail
root=$(cd -P "$(dirname "$0")/.." && pwd)
source "$root/.local.sh"
export RB_HOST
export RB_MAP=${1:-${RB_MAP:-l01_a}}; RB_TAG=$(python3 "$root/Tools/maps.py"); export RB_TAG
project=$(cd -P "${2:-$root/Unreal}" && pwd)
[[ -s $root/Private/${RB_TAG}Materials/ready.json ]] || { echo "Najpierw: Tools/l01_materials.sh $RB_MAP"; exit 1; }
out=$root/Runs/${RB_TAG,,}-look-mats-$(date +%Y%m%d-%H%M%S)-$$
mkdir -p "$out"
[[ ${RB_LOOK_IMPORT_ONLY:-0} == 1 ]] || (cd "$root" && PYTHONPATH="$root/Tools" python3 Tools/map_look_mats.py)
script=$project/Content/Python/map_look_mats_import.py
[[ $project == "$root/Unreal" ]] || cp "$root/Unreal/Content/Python/map_look_mats_import.py" "$script"
export HOME="${RB_HOME:-$root/Private/home}"
export XDG_CONFIG_HOME="$HOME/.config" XDG_CACHE_HOME="$HOME/.cache" XDG_DATA_HOME="$HOME/.local/share" DOTNET_CLI_TELEMETRY_OPTOUT=1
mkdir -p "$HOME"
# A copy of the project uses the agents' lock; ue.lock belongs to the game.
if [[ $project == "$root/Unreal" ]];then lock=$root/Runs/ue.lock;else lock=$root/Runs/agents.lock;fi
game='if pgrep -x mm.exe >/dev/null || pgrep -f "ashen (l00|play-game|play-render)|Bridge/(play|game).sh" >/dev/null;then echo "Gra działa - przerywam." >&2;exit 3;fi;exec "$@"'
# Generated assets only; UE cannot delete masters still in use, so the folder is
# removed here, under the lock and after the game check.
RB_BASE=$root/Private RB_OUT=$out flock -o -w 900 "$lock" bash -c "$game" _ \
 bash -c 'rm -rf -- "$0"; exec "$@"' "$project/Content/${RB_TAG}Look" \
 "$UE_ROOT/Engine/Binaries/Linux/UnrealEditor" "$project/Ashen02.uproject" -nosplash -nop4 -NoSound \
 -NoAnalytics -NoLiveCoding -NoAutoLoadPackages -NoCrashDialog -unattended -stdout -FullStdOutLogOutput \
 -NoSaveConfig -DisablePlugins=AndroidFileServer "-abslog=$out/engine.log" -nullrhi \
 -ini:EditorPerProjectUserSettings:[/Script/ModelContextProtocol.ModelContextProtocolSettings]:bAutoStartServer=False \
 "-ExecutePythonScript=$script" >"$out/output.log" 2>&1 || true
cat "$out/report"
grep -q '^READY' "$out/report"
