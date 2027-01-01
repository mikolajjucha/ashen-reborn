#!/usr/bin/env bash
# Roads, earth and bone floors with real relief, /Game/NewGround/<Tag>:
#   Runs/ue-slot.sh import bash Tools/new_ground.sh l01_a l00      these maps
# Needs <Tag>Materials, /Game/SurfaceLook and, for L00, L00Bones2.
# RB_GROUND_ONLY=mesh|import does one half, =look only the materials, =relay lays
# the current plants and decals on the ground that is there (after a new veg.bin).
# The .glb files are removed once imported; RB_GROUND_KEEP=1 leaves them.
# RB_NEW_GROUND=0 disables it in the game.
set -euo pipefail
root=$(cd -P "$(dirname "$0")/.." && pwd)
source "$root/.local.sh"
export RB_HOST RB_PBR OPENBLAS_NUM_THREADS=1 PYTHONDONTWRITEBYTECODE=1
(($#)) || { sed -n 2,9p "$0"; exit 2; }
half=${RB_GROUND_ONLY:-both}
out=$root/Runs/new-ground-$(date +%Y%m%d-%H%M%S)-$$
mkdir -p "$out"
[[ $half != relay ]] || relay=--relay
if [[ $half == both || $half == mesh || $half == relay ]];then
 for map in "$@";do (cd "$root/Private" && RB_MAP=${map,,} python3 -W ignore ../Tools/new_ground.py ${relay:-}) 2>&1 | tee -a "$out/mesh.log";done
fi
if grep -qs '^no such ground' "$out/mesh.log";then
 echo "$*: no such ground"
 (($#==1)) && exit 0 || { echo "leave that map out";exit 1; }
fi
[[ $half != mesh ]] || exit 0
(cd "$root/Private" && python3 ../Tools/new_ground_plan.py "$out/plan.json" "$@")
export HOME="${RB_HOME:-$root/Private/home}"
export XDG_CONFIG_HOME="$HOME/.config" XDG_CACHE_HOME="$HOME/.cache" XDG_DATA_HOME="$HOME/.local/share" DOTNET_CLI_TELEMETRY_OPTOUT=1
mkdir -p "$HOME"
[[ $half != look ]] || export RB_GROUND_MATERIALS=1
[[ $half != relay ]] || export RB_GROUND_DECALS=1
RB_BASE=$root/Private RB_OUT=$out flock -o -w 900 "$root/Runs/agents.lock" \
 "$UE_ROOT/Engine/Binaries/Linux/UnrealEditor" "$root/Unreal/Ashen02.uproject" -nosplash -nop4 -NoSound \
 -NoAnalytics -NoLiveCoding -NoAutoLoadPackages -NoCrashDialog -unattended -stdout -FullStdOutLogOutput \
 -NoSaveConfig -DisablePlugins=AndroidFileServer "-abslog=$out/engine.log" -nullrhi \
 -ini:EditorPerProjectUserSettings:[/Script/ModelContextProtocol.ModelContextProtocolSettings]:bAutoStartServer=False \
 "-ExecutePythonScript=$root/Unreal/Content/Python/new_ground_import.py" >"$out/output.log" 2>&1 || true
cat "$out/report"
[[ $(grep -c '^READY' "$out/report") == $# ]]
