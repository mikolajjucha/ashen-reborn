#!/usr/bin/env bash
# bash Tools/terrain_grid.sh mesh WORK MAP ...
# bash Runs/ue-slot.sh import bash Tools/terrain_grid.sh import WORK LOG MAP ...
set -euo pipefail
cmd=$1; shift
export RB_GRID_WORK=$(realpath -m "${1:?work folder}"); shift
root=$(cd -P "$(dirname "$0")/.." && pwd)
source "$root/.local.sh"
export RB_HOST RB_PBR PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1
if [[ "$cmd" == mesh ]]; then
    exec python3 "$root/Tools/terrain_grid.py" "$RB_GRID_WORK" "$@"
fi
[[ "$cmd" == import ]] || exit 2
out=$(realpath -m "${1:?log folder}"); shift
: "${1:?at least one map}"
mkdir -p "$out"
export HOME="${RB_HOME:-$root/Private/home}"
export XDG_CONFIG_HOME="$HOME/.config" XDG_CACHE_HOME="$HOME/.cache" XDG_DATA_HOME="$HOME/.local/share"
export RB_GRID_MAPS="$*" RB_OUT="$out"
: > "$out/report"
"$UE_ROOT/Engine/Binaries/Linux/UnrealEditor" "$root/Unreal/Ashen02.uproject" \
  -nosplash -nop4 -NoSound -NoAnalytics -NoLiveCoding -NoAutoLoadPackages -NoCrashDialog -unattended -stdout \
  -FullStdOutLogOutput -NoSaveConfig -DisablePlugins=AndroidFileServer "-abslog=$out/engine.log" -nullrhi \
  "-ini:EditorPerProjectUserSettings:[/Script/ModelContextProtocol.ModelContextProtocolSettings]:bAutoStartServer=False" \
  "-ExecutePythonScript=$root/Tools/terrain_grid.ue.py" > "$out/output.log" 2>&1
grep -qx READY "$out/report"
