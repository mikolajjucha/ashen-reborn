#!/usr/bin/env bash
# bash Runs/ue-slot.sh import bash Tools/decals_blend.sh OUT [L09_A ...]
# Incremental conversion of existing campaign mesh decals. No GLB import.
set -euo pipefail
out=$(realpath -m "${1:?output directory}"); shift
cd -P "$(dirname "$0")/.."
source .local.sh
export RB_HOST RB_PBR RB_OUT="$out" RB_BASE="$PWD/Private"
mkdir -p "$out"
rm -f "$out/updated.txt"
export PYTHONPATH="$PWD/Tools"
python3 Tools/l01_decals.py --tags "$out/tags" --materials "$@" > "$out/export.log"
cat "$out/export.log"
tags=$(cat "$out/tags")
if [[ -z "$tags" ]]; then echo 0 > "$out/updated.txt"; exit 0; fi
export RB_DECAL_UPDATE="$tags"
export HOME="${RB_HOME:-$PWD/Private/home}"
export XDG_CONFIG_HOME="$HOME/.config" XDG_CACHE_HOME="$HOME/.cache" XDG_DATA_HOME="$HOME/.local/share"
"$UE_ROOT/Engine/Binaries/Linux/UnrealEditor" "$PWD/Unreal/Ashen02.uproject" \
    -nosplash -nop4 -NoSound -NoAnalytics -NoLiveCoding -NoAutoLoadPackages -NoCrashDialog \
    -unattended -stdout -FullStdOutLogOutput -NoSaveConfig -DisablePlugins=AndroidFileServer -nullrhi \
    "-abslog=$out/engine.log" \
    -ini:EditorPerProjectUserSettings:[/Script/ModelContextProtocol.ModelContextProtocolSettings]:bAutoStartServer=False \
    "-ExecutePythonScript=$PWD/Unreal/Content/Python/l01_decals_import.py" > "$out/output.log" 2>&1
test -s "$out/updated.txt" || { echo "error=import log=$out/output.log"; exit 5; }
echo "Decal materials updated: $(cat "$out/updated.txt")"
