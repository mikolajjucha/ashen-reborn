#!/usr/bin/env bash
# New rocks (N1): shapes on the CPU, then a headless Nanite import to /Game/NewRocks.
# Usage: bash Tools/new_rocks.sh [--only name,name] [--force] [--jobs N]
# Models: the rule in new_rocks.json (boulders). Finished models are skipped.
# RB_ROCKS_IMPORT_ONLY=1 skips the shapes, RB_ROCKS_EXPORT_ONLY=1 the import.
# RB_NEW_ROCKS=0 disables them in game. Parallel work: shapes first, then
# RB_ROCKS_IMPORT_ONLY=1 Runs/ue-slot.sh import bash Tools/new_rocks.sh
set -euo pipefail
root=$(cd -P "$(dirname "$0")/.." && pwd)
source "$root/.local.sh"
export RB_HOST RB_PBR
[[ ${RB_ROCKS_IMPORT_ONLY:-0} == 1 ]] || python3 -B "$root/Tools/new_rocks.py" "$@" || echo "Część modeli odrzucona, importuję resztę."
[[ ${RB_ROCKS_EXPORT_ONLY:-0} != 1 ]] || exit 0
out=$root/Runs/new-rocks-$(date +%Y%m%d-%H%M%S)-$$
mkdir -p "$out"
export HOME="${RB_HOME:-$root/Private/home}"
export XDG_CONFIG_HOME="$HOME/.config" XDG_CACHE_HOME="$HOME/.cache" XDG_DATA_HOME="$HOME/.local/share" DOTNET_CLI_TELEMETRY_OPTOUT=1
RB_BASE=$root/Private RB_OUT=$out \
 "$UE_ROOT/Engine/Binaries/Linux/UnrealEditor" "$root/Unreal/Ashen02.uproject" -nosplash -nop4 -NoSound \
 -NoAnalytics -NoLiveCoding -NoAutoLoadPackages -NoCrashDialog -unattended -stdout -FullStdOutLogOutput \
 -NoSaveConfig -DisablePlugins=AndroidFileServer "-abslog=$out/engine.log" -nullrhi \
 -ini:EditorPerProjectUserSettings:[/Script/ModelContextProtocol.ModelContextProtocolSettings]:bAutoStartServer=False \
 "-ExecutePythonScript=$root/Unreal/Content/Python/new_rocks_import.py" >"$out/output.log" 2>&1 || true
cat "$out/report"
grep -q '^READY' "$out/report"
