#!/usr/bin/env bash
set -euo pipefail
cd -P "$(dirname "$0")/.."
root=$PWD
source .local.sh
export RB_HOST RB_PBR RB_MODE=chapter-props RB_BASE="$root/Private/L01_A"
export RB_OUT="$root/Runs/chapter-props-$(date +%Y%m%d-%H%M%S)-$$"
mkdir -p Runs
exec 8>Runs/ue.lock
flock -n 8 || { echo 'Ten projekt jest już uruchomiony.'; exit 3; }
mkdir "$RB_OUT"
echo "$RB_OUT"
export HOME="${RB_HOME:-$root/Private/home}"
mkdir -p "$HOME"
export XDG_CONFIG_HOME="$HOME/.config" XDG_CACHE_HOME="$HOME/.cache" XDG_DATA_HOME="$HOME/.local/share"
export DOTNET_CLI_TELEMETRY_OPTOUT=1
"$UE_ROOT/Engine/Binaries/Linux/UnrealEditor" "$root/Unreal/Ashen02.uproject" \
    -nosplash -nop4 -NoSound -NoAnalytics -NoLiveCoding -NoAutoLoadPackages -NoCrashDialog \
    -unattended -stdout -FullStdOutLogOutput -NoSaveConfig -DisablePlugins=AndroidFileServer -nullrhi "-abslog=$RB_OUT/engine.log" \
    -ini:EditorPerProjectUserSettings:[/Script/ModelContextProtocol.ModelContextProtocolSettings]:bAutoStartServer=False \
    "-ExecutePythonScript=$root/Unreal/Content/Python/lab.py" >"$RB_OUT/output.log" 2>&1
python3 Tests/chapter_props.py "$RB_OUT"
