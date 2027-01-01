#!/usr/bin/env bash
# Build /Game/ObjLook, the look of entities, break parts and crates of all maps:
# masks on the CPU (1-2 min), then a headless UE import.
# Usage: bash Tools/object_look.sh [project dir]. Needs the shared library
# (Tools/shared_lib.sh) and RB_HOST. RB_OBJECT_LOOK=0 disables it in game.
# RB_LOOK_IMPORT_ONLY=1 keeps the masks, RB_LOOK_EXPORT_ONLY=1 stops before UE.
# Parallel work: Runs/ue-slot.sh import bash Tools/object_look.sh
set -euo pipefail
root=$(cd -P "$(dirname "$0")/.." && pwd)
source "$root/.local.sh"
export RB_HOST RB_PBR
project=$(cd -P "${1:-$root/Unreal}" && pwd)
[[ -s $root/Private/SharedMeta/manifest.json ]] || { echo "Najpierw: Tools/shared_lib.sh"; exit 1; }
mkdir -p "$root/Private/ObjLook"
[[ ${RB_LOOK_IMPORT_ONLY:-0} == 1 ]] || (cd "$root" && PYTHONPATH="$root/Tools" python3 Tools/object_look.py)
[[ ${RB_LOOK_EXPORT_ONLY:-0} != 1 ]] || exit 0
out=$root/Runs/obj-look-$(date +%Y%m%d-%H%M%S)-$$
mkdir -p "$out"
script=$project/Content/Python/map_look_mats_import.py
[[ $project == "$root/Unreal" ]] || cp "$root/Unreal/Content/Python/map_look_mats_import.py" "$script"
export HOME="${RB_HOME:-$root/Private/home}"
export XDG_CONFIG_HOME="$HOME/.config" XDG_CACHE_HOME="$HOME/.cache" XDG_DATA_HOME="$HOME/.local/share" DOTNET_CLI_TELEMETRY_OPTOUT=1
mkdir -p "$HOME"
# A copy of the project uses the agents' lock; ue.lock belongs to the game.
if [[ $project == "$root/Unreal" ]];then lock=$root/Runs/ue.lock;else lock=$root/Runs/agents.lock;fi
game='if pgrep -x mm.exe >/dev/null || pgrep -f "ashen (l00|play-game|play-render)|Bridge/(play|game).sh" >/dev/null;then echo "Gra działa - przerywam." >&2;exit 3;fi;exec "$@"'
# Generated assets only, as in map_look_mats.sh: the folder is made anew.
RB_OBJECTS=1 RB_BASE=$root/Private RB_OUT=$out flock -o -w 900 "$lock" bash -c "$game" _ \
 bash -c 'rm -rf -- "$0"; exec "$@"' "$project/Content/ObjLook" \
 "$UE_ROOT/Engine/Binaries/Linux/UnrealEditor" "$project/Ashen02.uproject" -nosplash -nop4 -NoSound \
 -NoAnalytics -NoLiveCoding -NoAutoLoadPackages -NoCrashDialog -unattended -stdout -FullStdOutLogOutput \
 -NoSaveConfig -DisablePlugins=AndroidFileServer "-abslog=$out/engine.log" -nullrhi \
 -ini:EditorPerProjectUserSettings:[/Script/ModelContextProtocol.ModelContextProtocolSettings]:bAutoStartServer=False \
 "-ExecutePythonScript=$script" >"$out/output.log" 2>&1 || true
cat "$out/report"
grep -q '^READY' "$out/report"
