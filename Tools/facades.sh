#!/usr/bin/env bash
# Painted windows, doors, arches and mouldings as real bodies, /Game/<Tag>Facades:
#   bash Tools/facades.sh all            every map of Bridge/maps.h, L00 too
#   bash Tools/facades.sh l01_a l05_a    these maps
# One command that may be stopped and started again: finished maps and meshes are
# skipped. Needs the maps' materials (and <Tag>Walls where there is relief).
# One Python process at a time, then one headless editor for all maps. Parallel
# work: Runs/ue-slot.sh import bash Tools/facades.sh ...
# RB_FACADES_ONLY=mesh|import does one half. RB_FACADES=0 disables it in game.
set -euo pipefail
root=$(cd -P "$(dirname "$0")/.." && pwd)
source "$root/.local.sh"
export RB_HOST RB_PBR
(($#)) || { sed -n 2,11p "$0"; exit 2; }
if [[ $1 == all ]];then mapfile -t maps < <(PYTHONPATH="$root/Bridge" python3 -c 'from levels import LEVELS
for l in LEVELS:print(l.name.lower())');else maps=("$@");fi
half=${RB_FACADES_ONLY:-both}
out=$root/Runs/facades-$(date +%Y%m%d-%H%M%S)-$$
mkdir -p "$out"
tags=()
for map in "${maps[@]}";do
 if [[ ${map,,} == l00 ]];then tag=L00;else tag=$(RB_MAP=${map,,} python3 "$root/Tools/maps.py");fi
 [[ -d $root/Private/${tag}Materials ]] || { echo "$map: brak ${tag}Materials, pomijam"; continue; }
 if [[ $half != import ]];then
  (cd "$root/Private" && export RB_MAP=${map,,} PYTHONPATH="$root/Tools" && python3 -B ../Tools/facade_relief.py &&
   { [[ $tag == L00 || ! -s ${tag}Walls/spec.json ]] || python3 -B ../Tools/map_walls.py --facades; }) 2>&1 | tee -a "$out/mesh.log"
 fi
 [[ ! -s $root/Private/${tag}Facades/spec.json ]] || tags+=("$tag")
done
[[ $half != mesh && ${#tags[@]} -gt 0 ]] || exit 0
project=$root/Unreal
export HOME="${RB_HOME:-$root/Private/home}"
export XDG_CONFIG_HOME="$HOME/.config" XDG_CACHE_HOME="$HOME/.cache" XDG_DATA_HOME="$HOME/.local/share" DOTNET_CLI_TELEMETRY_OPTOUT=1
mkdir -p "$HOME"
# ue.lock belongs to the game; inside ue-slot.sh agents.lock is private.
if [[ -n ${RB_FACADES_LOCK:-} ]];then lock=$RB_FACADES_LOCK;else lock=$root/Runs/agents.lock;fi
mkdir -p "$(dirname "$lock")"
RB_TAGS="${tags[*]}" RB_BASE=$root/Private RB_OUT=$out flock -o -w 900 "$lock" \
 "$UE_ROOT/Engine/Binaries/Linux/UnrealEditor" "$project/Ashen02.uproject" -nosplash -nop4 -NoSound \
 -NoAnalytics -NoLiveCoding -NoAutoLoadPackages -NoCrashDialog -unattended -stdout -FullStdOutLogOutput \
 -NoSaveConfig -DisablePlugins=AndroidFileServer "-abslog=$out/engine.log" -nullrhi \
 -ini:EditorPerProjectUserSettings:[/Script/ModelContextProtocol.ModelContextProtocolSettings]:bAutoStartServer=False \
 "-ExecutePythonScript=$project/Content/Python/facades_import.py" >"$out/output.log" 2>&1 || true
grep -v '^mesh' "$out/report"
grep -q '^READY' "$out/report"
